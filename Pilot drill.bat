@echo off
cd /d "%~dp0"
title Aangan SAMPLE pilot drill
echo Aangan SAMPLE pilot drill
echo.
if /i "%~1"=="--fake-drive" goto :launch
echo Have paper, a pen, and the path to the clinic's Google Desktop OAuth JSON file.
echo The drill uses temporary folders and made-up records only.
echo Copy the recovery key to paper when it appears.
echo Sign in once in Chrome or Edge, then type the key from paper when asked.
echo Share only Aangan pilot drill report.txt from this folder.
echo.
:launch
where python.exe >nul 2>&1
if errorlevel 1 goto :py
python.exe -B tools\pilot_drill.py %*
goto :result
:py
where py.exe >nul 2>&1
if errorlevel 1 goto :missing
py -3 -B tools\pilot_drill.py %*
goto :result
:missing
echo Python 3.10 or newer is needed. Check that Python is installed, then double-click again.
if /i not "%~1"=="--fake-drive" pause
exit /b 1
:result
set "AANGAN_DRILL_RESULT=%ERRORLEVEL%"
if /i "%~1"=="--fake-drive" exit /b %AANGAN_DRILL_RESULT%
pause
exit /b %AANGAN_DRILL_RESULT%
