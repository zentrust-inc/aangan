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
  py -3 -m venv .venv 2>nul || python -m venv .venv || goto :failed
)
".venv\Scripts\python.exe" -c "from register.app import packages_up_to_date; packages_up_to_date()" || goto :failed
if not exist "config.ini" copy config.example.ini config.ini >nul
".venv\Scripts\python.exe" -m register serve %* || goto :failed
goto :eof
:failed
echo Aangan could not start. Check the error above and make sure Python is installed.
pause
exit /b 1
