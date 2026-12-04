@echo off
rem Aangan - double-click to start.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo First start: setting up Python packages...
  py -3 -m venv .venv 2>nul || python -m venv .venv
  ".venv\Scripts\python.exe" -m pip install --quiet --upgrade pip
  ".venv\Scripts\python.exe" -m pip install --quiet -r requirements.txt
)
if not exist "config.ini" copy config.example.ini config.ini >nul
set /p DOIMPORT="Re-read the Excel and PDF folders now? (y/N): "
if /i "%DOIMPORT%"=="y" ".venv\Scripts\python.exe" -m register import
".venv\Scripts\python.exe" -m register serve
pause
