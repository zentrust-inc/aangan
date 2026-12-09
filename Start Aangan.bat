@echo off
rem Aangan - double-click to start.
cd /d "%~dp0"
rem already open (from the Aangan icon)? then just show it
%SystemRoot%\System32\netstat.exe -ano | %SystemRoot%\System32\findstr.exe /c:"127.0.0.1:8765 " | %SystemRoot%\System32\findstr.exe /c:"LISTENING" >nul
if not errorlevel 1 (
  start "" "http://127.0.0.1:8765/"
  goto :eof
)
if not exist ".venv\Scripts\python.exe" (
  echo First start: setting up Python packages...
  py -3 -m venv .venv 2>nul || python -m venv .venv
  ".venv\Scripts\python.exe" -m pip install --quiet --upgrade pip
  ".venv\Scripts\python.exe" -m pip install --quiet -r requirements.txt
)
rem packages added in an update (quick and offline when nothing is new)
".venv\Scripts\python.exe" -m pip install --quiet --disable-pip-version-check -r requirements.txt
if not exist "config.ini" copy config.example.ini config.ini >nul
".venv\Scripts\python.exe" -m register serve
pause
