Stand-alone Windows copy. Download the zip below, unzip it anywhere, and run **Intonation Lab.exe** inside the folder. Python and the libraries are included, so there is nothing to install.

- Built and checked on GitHub's Windows build server from this tag's source. The checks start the program, run its self-test and open its window. They cannot play a guitar through an interface.
- No ASIO software is inside. WASAPI, WDM-KS, DirectSound and MME work as they are, with the same accuracy. To add ASIO for your own use, double-click `asio\Add ASIO.bat` in the folder (details in `asio\README.txt`).
- Windows may say "Windows protected your PC" the first time, because the exe is not code-signed. Choose **More info**, then **Run anyway**.
- Third-party software and its licenses: `THIRD-PARTY-NOTICES.txt` and the `licenses` folder. This program uses Qt under the LGPL version 3.
- Prefer to run it from source? Download the source zip instead and double-click `Run Intonation Lab.bat`.
