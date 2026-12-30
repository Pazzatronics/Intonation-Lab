@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title Intonation Lab - build exe
rem Builds dist\Intonation Lab\Intonation Lab.exe (a folder you can copy to another PC, no Python needed)
rem and a zip of it. Same script the GitHub release build runs: tools\build_exe.py.
rem The ASIO library is left out of the build. See asio\README.txt.
set "VENV=%LOCALAPPDATA%\Pazzatronics\IntonationLab\venv"
if not exist "%VENV%\ready.txt" (
  echo  Run "Run Intonation Lab.bat" once first, so the app is set up.
  pause
  exit /b 1
)
"%VENV%\Scripts\python.exe" -m pip install pyinstaller --quiet || goto :fail
"%VENV%\Scripts\python.exe" tools\build_exe.py %* || goto :fail
echo.
echo  Built:  dist\Intonation Lab\Intonation Lab.exe
echo.
pause
exit /b 0
:fail
echo.
echo  The build did not finish. Copy the lines above into a new issue at
echo    https://github.com/Pazzatronics/Intonation-Lab/issues
pause
exit /b 1
