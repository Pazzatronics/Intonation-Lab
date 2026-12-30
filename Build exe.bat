@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title Intonation Lab - build exe
rem Builds dist\Intonation Lab\Intonation Lab.exe (a folder you can copy to another PC, no Python needed)
rem and a zip of it, then checks the built copy. Same scripts the GitHub release build runs:
rem tools\build_exe.py and tools\smoke_exe.py. The ASIO library is left out of the build
rem (see asio\README.txt); "Build exe.bat" --with-asio keeps it in and skips the checks.
set "VENV=%LOCALAPPDATA%\Pazzatronics\IntonationLab\venv"
if not exist "%VENV%\ready.txt" (
  echo  Run "Run Intonation Lab.bat" once first, so the app is set up.
  pause
  exit /b 1
)
if not exist diagnostics mkdir diagnostics
set "LOG=diagnostics\build log.txt"
set "PYTHONUTF8=1"
echo.
echo  Building the stand-alone copy. This takes several minutes.
echo  Progress is written to "%LOG%".
echo.
echo == build started %DATE% %TIME% > "%LOG%"
"%VENV%\Scripts\python.exe" -m pip install pyinstaller --quiet >> "%LOG%" 2>&1 || goto :fail
"%VENV%\Scripts\python.exe" tools\build_exe.py %* >> "%LOG%" 2>&1 || goto :fail
if /I "%~1"=="--with-asio" goto :done
echo  Built. Checking the built copy...
"%VENV%\Scripts\python.exe" tools\smoke_exe.py >> "%LOG%" 2>&1 || goto :fail
:done
echo == finished OK %DATE% %TIME% >> "%LOG%"
echo.
echo  Done:  dist\Intonation Lab\Intonation Lab.exe
echo  The zip beside that folder is the same thing, ready to share.
echo.
pause
exit /b 0
:fail
echo == FAILED %DATE% %TIME% >> "%LOG%"
echo.
echo  The build did not finish. The details are at the end of "%LOG%".
echo  Copy them into a new issue at
echo    https://github.com/Pazzatronics/Intonation-Lab/issues
pause
exit /b 1
