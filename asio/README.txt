ASIO and Intonation Lab
=======================

Do you need it?
---------------
No. WASAPI (in the Driver type list) works with every interface and reads exactly as
accurately. ASIO only lowers the delay between playing and seeing, and a tuner does not
need that. WASAPI also works while your DAW is open; ASIO does not.

Why is it not already here?
---------------------------
ASIO is Steinberg's technology and comes with Steinberg's own license terms. The
stand-alone copy of Intonation Lab is handed out without any ASIO software inside, so
nothing of Steinberg's is being redistributed. You can add it yourself, for your own use.

Which copy do you have?
-----------------------
- You start it with "Run Intonation Lab.bat" (the source copy): ASIO is already working.
  The set-up downloaded it for you with the audio library. Nothing to do here.
- You start it with "Intonation Lab.exe" (the stand-alone copy): follow one of the two
  ways below.

Way 1: one double-click
-----------------------
1. Double-click "Add ASIO.bat" in this folder and answer Y.
2. Close Intonation Lab and start it again.
ASIO is now in the Driver type list, with your interface's own driver under Device
(MOTU: "MOTU M Series", Focusrite: "Focusrite USB ASIO"). Close your DAW first: only one
program can hold an ASIO driver.

What the file does: it downloads libportaudio64bit-asio.dll (about 340 KB) from the
python-sounddevice project and checks it is the exact file expected before keeping it.

Way 2: by hand
--------------
1. Open  https://github.com/spatialaudio/portaudio-binaries
2. Download  libportaudio64bit-asio.dll  (click the file, then the download button).
3. Put it in this folder, next to this README. Do not rename it.
4. Close Intonation Lab and start it again.

Taking it out again
-------------------
Delete libportaudio64bit-asio.dll from this folder and restart the app.

If ASIO does not appear
-----------------------
- Your interface's own driver must be installed (MOTU M Series driver, Focusrite Control).
  Without a maker's driver there is nothing for ASIO to show.
- If the Input card says the file "could not be loaded", delete it and add it again.
- "Intonation Lab.exe --list-devices --out devices.txt" writes what the app can see to
  devices.txt. Its first line says whether ASIO is on.

For people who build their own copies
-------------------------------------
"python tools/build_exe.py --with-asio" keeps the ASIO library inside the build. Handing
such a build to anyone else is distributing Steinberg's ASIO technology, which needs your
own ASIO SDK license from Steinberg (free, but it has to be signed):
https://www.steinberg.net/developers/
This project's releases are always built without it.

Credits
-------
PortAudio: Ross Bencina and Phil Burk, MIT license. Library builds: the python-sounddevice
project. ASIO is a trademark and software of Steinberg Media Technologies GmbH.
