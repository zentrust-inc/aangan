"""python -m register app: Aangan as a program you open and close.

Clicking the Aangan icon runs this (with pythonw, so there is no black window):
  * if Aangan is already running, its window is simply opened again;
  * otherwise Aangan starts, and opens in its own window (Windows' Edge WebView2; or else Chrome or Edge in app
    mode), with one taskbar button: the pinned icon and the window share one Windows app identity;
  * when the last Aangan window is closed, Aangan stops by itself a few seconds later. A Sync that is still
    running is finished first, so nothing is cut off halfway.
Nothing starts with Windows; Aangan runs only while you have it open.
"""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import threading
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GONE_AFTER = 6          # seconds after the last window said "bye"
SILENT_AFTER = 150      # seconds with no word from any window (a crashed browser; a minimised window still speaks)
NEVER_OPENED = 120      # seconds to wait for the first window


def running(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/status", timeout=2) as r:
            return r.status == 200
    except OSError:
        return False


def browser() -> str | None:
    """Chrome if it is installed, else Edge (always on Windows 10 and 11)."""
    env = os.environ.get
    for base, rel in [(env("PROGRAMFILES"), r"Google\Chrome\Application\chrome.exe"),
                      (env("PROGRAMFILES(X86)"), r"Google\Chrome\Application\chrome.exe"),
                      (env("LOCALAPPDATA"), r"Google\Chrome\Application\chrome.exe"),
                      (env("PROGRAMFILES(X86)"), r"Microsoft\Edge\Application\msedge.exe"),
                      (env("PROGRAMFILES"), r"Microsoft\Edge\Application\msedge.exe")]:
        if base and os.path.isfile(os.path.join(base, rel)):
            return os.path.join(base, rel)
    return None


def web_app_id(url: str) -> str:
    """Chrome's and Edge's id for an installed web app: from the app's manifest id (here its start address)."""
    h = hashlib.sha256(url.encode()).hexdigest()[:32]
    return "".join(chr(ord("a") + int(c, 16)) for c in h)


def installed_app(exe: str, url: str) -> tuple[str, str] | None:
    """(profile, app id) when Aangan was installed from this browser ("Install page as app"): opened that way, its
    window has the tree icon and its own place in the taskbar, not the browser's."""
    import glob

    app_id = web_app_id(url)
    vendor = ("Microsoft", "Edge") if exe.lower().endswith("msedge.exe") else ("Google", "Chrome")
    base = os.path.join(os.environ.get("LOCALAPPDATA", ""), *vendor, "User Data")
    for d in sorted(glob.glob(os.path.join(base, "*", "Web Applications", f"_crx_{app_id}"))):
        profile = os.path.basename(os.path.dirname(os.path.dirname(d)))
        return profile, app_id
    return None


def open_window(url: str) -> None:
    exe = browser()
    if not exe:
        import webbrowser

        webbrowser.open(url)
        return
    app = installed_app(exe, url)
    if app:
        subprocess.Popen([exe, f"--profile-directory={app[0]}", f"--app-id={app[1]}"], close_fds=True)
    else:
        subprocess.Popen([exe, f"--app={url}"], close_fds=True)


def packages_up_to_date() -> None:
    """After an update that needs a new package, install it once (quietly); otherwise nothing is done."""
    req = os.path.join(ROOT, "requirements.txt")
    stamp = os.path.join(ROOT, ".venv", "aangan-requirements.sha")
    try:
        with open(req, "rb") as f:
            want = hashlib.sha256(f.read()).hexdigest()
        if os.path.exists(stamp) and open(stamp, encoding="utf-8").read().strip() == want:
            return
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        python = os.path.join(os.path.dirname(sys.executable), "python.exe")
        python = python if os.path.isfile(python) else sys.executable
        r = subprocess.run([python, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "-r", req],
                           creationflags=flags, timeout=600)
        if r.returncode == 0:
            with open(stamp, "w", encoding="utf-8") as f:
                f.write(want)
    except Exception as e:  # no internet: Aangan still starts with what it has
        print(f"Packages not checked: {e}")


AUMID = "Abhilekh.Aangan"  # one Windows app identity for the icon and the window: one taskbar button


def same_taskbar_button() -> None:
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(AUMID)
    except Exception:
        pass


def own_window(url: str, data_dir: str) -> bool:
    """Aangan in a window of its own (Windows' Edge WebView2): the pinned icon and the open window are one.
    False when that is not possible here; then a Chrome or Edge app window is used instead."""
    try:
        import webview
    except Exception:
        return False
    try:
        webview.settings["ALLOW_DOWNLOADS"] = True
        webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
        # the window takes its icon from sys.executable: point it at the tree for that moment
        exe = sys.executable
        sys.executable = os.path.join(ROOT, "register", "static", "icons", "icon-aangan.ico")
        webview.create_window("Aangan", url, width=1280, height=880, min_size=(420, 560), text_select=True,
                              background_color="#F7F4EA")
        webview.start(private_mode=False, storage_path=os.path.join(data_dir, "window"))
        sys.executable = exe
        return True
    except Exception as e:
        print(f"Own window not possible ({e}); using Chrome or Edge.")
        return False


def main(cfg: dict, db_path: str) -> int:
    from . import server

    port = int(cfg["port"])
    url = f"http://127.0.0.1:{port}/"
    same_taskbar_button()
    if running(port):  # already open: another window onto it
        if not own_window(url, cfg["data_dir"]):
            open_window(url)
        return 0
    packages_up_to_date()
    httpd = server.start(db_path, port, drug_index=cfg.get("drug_index"),
                         backup_dirs=[os.path.join(cfg["data_dir"], "backups")] + ([cfg["backup_dir"]] if cfg.get("backup_dir") else []))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    print(f"Aangan opened at {time.strftime('%Y-%m-%d %H:%M')}")
    if own_window(url, cfg["data_dir"]):  # returns when the window is closed
        with server.WINDOWS_LOCK:  # that window is gone even if it could not say so
            server.WINDOWS.clear()
        watch(server, seen=True)  # a Sync still running is finished first
    else:
        open_window(url)
        watch(server)
    httpd.shutdown()
    print(f"Aangan closed at {time.strftime('%Y-%m-%d %H:%M')}")
    return 0


def watch(server, tick: float = 2.0, seen: bool = False) -> None:
    """Return once no Aangan window has been open for a while (and nothing is running that must finish)."""
    started = prev = time.time()
    gone = None
    while True:
        time.sleep(tick)
        now = time.time()
        if now - prev > 60:  # the PC was asleep: give the windows time to speak again
            with server.WINDOWS_LOCK:
                for k in server.WINDOWS:
                    server.WINDOWS[k] = now
        prev = now
        with server.WINDOWS_LOCK:
            for k in [k for k, t in server.WINDOWS.items() if now - t > SILENT_AFTER]:
                server.WINDOWS.pop(k)
            open_now = len(server.WINDOWS)
        if open_now:
            seen, gone = True, None
            continue
        if server.busy():
            continue
        if not seen:
            if now - started > NEVER_OPENED:
                return
            continue
        gone = gone or now
        if now - gone >= GONE_AFTER:
            return
