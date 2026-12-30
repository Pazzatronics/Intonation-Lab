@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title Pazzatronics Intonation Lab
rem The Python environment lives outside this folder, so the folder can sit anywhere (OneDrive included).
set "VENV=%LOCALAPPDATA%\Pazzatronics\IntonationLab\venv"

if exist "%VENV%\ready.txt" goto :launch

echo.
echo  First run: setting up Intonation Lab.
echo  This takes a few minutes and needs the internet once.
echo.
set "PY="
py -3 -c "import sys" >nul 2>nul && set "PY=py -3"
if not defined PY ( python -c "import sys" >nul 2>nul && set "PY=python" )
if not defined PY goto :nopython
%PY% -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" || goto :oldpython

%PY% -m venv "%VENV%" || goto :fail
"%VENV%\Scripts\python.exe" -m pip install --upgrade pip --quiet
"%VENV%\Scripts\python.exe" -m pip install -r requirements.txt || goto :fail
echo.
echo  Checking that it measures correctly on this computer...
"%VENV%\Scripts\python.exe" -m intonation_lab --selftest || goto :fail
echo ok> "%VENV%\ready.txt"

:launch
start "" "%VENV%\Scripts\pythonw.exe" -m intonation_lab %*
exit /b 0

:nopython
echo  Python is not installed yet. Install it one of these two ways,
echo  then double-click this file again:
echo.
echo    1. Microsoft Store: search for "Python 3.12" and press Get.
echo    2. Or type this here and press Enter:   winget install Python.Python.3.12
echo.
pause
exit /b 1

:oldpython
echo  This computer's Python is older than 3.10. Install a newer one:
echo    winget install Python.Python.3.12
echo  then double-click this file again.
echo.
pause
exit /b 1

:fail
echo.
echo  Setup did not finish. Copy the lines above into a new issue at
echo    https://github.com/Pazzatronics/Intonation-Lab/issues
echo  Running this file again starts the setup over.
echo.
pause
exit /b 1
