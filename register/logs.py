"""aangan.log: Aangan's messages, kept in the data folder however Aangan was started (D1).

Started with Start Aangan.bat there is a black window, and every message still shows there. Started from the Aangan
icon there is none. Either way the same messages go to aangan.log in the data folder, so there is something to look
at when a clinic says "it stopped working". The file is cut at 5 MB and the last 5 cut files are kept
(aangan.log.1 to aangan.log.5), so it never fills the disk.

No patient details go into the log. Aangan's own messages name no patient, the request log of the local web server
stays off (an address can carry a search word), and an error is written as its kind and where in Aangan's code it
happened, never its message: a message can carry what was typed (for example "invalid literal for int(): 'Sita'").
"""
from __future__ import annotations

import errno
import io
import logging
import logging.handlers
import os
import sqlite3
import sys
import threading
import traceback

NAME = "aangan.log"
MAX_BYTES = 5 * 1024 * 1024
BACKUPS = 5
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

log = logging.getLogger("aangan")
log.propagate = False  # the log file only: what shows in the black window comes from the streams below
_inside = threading.local()  # set while a line is being written, so the log's own trouble can't loop back into it


def describe(exc: BaseException | None) -> str:
    """An error as its kind and where it happened in Aangan's code. Never its message, which can hold patient data."""
    if exc is None:
        return "unknown error"
    kind = type(exc).__name__
    if isinstance(exc, OSError) and exc.errno:  # the system's reason, without the file name
        kind += f" ({errno.errorcode.get(exc.errno, exc.errno)}: {os.strerror(exc.errno)})"
    elif isinstance(exc, sqlite3.Error) and getattr(exc, "sqlite_errorname", None):
        kind += f" ({exc.sqlite_errorname})"
    frames = traceback.extract_tb(exc.__traceback__)
    ours = [i for i, f in enumerate(frames) if _ours(f.filename)]
    frames = frames[ours[0]:] if ours else frames  # from where Aangan's own code starts
    where = " > ".join(f"{_short(f.filename)}:{f.lineno} {f.name}" for f in frames[-8:])
    return f"{kind} at {where}" if where else kind


def _ours(path: str) -> bool:
    full = os.path.abspath(path)
    return full.startswith(ROOT + os.sep) and not full.startswith(os.path.join(ROOT, ".venv") + os.sep)


def _short(path: str) -> str:
    return os.path.relpath(os.path.abspath(path), ROOT).replace(os.sep, "/") if _ours(path) else os.path.basename(path)


def error(what: str, exc: BaseException | None) -> None:
    """Write an error the safe way: to the black window if there is one, and to aangan.log."""
    print(f"{what}: {describe(exc)}", file=sys.stderr)


class SafeErrors:
    """Mixed into Aangan's web servers: a request that fails is noted by the kind of error and where in Aangan's
    code it happened, never with the error's own message, the request or the address it came from."""

    def handle_error(self, request, client_address):
        error("A request failed", sys.exc_info()[1])


class _Stream(io.TextIOBase):
    """Stands in for sys.stdout or sys.stderr: shows the text in the black window (if any) and writes each line
    to aangan.log."""

    def __init__(self, console, level: int):
        super().__init__()
        self.console, self.level, self._part, self._lock = console, level, "", threading.Lock()

    def writable(self) -> bool:
        return True

    def isatty(self) -> bool:
        return bool(self.console is not None and getattr(self.console, "isatty", lambda: False)())

    def fileno(self) -> int:
        if self.console is None:
            raise io.UnsupportedOperation("no console")
        return self.console.fileno()

    @property
    def buffer(self):  # for the rare part that writes bytes: the same window and the same log
        return _Bytes(self)

    @property
    def encoding(self):
        return getattr(self.console, "encoding", None) or "utf-8"

    def write(self, s: str) -> int:
        if not isinstance(s, str):
            s = str(s)
        if self.console is not None:
            try:
                self.console.write(s)
            except (OSError, ValueError, UnicodeError):
                pass
        if getattr(_inside, "busy", False):  # the log itself is reporting a problem: the window only
            return len(s)
        with self._lock:
            self._part += s
            lines = self._part.split("\n")
            self._part = lines.pop()
        for line in lines:
            if line.strip():
                _write(self.level, line.rstrip("\r"))
        return len(s)

    def flush(self) -> None:
        if self.console is not None:
            try:
                self.console.flush()
            except (OSError, ValueError):
                pass


class _Bytes(io.RawIOBase):
    def __init__(self, text: _Stream):
        super().__init__()
        self.text = text

    def writable(self) -> bool:
        return True

    def write(self, b) -> int:
        self.text.write(bytes(b).decode("utf-8", "replace"))
        return len(b)


def _write(level: int, line: str) -> None:
    _inside.busy = True
    try:
        log.log(level, line)
    finally:
        _inside.busy = False


def path(data_dir: str) -> str:
    return os.path.join(data_dir, NAME)


def setup(data_dir: str, command: str = "serve", streams: bool = True,
          max_bytes: int = MAX_BYTES, backups: int = BACKUPS) -> str | None:
    """Open aangan.log in data_dir. With streams, everything printed also goes to the log, and the black window, if
    there is one, still shows it. Returns the log's path, or None when the folder can't be written (Aangan still
    starts; the messages then show only in the window, if there is one)."""
    for h in list(log.handlers):  # started again in the same process (tests): one file, not two
        log.removeHandler(h)
        h.close()
    log.setLevel(logging.INFO)
    file = path(data_dir)
    try:
        handler = logging.handlers.RotatingFileHandler(file, maxBytes=max_bytes, backupCount=backups,
                                                       encoding="utf-8")
    except OSError:
        file = None
    else:
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S"))
        log.addHandler(handler)
    if streams or sys.stdout is None or sys.stderr is None:
        sys.stdout = _Stream(_console(sys.stdout), logging.INFO)
        sys.stderr = _Stream(_console(sys.stderr), logging.WARNING)
        sys.excepthook = _uncaught
        threading.excepthook = _uncaught_in_thread
    from . import version

    _write(logging.INFO, f"Aangan {version.VERSION} started ({command})")
    return file


def _console(stream):
    """The real window behind a stream, or None when there is no window (started from the icon)."""
    while isinstance(stream, _Stream):
        stream = stream.console
    return stream


def _uncaught(kind, exc, tb) -> None:
    if issubclass(kind, KeyboardInterrupt):
        _write(logging.INFO, "Aangan stopped (Ctrl + C)")
        return
    if exc is not None and exc.__traceback__ is None:
        exc = exc.with_traceback(tb)
    error("Aangan stopped because of an error", exc)


def _uncaught_in_thread(args) -> None:
    if args.exc_type is SystemExit:
        return
    error(f"An error in the background ({args.thread.name if args.thread else 'thread'})", args.exc_value)
