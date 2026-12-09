@echo off
rem Puts the Aangan icon (the tree) on the desktop and in the Start menu, with the keys Ctrl + Alt + A.
rem The icon opens Aangan in its own window - starting it if needed - and Aangan stops when you close that window.
rem Pin it to the taskbar: the pinned icon and the open window are one button. Double-click once (needs internet
rem the first time, to fetch the window's parts).
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Start Aangan once with "Start Aangan.bat" first, so its Python is set up. Then run this again.
  pause
  goto :eof
)
echo Getting Aangan's window ready (a minute the first time)...
".venv\Scripts\python.exe" -m pip install --quiet --disable-pip-version-check -r requirements.txt
".venv\Scripts\python.exe" -m register shortcut
if errorlevel 1 echo Could not make the shortcut. Please send a photo of this window.
pause
