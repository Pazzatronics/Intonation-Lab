Stand-alone Windows copy. Download the zip below, unzip it anywhere, and run **Intonation Lab.exe** inside the folder. Python and the libraries are included, so there is nothing to install.

- **No ASIO software is inside.** WASAPI, WDM-KS, DirectSound and MME work as they are, with the same accuracy. To add ASIO for your own use, double-click `asio\Add ASIO.bat` in the folder (details in `asio\README.txt`).
- **Windows warning.** The exe is not code-signed, so Windows may say "Windows protected your PC" the first time. Choose **More info**, then **Run anyway**.
- **How it was built and checked.** On a Windows 11 PC with `Build exe.bat` from this tag's source. The checks ran the built exe's self-test (0.054 cent), listed a MOTU M Series through WASAPI, opened the window, then added ASIO with `Add ASIO.bat` on a copy and saw the MOTU's ASIO driver appear. A real guitar has not yet been measured with the built exe.
- **Third-party software and licenses.** `THIRD-PARTY-NOTICES.txt` and the `licenses` folder in the zip. This program uses Qt under the LGPL version 3.
- **Prefer to run from source?** Download the source zip instead and double-click `Run Intonation Lab.bat`. ASIO works there from the first run.

New in 0.4: this stand-alone copy, ASIO made optional, an About entry in the Ctrl+K menu. The README has the full list.
