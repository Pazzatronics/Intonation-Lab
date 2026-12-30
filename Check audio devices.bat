@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title Intonation Lab - audio devices
set "VENV=%LOCALAPPDATA%\Pazzatronics\IntonationLab\venv"
if not exist "%VENV%\ready.txt" (
  echo  Run "Run Intonation Lab.bat" once first, so the app is set up.
  pause
  exit /b 1
)
echo.
echo  Inputs each driver type can see on this computer:
echo.
"%VENV%\Scripts\python.exe" -m intonation_lab --list-devices
echo.
echo  Your interface should appear under ASIO (its own driver) and again under WASAPI.
echo  If it is missing under ASIO, install the maker's driver (MOTU M Series, Focusrite Control).
echo.
pause
