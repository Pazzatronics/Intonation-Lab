"""The audio layer against a stand-in for the Windows audio library.

There is no sound hardware where these tests run, so `sounddevice` is replaced by
a fake that behaves like a PC with a MOTU M2, a Focusrite Scarlett and an onboard
sound card, each exposed through the driver types Windows really offers. This
checks OUR code (device lists, channel picking, fallbacks, error messages, the
driver thread feeding the capture engine). It does not exercise a real driver.
"""
import sys, pathlib, threading, time
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import numpy as np
from intonation_lab import audio, capture, synth, dsp


class FakeSD:
    class PortAudioError(Exception):
        pass

    class AsioSettings:
        def __init__(self, channel_selectors):
            self.channel_selectors = list(channel_selectors)

    class WasapiSettings:
        def __init__(self, exclusive=False, auto_convert=False):
            self.auto_convert = auto_convert

    APIS = ["MME", "Windows DirectSound", "ASIO", "Windows WASAPI", "Windows WDM-KS"]

    def __init__(self):
        self.devs = []
        def add(name, api, n_in, sr):
            self.devs.append(dict(name=name, hostapi=self.APIS.index(api), max_input_channels=n_in,
                                  max_output_channels=2, default_samplerate=sr))
        add("Microsoft Sound Mapper - Input", "MME", 2, 44100.0)
        add("In 1-2 (MOTU M Series)", "MME", 2, 44100.0)
        add("Microphone (Realtek(R) Audio)", "MME", 2, 44100.0)
        add("Speakers (Realtek(R) Audio)", "MME", 0, 44100.0)            # output only: must be hidden
        add("In 1-2 (MOTU M Series)", "Windows DirectSound", 2, 44100.0)
        add("MOTU M Series", "ASIO", 4, 96000.0)                          # in 1, in 2, loopback L/R
        add("Focusrite USB ASIO", "ASIO", 2, 48000.0)
        add("Realtek ASIO", "ASIO", 2, 48000.0)
        add("In 1-2 (MOTU M Series)", "Windows WASAPI", 2, 48000.0)
        add("Analogue 1 + 2 (Focusrite USB Audio)", "Windows WASAPI", 2, 48000.0)
        add("Microphone (Realtek(R) Audio)", "Windows WASAPI", 1, 48000.0)
        add("In 1-2 (MOTU M Series)", "Windows WDM-KS", 2, 48000.0)
        self.opened = []
        self.busy = set()             # device indexes held by "another program"
        self.only_rates = {}          # device index -> rates it accepts
        self.signal = {}              # device index -> list of per-channel arrays to play

    def query_hostapis(self):
        return [dict(name=n, default_input_device=(10 if n == "Windows WASAPI" else -1)) for n in self.APIS]

    def query_devices(self):
        return self.devs

    def InputStream(self, **kw):
        return FakeStream(self, kw)

    def _terminate(self): pass
    def _initialize(self): pass


class FakeStream:
    def __init__(self, sd, kw):
        dev = sd.devs[kw["device"]]
        if kw["device"] in sd.busy:
            raise FakeSD.PortAudioError("Error opening InputStream: Device unavailable [PaErrorCode -9985]")
        rate = kw["samplerate"] or dev["default_samplerate"]
        if kw["device"] in sd.only_rates and rate not in sd.only_rates[kw["device"]]:
            raise FakeSD.PortAudioError("Error opening InputStream: Invalid sample rate [PaErrorCode -9997]")
        if kw["channels"] > dev["max_input_channels"]:
            raise FakeSD.PortAudioError("Invalid number of channels [PaErrorCode -9998]")
        self.sd, self.kw, self.samplerate, self.dev_index = sd, kw, rate, kw["device"]
        self.running = False
        sd.opened.append(self)

    def start(self):
        self.running = True
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):                      # the "driver thread": delivers blocks as fast as it likes
        chans = self.sd.signal.get(self.dev_index)
        extra = self.kw.get("extra_settings")
        sel = getattr(extra, "channel_selectors", None)
        pos, block = 0, 512
        status = type("S", (), {"input_overflow": False})()
        while self.running and chans is not None and pos < len(chans[0]):
            cols = [chans[i] for i in sel] if sel else chans[: self.kw["channels"]]
            data = np.stack([c[pos: pos + block] for c in cols], axis=1).astype(np.float32)
            self.kw["callback"](data, len(data), None, status)
            pos += block
            time.sleep(0.0005)
        self.finished = True

    def stop(self): self.running = False
    def close(self): self.running = False


STUB_SOUNDDEVICE = r"""
# Stands in for sounddevice's own start-up code (0.5.x), which is what decides which library loads.
import os
from ctypes.util import find_library as _find_library

def _dlopen(path):
    if not os.path.isfile(path) or open(path, "rb").read(3) == b"bad":
        raise OSError("cannot load " + path)
    return path

try:
    _libname = _find_library("portaudio")
    if _libname is None:
        raise OSError("PortAudio library not found")
    _lib = _dlopen(_libname)
except OSError:
    _name = "libportaudio64bit-asio.dll" if "SD_ENABLE_ASIO" in os.environ else "libportaudio64bit.dll"
    import _sounddevice_data
    _libname = os.path.join(next(iter(_sounddevice_data.__path__)), "portaudio-binaries", _name)
    _lib = _dlopen(_libname)
"""


def run_asio_loader():
    """Which audio library loads in each kind of install. The real check, on Windows with the real
    libraries, is tools/smoke_exe.py in the GitHub build; this covers the decisions on any machine."""
    import ctypes.util, os, tempfile
    from unittest import mock
    name = audio.asio_dll_name()
    assert name == "libportaudio64bit-asio.dll", name
    original_find = ctypes.util.find_library
    saved_env = {k: os.environ.get(k) for k in ("SD_ENABLE_ASIO", "INTONATION_NO_ASIO")}

    def scenario(packaged_asio, dropped=None, env=()):
        """Build a pretend install, load the audio library the way the app does, report what loaded."""
        tmp = pathlib.Path(tempfile.mkdtemp())
        site, root = tmp / "site", tmp / "app"
        bins = site / "_sounddevice_data" / "portaudio-binaries"
        bins.mkdir(parents=True)
        (site / "_sounddevice_data" / "__init__.py").write_text("")
        (site / "sounddevice.py").write_text(STUB_SOUNDDEVICE)
        (bins / "libportaudio64bit.dll").write_bytes(b"plain")
        if packaged_asio:
            (bins / name).write_bytes(b"asio")
        (root / "asio").mkdir(parents=True)
        if dropped is not None:
            (root / "asio" / name).write_bytes(dropped)
        for k in ("SD_ENABLE_ASIO", "INTONATION_NO_ASIO"):
            os.environ.pop(k, None)
        os.environ.update(dict(env))
        for m in ("sounddevice", "_sounddevice_data"):
            sys.modules.pop(m, None)
        sys.path.insert(0, str(site))
        try:
            with mock.patch.object(audio, "_is_windows", lambda: True), \
                    mock.patch.object(audio, "app_root", lambda: root):
                mod, source, note = audio._load_sounddevice()
        finally:
            sys.path.remove(str(site))
            for m in ("sounddevice", "_sounddevice_data"):
                sys.modules.pop(m, None)
        assert ctypes.util.find_library is original_find, "the library search is put back as it was"
        return pathlib.Path(mod._libname), source, note, "SD_ENABLE_ASIO" in os.environ, root

    try:
        # the stand-alone exe: no ASIO library inside, even if the PC has SD_ENABLE_ASIO set globally
        lib, source, note, env_set, _ = scenario(packaged_asio=False, env={"SD_ENABLE_ASIO": "1"}.items())
        assert (lib.name, source, note, env_set) == ("libportaudio64bit.dll", "", "", False)
        # the launcher version: pip brought the ASIO library with it
        lib, source, note, env_set, _ = scenario(packaged_asio=True)
        assert (lib.name, source, env_set) == (name, "sounddevice package", True) and "_sounddevice_data" in str(lib)
        # the exe after the user adds the file to the asio folder
        lib, source, note, env_set, root = scenario(packaged_asio=False, dropped=b"asio")
        assert (lib, source, note, env_set) == (root / "asio" / name, "asio folder", "", False)
        # a file in the asio folder wins over the packaged one
        lib, source, note, env_set, root = scenario(packaged_asio=True, dropped=b"asio")
        assert (lib, source) == (root / "asio" / name, "asio folder")
        # a damaged or wrong file there: the app still starts, without ASIO, and says why
        lib, source, note, env_set, _ = scenario(packaged_asio=False, dropped=b"bad file")
        assert (lib.name, source, env_set) == ("libportaudio64bit.dll", "", False) and "could not be loaded" in note
        # --no-asio
        lib, source, note, env_set, _ = scenario(packaged_asio=True, dropped=b"asio",
                                                 env={"INTONATION_NO_ASIO": "1"}.items())
        assert (lib.name, source, env_set) == ("libportaudio64bit.dll", "", False)
    finally:
        for k, v in saved_env.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v
    print("audio library choice: exe without ASIO, launcher with ASIO, file added to the asio folder, "
          "damaged file, --no-asio: all as intended")


def run():
    run_asio_loader()
    fake = FakeSD()
    audio.sd = fake
    devs = audio.list_inputs()
    names = [(d.api, d.name) for d in devs]
    assert ("MME", "Speakers (Realtek(R) Audio)") not in names, "output-only devices are not offered"
    apis = audio.api_names(devs)
    print("driver types offered:", [audio.api_label(a) for a in apis])
    assert apis == ["ASIO", "Windows WASAPI", "Windows WDM-KS", "Windows DirectSound", "MME", audio.DEMO_API]
    best = audio.best_default(devs)
    print("picked by default:", best.api, "/", best.name, f"/ {best.channels} inputs / {best.samplerate/1000:g} kHz")
    assert (best.api, best.name) == ("ASIO", "MOTU M Series")
    by = {(d.api, d.name): d for d in devs}

    # a pure note on input 2 of the MOTU, something else on input 1, at 96 kHz
    fs = 96000.0
    guitar = np.concatenate([np.zeros(int(0.3 * fs)), synth.pluck(110.0 * 2 ** (7.3 / 1200), 1.9, fs), np.zeros(int(0.4 * fs))])
    other = 0.2 * np.sin(2 * np.pi * 300.0 * np.arange(len(guitar)) / fs)
    motu = by[("ASIO", "MOTU M Series")]
    fake.signal[motu.index] = [other, guitar, np.zeros_like(guitar), np.zeros_like(guitar)]

    def capture_from(dev, channel, expect_fs):
        ai = audio.AudioInput()
        box = {}
        got_fs = ai.open(dev, channel, lambda b: box["eng"].feed(b) if "eng" in box else None)
        assert got_fs == expect_fs, got_fs
        eng = capture.CaptureEngine(got_fs); eng.set_target(110.0); box["eng"] = eng
        res, t0 = None, time.time()
        while res is None and time.time() - t0 < 20:
            for ev in eng.tick():
                if ev[0] == "captured": res = ev[1]
            time.sleep(0.01)
        ai.close()
        return res, fake.opened[-1]

    res, st = capture_from(motu, 1, 96000.0)
    assert st.kw["channels"] == 1 and st.kw["extra_settings"].channel_selectors == [1], "ASIO opens just the chosen input"
    print(f"ASIO, MOTU input 2 at 96 kHz: read {dsp.cents(res.freq, 110.0):+.3f} cents (true +7.300)")
    assert res is not None and abs(dsp.cents(res.freq, 110.0) - 7.3) < 0.15

    # same interface through WASAPI at 48 kHz: channel picked out of a stereo stream
    fs2 = 48000.0
    g2 = np.concatenate([np.zeros(int(0.3 * fs2)), synth.pluck(110.0 * 2 ** (-4.1 / 1200), 1.9, fs2), np.zeros(int(0.4 * fs2))])
    wasapi = by[("Windows WASAPI", "In 1-2 (MOTU M Series)")]
    fake.signal[wasapi.index] = [0.2 * np.sin(2 * np.pi * 300.0 * np.arange(len(g2)) / fs2), g2]
    res, st = capture_from(wasapi, 1, 48000.0)
    assert st.kw["channels"] == 2 and st.kw["extra_settings"].auto_convert
    print(f"WASAPI, MOTU input 2 at 48 kHz: read {dsp.cents(res.freq, 110.0):+.3f} cents (true -4.100)")
    assert abs(dsp.cents(res.freq, 110.0) + 4.1) < 0.15

    # onboard mono mic through MME, guitar on its only channel
    mme = by[("MME", "Microphone (Realtek(R) Audio)")]
    fs3 = 44100.0
    g3 = np.concatenate([np.zeros(int(0.3 * fs3)), synth.pluck(110.0, 1.9, fs3), np.zeros(int(0.4 * fs3))])
    fake.signal[mme.index] = [g3, g3]
    res, st = capture_from(mme, 0, 44100.0)
    print(f"MME, onboard sound card at 44.1 kHz: read {dsp.cents(res.freq, 110.0):+.3f} cents (true +0.000)")
    assert st.kw["channels"] == 1 and abs(dsp.cents(res.freq, 110.0)) < 0.15

    # a device that refuses its advertised rate falls back to one it accepts
    foc = by[("Windows WASAPI", "Analogue 1 + 2 (Focusrite USB Audio)")]
    fake.only_rates[foc.index] = {44100.0}
    ai = audio.AudioInput(); assert ai.open(foc, 0, lambda b: None) == 44100.0; ai.close()
    print("sample-rate fallback: opened the Focusrite at 44.1 kHz after 48 kHz was refused")

    # the DAW has the ASIO driver: a plain-language message, not a stack trace
    fake.busy.add(motu.index)
    try:
        audio.AudioInput().open(motu, 0, lambda b: None); raise SystemExit("should have failed")
    except RuntimeError as e:
        print("driver in use ->", e)
        assert "Another program" in str(e) and "WASAPI" in str(e)
    print("AUDIO LAYER TESTS PASSED")


if __name__ == "__main__":
    run()
