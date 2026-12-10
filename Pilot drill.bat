@echo off
rem Aangan SAMPLE drill - uses temporary registers and its own Drive folder.
cd /d "%~dp0"
where python.exe >nul 2>&1
if errorlevel 1 goto :py
python.exe -B tools\pilot_drill.py %*
goto :result
:py
py -3 -B tools\pilot_drill.py %*
:result
set "AANGAN_DRILL_RESULT=%ERRORLEVEL%"
if /i "%~1"=="--fake-drive" exit /b %AANGAN_DRILL_RESULT%
pause
exit /b %AANGAN_DRILL_RESULT%
