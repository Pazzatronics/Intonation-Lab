# Pazzatronics Intonation Lab

Plug a guitar into an audio interface, play each note once, and get a map of how far every fret is
from where it should be **relative to its own open string**. The open string is checked against the
tuner too, but only to get it close: the intonation value does not depend on it.

![The fret map, the note to play and the saddle advice, shown with the built-in demo guitar](docs/screenshot.png)

Version 0.4 (30 Dec 2026). Windows 10/11. 6-string guitars. Free to use, including in paid repair
work. Not for resale: see [License](#license).

## Start

There are two ways to get it. They measure identically.

**The stand-alone copy (nothing to install).**
1. Open [Releases](https://github.com/Pazzatronics/Intonation-Lab/releases), download the
   `Intonation-Lab-...-windows-x64.zip` file, and unzip it anywhere.
2. Run **Intonation Lab.exe** in the folder. Python and the libraries are inside it.
3. Windows may say "Windows protected your PC" the first time, because the exe is not code-signed.
   Choose **More info**, then **Run anyway**.

This copy has no ASIO software inside. WASAPI works with every interface; to add ASIO, see
[ASIO](#asio).

**The source copy (needs Python).**
1. On GitHub press **Code > Download ZIP** and unzip it anywhere, or
   `git clone https://github.com/Pazzatronics/Intonation-Lab`.
2. Double-click **Run Intonation Lab.bat**. The first run sets itself up (a few minutes, internet
   needed once). It needs Python 3.10 or newer; if Python is missing the window tells you how to get it.

Then, in either copy, use the **Input** card to pick the driver type, the device and the input your
guitar is plugged into.

| Driver type | Use it when |
|---|---|
| ASIO | You have an interface with its own driver (MOTU M2: "MOTU M Series", Focusrite: "Focusrite USB ASIO"). Only one program can hold an ASIO driver, so close your DAW first. In the stand-alone copy it appears once you [add it](#asio). |
| WASAPI | Works with every interface and every built-in sound card. Use this if the DAW is open. |
| WDM-KS, DirectSound, MME | Older Windows routes. There for odd hardware. |
| Demo | Nothing plugged in. A simulated guitar with built-in faults plays each note for you. |

Accuracy is the same on all of them. Low latency is what ASIO buys you, and a tuner does not need it.

**Check audio devices.bat** prints what each driver type can see, if your interface is not showing up
(source copy). In the stand-alone copy, `"Intonation Lab.exe" --list-devices --out devices.txt` writes
the same list to `devices.txt`.

## ASIO

You do not need ASIO to measure a guitar. WASAPI reads just as accurately and works while a DAW is
open. ASIO only shortens the delay between plucking and seeing.

ASIO is Steinberg's technology, with Steinberg's own license terms. So the stand-alone copy is
handed out without it, and each person adds it for their own use:

- **Source copy:** nothing to do. The set-up downloads the ASIO-capable audio library with the
  rest, and ASIO is in the Driver type list from the first run.
- **Stand-alone copy:** open the `asio` folder beside `Intonation Lab.exe`, double-click
  **Add ASIO.bat**, answer Y, then restart the app. It downloads one file
  (`libportaudio64bit-asio.dll`, about 340 KB) from the
  [python-sounddevice project](https://github.com/spatialaudio/portaudio-binaries) and checks it is
  the exact file expected before keeping it. To do the same by hand, or to take ASIO out again, see
  `asio/README.txt`.

The app looks in that `asio` folder first, then at the library the set-up installed. If it finds
neither, it loads the plain library and leaves ASIO out of the list. **About Intonation Lab** in the
Ctrl+K menu shows which one is loaded.

Building your own copy with ASIO inside (`python tools/build_exe.py --with-asio`) is possible, but
giving that build to anyone else is distributing Steinberg's technology and needs your own
[ASIO SDK license from Steinberg](https://www.steinberg.net/developers/). This project's releases
are always built without it.

## Measuring a guitar

- Fresh strings, tuned up, guitar in playing position (not flat on a bench: the neck moves).
- Interface on its instrument (Hi-Z) input. Turn the gain up until the level bar is green on a normal
  pluck and never shows "Clipping".
- Press **Start listening** (Space). Play the outlined note once, lightly, and let it ring for about a
  second and a half. The app captures it and moves to the next note by itself.
- Keep the other strings muted. A ringing neighbour can share an overtone with the note you are reading.
- Press just hard enough for a clean note. Finger pressure is the biggest source of scatter.
- Each string goes: open, the planned frets, then open once more. The second open reading lets the app
  cancel any drift while you worked up the string.
- If the first open reading is more than 5 cents out, you are asked to tune it closer. Nothing is
  stored while you tune. Pluck it twice without retuning and it is kept where it is.
- Only a single, steady, fading note on the outlined pitch is stored. Anything else is refused with
  the reason on screen (see "When a note is refused").
- Click any cell to jump to it. **Play it again** (R) replaces a reading. **Skip note** (N) moves on.

"Key frets" is about 10 notes a string, roughly five minutes for the guitar. "Every fret" is there
when you want the whole board.

## Reading the screens

**The map.** One cell per string and fret.
- *Against its open string* is intonation proper. The outlined Open column is each string's own tuning.
- *Against the tuner* is what a tuner would show on each note: fret error plus open-string error.
- Units: ¢, %, Hz, mm, in. A cent is 1/100 of a fret, so cents already are "percent of the way to the
  next note"; the % button is percent of frequency. mm and in say how far the fret acts out of place.

**Strings and saddles.** Per string: open tuning, average and worst fretted error, the 12th-fret
check, and a saddle move in mm and inches. "Back" is away from the neck. Hover a cell for its
give-or-take. "Leave it" means the suggested move is smaller than its own uncertainty.

**Along the neck.** Error against fret number. A line that climbs toward the body wants its saddle back.

**Sweeten.** Cycle with S. Every mode shows the open-string offsets to tune to, the map as it would
then sound, and what happens to each chord.
- *Straight tuner*: every open string dead on. The baseline.
- *Balanced to your frets*: each open string nudged so the notes you fret average out in tune.
- *James Taylor offsets*: -12, -10, -8, -4, -6, -3 cents, low E to high E.
- *Chord-tuned*: nudges the open strings so the chords you tick sit closer to pure intervals.
- *Compare the map against > Just intonation*: shows how far every note is from pure in one key.
- *Preview my saddle moves*: the map as it should look after the moves on the Strings tab.

**Note detail.** The note's pitch over its life (attack, then settled), how sharp its overtones run,
and the string's stiffness figure.

## Equal temperament against pure (just) tuning

Frets are straight bars across all six strings, placed by the twelfth-root-of-two rule. That makes a
fretted guitar an equal-tempered instrument, so the right target for fret n is always exactly n x 100
cents above its open string. Pure tuning does not change what "correct intonation" is.

It changes two other things, and the app keeps them apart:
- **How the strings are tuned to each other.** Tuning by ear or by 5th/7th-fret harmonics gives pure
  fourths, each 2 cents narrower than a tempered one, and the error stacks up across the strings.
  That is why the open string is read against the tuner and shown in its own column.
- **How chords sound.** A tempered major third is 13.7 cents wider than a pure one, a minor third 15.6
  narrower, a fifth 2.0 narrower. A perfectly intonated guitar still sits 5 to 7 cents (RMS) from pure
  in an open major chord. Sweetening trades that between chords. It cannot remove it: on the
  simulated guitar, sweetening for the key of G takes those four chords from 6.6 to 5.1 cents and
  makes the others rougher, and sweetening for all eight open chords at once gains almost nothing.

## How the numbers are made

- **Pitch.** Each note is recorded for 1.45 s. A coarse detector (normalized autocorrelation) finds
  the note, then the fundamental is tracked by its phase. The value used is the settled pitch from
  0.30 to 1.30 s after the pluck. The attack (0.02 to 0.12 s) is reported separately. These windows
  are fixed in `dsp.py`, not adjustable in the app.
- **Overtones.** Harmonics 2 to 5 are tracked the same way. "Pitch reading > Overtone blend" uses the
  loudness-weighted average of harmonics 1 to 5 instead of the fundamental alone.
- **Intonation** = 1200 x log2(fretted / open) - 100 x fret, in cents.
- **Saddle and nut.** Each string's errors are fitted with `error(n) = nut + saddle x (2^(n/12) - 1)`.
  Saddle move = saddle x scale length x ln2 / 1200. On a 25.5 in (647.7 mm) scale, 1 mm (0.039 in) of
  saddle is 2.67 cents at the 12th fret. Frets 1 to 3 are compared with the fit to flag a high nut slot.
- **Chord figure.** For each chord, how far its notes are from pure ratios above the root (RMS,
  cents), after letting the whole chord float.

## Keys

Space start/stop, N skip, R play again, Del clear note, S next sweetening, U units, V view,
Ctrl+K search every action, Ctrl+S save, Ctrl+O open, Ctrl+N new, Ctrl+E export CSV, Ctrl+Z undo.
Arrow keys move around the map once you have clicked it.

## Files

Sessions save as `.intonation.json` (every reading, so views can be switched later). Export CSV
gives one row per note. Export map image saves the map as a PNG.

## When a note is refused

| Message | What the app saw | What to do |
|---|---|---|
| Heard X, expected Y | A clear note more than 80 cents from the target, or a lower note whose overtone landed on it (the open string instead of its 12th fret, or the wrong string) | Play the outlined string and fret |
| That wasn't one clear note | Not periodic enough: a chord, two strings, a thump | Pluck one string, mute the rest |
| The pitch wasn't steady | The settled pitch jumped about or wandered | Let one note ring alone; hold the fret still |
| The pitch was still sliding | More than 15 cents of slide across the reading | Pluck lighter; don't bend or retune while it rings |
| That sounded like hum or a held tone | The level did not fade | Check the input channel, then pluck once |
| That didn't look like a plucked string | No overtones where a string's overtones sit | Check the input channel; mute other strings |
| Note died too fast | Under about 0.65 s of usable note | Pluck a little firmer |

Every verdict is written to `diagnostics/capture log.csv` with the numbers each check looked at.
Tick **Keep recordings for troubleshooting** (Input card) and the 1.5 s of audio behind each verdict
is saved there too, newest 40 only. It records whatever is on that input, so leave it off for a mic.
If good notes are being refused, [open an issue](https://github.com/Pazzatronics/Intonation-Lab/issues)
and attach `capture log.csv` (and a recording or two, if you are happy to share them). The thresholds
can then be set from your real signal.

## If something goes wrong

- **ASIO device will not open.** Another program has the driver. Close it, or use WASAPI.
- **No level.** Wrong input channel, or the interface's input is not set to instrument.
- **"Heard X, expected Y".** Wrong string or fret. Play the outlined note.
- **"Note died too fast".** Pluck a little firmer, or roll the guitar's volume up.
- **Other audio stutters for a moment at start-up.** That is the ASIO-capable audio library loading.
  Start with `--no-asio` to avoid it:  `"Run Intonation Lab.bat" --no-asio`
- **Window too big for the screen.** It scrolls. It is laid out for 1480 x 980 and up.

## What has and has not been tested

On a real PC (Windows 11, Python 3.14, MOTU M Series, 30 Dec 2026):
- Setup from **Run Intonation Lab.bat** completed and the app opened.
- ASIO: "MOTU M Series" found (6 inputs) and opened at 44.1 kHz. WASAPI: "In 1-2 (MOTU M Series)"
  opened at 96 kHz. The level meter ran on both.
- v0.1 failed its first live input: with a signal on Input 1 that was not single plucked notes,
  it stored 7 wild readings and moved on. v0.2 added the checks in "When a note is refused".
- v0.2 with a real guitar over ASIO at 44.1 kHz, key frets on all six strings: 75 readings stored,
  9 verdicts naming a different note (each a semitone or more off the target), 4 refusals. Two
  refusals were real slides (20 and 43 cents). The other two were clean high notes (E5, on the B and
  high E strings) refused for "no clean overtones". That was the app's mistake and is what 0.3 fixes.
- Three fretted notes were played twice; the pairs agreed within 0.6, 0.9 and 1.4 cents.
- Not yet checked on real hardware: a Focusrite, a built-in sound card, and the 0.3 fix itself
  (tested so far on simulated versions of those two notes).

The stand-alone copy. 0.4.0 was built and checked on a Windows 11 PC (Python 3.14) with
**Build exe.bat**, which runs `tools/build_exe.py` and then `tools/smoke_exe.py`:
- No ASIO library in the folder or in the zip (308 files, 54 MB zipped, 134 MB unpacked).
- The built exe passes its self-test (0.054 cent), loads the plain audio library, lists a MOTU M
  Series under WASAPI, WDM-KS, DirectSound and MME with no ASIO entry, and opens its window.
- On a copy of the folder, **Add ASIO.bat** fetched the file; the exe then loaded it and listed the
  MOTU's own ASIO driver. A damaged file in its place left the app running with ASIO off and a
  note saying why.
- Not yet done with the built exe: measuring a real guitar start to finish. The same measuring
  code did that from the source copy (see above).
- The test suite below has only been run on Linux. `.github/workflows/build-exe.yml` is set up to
  run it, the build and these checks on GitHub's Windows servers for later releases; it had not
  run when 0.4.0 was made.

On simulated signals (`python tests/run_all.py`, five suites):
- Pitch engine, 132 stiff-string notes, 62 Hz to 1.3 kHz, 44.1 to 192 kHz: worst error 0.11 cent
  (a low B sitting 1.7 Hz from mains hum; 0.03 cent typical).
- Full simulated guitar, 138 notes: every note within 0.06 cent of the truth; saddle terms recovered.
  With a string left 14 cents sharp, intonation still right to 0.02 cent.
- Nuisance signals, 24 s each against 10 targets: noise bursts, rumble, 50 and 60 Hz buzz, a
  wandering voice, fast riffs and chords, held test tones. Zero captures.
- Wrong fret, and lower notes with an overtone on the target: named, never stored.
- 60 imperfect but genuine notes (hum and hiss, slow settle, neighbours ringing, quiet, bright,
  dark): all captured, within 0.25 cent except the slow-settle case (see below).
- High notes whose overtones are gone 0.1 s after the pluck, and a note fading under 2 dB across
  the reading: captured.
- The window, driven through wrong notes, tuning in steps, undo, files, every unit and mode.
- The audio layer against a stand-in for a PC with a MOTU, a Focusrite and onboard sound.

Known limits:
- A hard pluck sits sharp while it settles. A note that starts 9 cents sharp and settles slowly
  reads about 3 cents sharp. Pluck lightly and evenly; that is the largest error left.
- The refusal thresholds were set on simulated signals and checked against one real guitar
  (75 notes). Other pickups and interfaces may need them moved.
- The stand-alone copy is not code-signed, so Windows shows a warning the first time it runs.
- 6 strings only. No multi-scale (fan fret) geometry. Saddle advice assumes the nut + saddle
  model, so it is a starting point, not a finished setup.

## Changes in 0.4

- A stand-alone Windows copy under Releases: unzip and run, nothing to install. Each release zip
  is made by `tools/build_exe.py` and checked by `tools/smoke_exe.py` (**Build exe.bat** runs both).
- ASIO is optional. The app starts without an ASIO library, and picks one up from the `asio`
  folder or from the set-up's own download. The stand-alone copy ships without it.
- `--out FILE` writes what `--list-devices` and `--selftest` print to a file (the exe has no
  console window). **About Intonation Lab** in the Ctrl+K menu lists the licenses and the audio
  library in use.

## Changes in 0.3

- High notes whose overtones fade before the reading window opens are no longer refused as "not a
  plucked string". Overtones are now also looked for from 0.05 to 0.45 s after the pluck, while
  they still ring.
- The "level did not fade" limit drops from 1.5 to 0.8 dB. The slowest real note so far faded 2.6 dB.
- New `early_overtones` column in the capture log.

## Changes in 0.2

- Seven checks before a reading is stored (clear, on the note, steady, not sliding, fading, real
  overtones, no lower note underneath). v0.1 had only the first two, and loosely.
- Open strings: nothing is stored while you are tuning; two matching plucks keep it as it is.
- Settled pitch is now a plain average, not loudness-weighted. The weighted version was pulled
  toward mains-hum harmonics near the note by up to half a cent.
- Capture log and optional recordings in `diagnostics/`.

## License

Copyright (c) 2026 Connor Mack. Released under the MIT License with the "Commons Clause" License
Condition v1.0. The full terms are in [LICENSE](LICENSE).

In plain words (the license text is what counts, not this summary):
- Use it, study it, change it and share it, free. That includes using it as a tool in paid work:
  setups, repairs, building, teaching.
- Don't sell it. That covers the program itself, a renamed or modified copy, and any product or
  service whose value comes mainly from it.
- If you pass it on, changed or not, keep the LICENSE file with it.

To sell it or build a product on it, open an issue or get in touch through
[Pazzatronics](https://www.pazzatronics.com).

The source is public, but this is not "open source" in the OSI sense, because of the no-selling
condition.

## Third-party parts

The license above covers this project's own code. The app runs on NumPy (BSD), PySide6 / Qt (LGPL
version 3) and sounddevice / PortAudio (MIT).

- **Source copy:** `pip` downloads those to your PC under their own licenses. Nothing of theirs is
  in this repository.
- **Stand-alone copy:** they are inside the zip, so it also carries `THIRD-PARTY-NOTICES.txt` and a
  `licenses` folder. Qt stays in separate files there, which you may replace with your own builds;
  the notices file says where its source code is. No ASIO software is inside (see [ASIO](#asio)).

The measuring code (`dsp.py`, `theory.py`, `capture.py`) is plain NumPy with no audio or screen
dependencies.

## Folder

```
Run Intonation Lab.bat      start here
Check audio devices.bat     lists inputs per driver type
Build exe.bat               makes and checks the stand-alone copy on your own PC (runs tools/)
LICENSE, NOTICE             the license and the copyright notice
asio/                       how to add ASIO to the stand-alone copy (README.txt, Add ASIO.bat)
licenses/                   license texts that travel with the stand-alone copy
tools/                      build_exe.py (the build), smoke_exe.py (checks the built copy)
intonation_lab/
  dsp.py        pitch measurement
  theory.py     tunings, temperament, nut/saddle fit, sweetening, chords
  capture.py    live audio -> captured notes
  audio.py      ASIO / WASAPI / WDM-KS / DirectSound / MME input, demo guitar source
  synth.py      simulated guitar
  session.py    data, save/load, CSV
  ui/           the window
tests/          the checks listed above
docs/           the screenshot
diagnostics/    capture log.csv and optional recordings (made by the app, not kept in git)
```

## Sources

1. Varieschi GU, Gower CM. Intonation and compensation of fretted string instruments. *Am J Phys*.
   2010;78(1):47-55. doi:10.1119/1.3226563. https://arxiv.org/abs/0906.0127
2. python-sounddevice documentation. Installation: ASIO support. Accessed December 30, 2026.
   https://python-sounddevice.readthedocs.io/en/latest/installation.html
3. Are we all tuning our guitars wrong? *Guitar World*. Accessed December 30, 2026.
   https://www.guitarworld.com/lessons/are-we-all-tuning-our-guitars-wrong
4. Commons Clause License Condition v1.0. Accessed December 30, 2026. https://commonsclause.com
5. The Qt Company. Obligations of the GPL and LGPL. Accessed December 30, 2026.
   https://www.qt.io/licensing/open-source-lgpl-obligations
6. Steinberg Media Technologies. ASIO SDK proprietary licensing FAQ. Accessed December 30, 2026.
   https://forums.steinberg.net/t/asio-sdk-proprietary-licensing-faq/1044024
