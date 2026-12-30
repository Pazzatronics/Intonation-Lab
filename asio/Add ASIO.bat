@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title Intonation Lab - add ASIO
set "FILE=libportaudio64bit-asio.dll"
set "URL=https://raw.githubusercontent.com/spatialaudio/portaudio-binaries/c2422132502d8b1ab38237f0d1ffccdf90141749/libportaudio64bit-asio.dll"
set "SHA=e38618a0cb83a0287bee3b8bd68a710ae0d34178217ef4fa21ed56f765111943"

echo.
echo  Add ASIO to this copy of Intonation Lab
echo  ---------------------------------------
echo  This downloads one file, %FILE%, into this folder.
echo.
echo  The file is the PortAudio audio library built with Steinberg's ASIO SDK.
echo  It is made and published by the python-sounddevice project, not by Pazzatronics:
echo    https://github.com/spatialaudio/portaudio-binaries
echo  ASIO is a trademark and software of Steinberg Media Technologies GmbH.
echo.
echo  It is for your own use on this PC. To take ASIO out again, delete the file.
echo.
if /I "%~1"=="/y" goto :download
choice /C YN /M "  Download it now"
if errorlevel 2 exit /b 0

:download
if exist "%FILE%.part" del "%FILE%.part"
curl -L --fail --silent --show-error -o "%FILE%.part" "%URL%"
if errorlevel 1 goto :nodownload
set "GOT="
for /f "skip=1 tokens=* delims=" %%H in ('certutil -hashfile "%FILE%.part" SHA256') do if not defined GOT set "GOT=%%H"
set "GOT=%GOT: =%"
if /I not "%GOT%"=="%SHA%" goto :badfile
move /Y "%FILE%.part" "%FILE%" >nul
echo.
echo  Done. Close Intonation Lab if it is open, then start it again.
echo  ASIO is now in the Driver type list. Close your DAW first: only one
echo  program can hold an ASIO driver at a time.
echo.
if /I not "%~1"=="/y" pause
exit /b 0

:nodownload
if exist "%FILE%.part" del "%FILE%.part"
echo.
echo  The download did not work. Check the internet connection and run this again,
echo  or fetch the file by hand: the steps are in README.txt in this folder.
echo.
if /I not "%~1"=="/y" pause
exit /b 1

:badfile
del "%FILE%.part"
echo.
echo  The downloaded file is not the one this was written for, so it was not kept.
echo  Nothing has changed. Please report it:
echo    https://github.com/Pazzatronics/Intonation-Lab/issues
echo.
if /I not "%~1"=="/y" pause
exit /b 1
