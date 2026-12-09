"""python -m register shortcut: the Aangan icon (the tree) on the desktop and in the Start menu, Ctrl+Alt+A.

The icon carries the same Windows app identity as Aangan's window (app.AUMID), so a pinned icon and the open window
are one taskbar button, like any other program.
"""
from __future__ import annotations

import os
import sys

from .app import AUMID, ROOT


def make(path: str, target: str, args: str, workdir: str, icon: str, hotkey: int = 0) -> None:
    import pythoncom
    from win32com.propsys import propsys, pscon
    from win32com.shell import shell

    link = pythoncom.CoCreateInstance(shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER, shell.IID_IShellLink)
    link.SetPath(target)
    link.SetArguments(args)
    link.SetWorkingDirectory(workdir)
    link.SetIconLocation(icon, 0)
    link.SetDescription("Aangan - the clinic register")
    if hotkey:
        link.SetHotkey(hotkey)
    store = link.QueryInterface(propsys.IID_IPropertyStore)
    store.SetValue(pscon.PKEY_AppUserModel_ID, propsys.PROPVARIANTType(AUMID, pythoncom.VT_LPWSTR))
    store.Commit()
    link.QueryInterface(pythoncom.IID_IPersistFile).Save(path, 0)


def main() -> int:
    from win32com.shell import shell, shellcon

    pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    icon = os.path.join(ROOT, "register", "static", "icons", "icon-aangan.ico")
    ctrl_alt_a = (0x02 | 0x04) << 8 | ord("A")  # HOTKEYF_CONTROL | HOTKEYF_ALT, then the key
    for csidl, hot in ((shellcon.CSIDL_DESKTOPDIRECTORY, 0), (shellcon.CSIDL_PROGRAMS, ctrl_alt_a)):
        folder = shell.SHGetFolderPath(0, csidl, None, 0)
        make(os.path.join(folder, "Aangan.lnk"), pyw, "-m register app", ROOT, icon, hot)
    print("Done: the Aangan icon is on the desktop and in the Start menu. Ctrl + Alt + A opens it too.")
    return 0
