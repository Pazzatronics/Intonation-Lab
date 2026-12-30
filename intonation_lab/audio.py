"""Audio input: every driver type Windows offers, ASIO included, plus Demo mode.

ASIO: the sounddevice package ships two PortAudio builds on Windows and only
loads the ASIO one when SD_ENABLE_ASIO is set *before* the import, so that is
done here. With it set, an interface shows up once per driver type (ASIO,
WASAPI, WDM-KS, DirectSound, MME) and any of them can be used.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

import numpy as np

from . import synth

# sounddevice looks only at whether SD_ENABLE_ASIO exists, not at its value.
if os.environ.get("INTONATION_NO_ASIO") == "1":      # see --no-asio in __main__
    os.environ.pop("SD_ENABLE_ASIO", None)
else:
    os.environ.setdefault("SD_ENABLE_ASIO", "1")
try:
    import sounddevice as sd
    SD_ERROR = ""
except Exception as exc:                      # no PortAudio on this machine
    sd = None
    SD_ERROR = str(exc)

DEMO_API = "Demo (no interface needed)"
API_ORDER = ["ASIO", "Windows WASAPI", "Windows WDM-KS", "Windows DirectSound", "MME"]
API_LABELS = {
    "ASIO": "ASIO",
    "Windows WASAPI": "WASAPI (standard Windows audio)",
    "Windows WDM-KS": "WDM-KS",
    "Windows DirectSound": "DirectSound",
    "MME": "MME (oldest, most compatible)",
}
PREFERRED_NAMES = ("motu", "focusrite", "scarlett", "clarett", "audient", "universal audio",
                   "presonus", "steinberg", "behringer", "umc", "ssl", "rme", "apollo", "volt")


@dataclass(frozen=True)
class InputDevice:
    index: int
    name: str
    api: str
    channels: int
    samplerate: float
    is_default: bool = False

    @property
    def label(self) -> str:
        return self.name


DEMO_DEVICE = InputDevice(-1, "Simulated guitar", DEMO_API, 1, 48000.0)


def rescan() -> None:
    """Re-read the device list (after plugging an interface in)."""
    if sd is None:
        return
    try:
        sd._terminate()
        sd._initialize()
    except Exception:
        pass


def list_inputs() -> list[InputDevice]:
    out: list[InputDevice] = []
    if sd is not None:
        try:
            apis = sd.query_hostapis()
            for i, d in enumerate(sd.query_devices()):
                if d.get("max_input_channels", 0) < 1:
                    continue
                api = apis[d["hostapi"]]
                out.append(InputDevice(i, d["name"], api["name"], int(d["max_input_channels"]),
                                       float(d["default_samplerate"] or 48000.0),
                                       api.get("default_input_device", -1) == i))
        except Exception:
            pass
    out.append(DEMO_DEVICE)
    return out


def api_names(devices: list[InputDevice]) -> list[str]:
    present = {d.api for d in devices}
    ordered = [a for a in API_ORDER if a in present]
    ordered += sorted(a for a in present if a not in API_ORDER and a != DEMO_API)
    return ordered + [DEMO_API]


def api_label(api: str) -> str:
    return API_LABELS.get(api, api)


def best_default(devices: list[InputDevice]) -> InputDevice:
    """Pick a sensible starting device: a real interface's ASIO driver if there is
    one, otherwise the Windows default input, otherwise Demo."""
    real = [d for d in devices if d.api != DEMO_API]
    for api in ("ASIO", "Windows WASAPI"):
        for d in real:
            if d.api == api and any(k in d.name.lower() for k in PREFERRED_NAMES):
                return d
    for d in real:
        if d.api == "Windows WASAPI" and d.is_default:
            return d
    for d in real:
        if d.is_default:
            return d
    return real[0] if real else DEMO_DEVICE


def friendly_error(exc: Exception, dev: InputDevice) -> str:
    text = str(exc)
    if dev.api == "ASIO":
        return (f"Couldn't open the ASIO driver for {dev.name}. Another program (a DAW, usually) "
                "may be holding it. Close that program, or choose the same interface under WASAPI.")
    if "sample rate" in text.lower():
        return (f"{dev.name} refused the sample rate. Set it to 44.1 or 48 kHz in Windows sound "
                "settings or the interface's control panel, then try again.")
    if "channel" in text.lower():
        return f"{dev.name} doesn't have that input channel. Pick a lower input number."
    return f"Couldn't open {dev.name}. {text.splitlines()[0] if text else ''}".strip()


class AudioInput:
    """One mono input stream from a chosen device and channel."""

    def __init__(self):
        self.stream = None
        self.fs = 0.0
        self.overflowed = False

    def open(self, dev: InputDevice, channel: int, on_block) -> float:
        if sd is None:
            raise RuntimeError("Audio support isn't installed (sounddevice / PortAudio). " + SD_ERROR)
        self.close()
        col = 0

        def callback(indata, frames, time_info, status):
            if status and status.input_overflow:
                self.overflowed = True
            on_block(indata[:, col])

        base = dict(device=dev.index, dtype="float32", callback=callback, latency="high")
        attempts = []
        if dev.api == "ASIO":
            # ASIO lets us open just the one input we want
            attempts.append(dict(channels=1, extra_settings=sd.AsioSettings(channel_selectors=[channel])))
        else:
            col = channel
            n_ch = min(dev.channels, channel + 1)
            if dev.api == "Windows WASAPI":
                try:
                    attempts.append(dict(channels=n_ch, extra_settings=sd.WasapiSettings(auto_convert=True)))
                except TypeError:
                    pass
            attempts.append(dict(channels=n_ch))
        last: Exception | None = None
        for extra in attempts:
            for rate in (None, 48000.0, 44100.0, 96000.0):
                try:
                    st = sd.InputStream(samplerate=rate, **base, **extra)
                    st.start()
                    self.stream, self.fs = st, float(st.samplerate)
                    return self.fs
                except Exception as exc:       # try the next rate / setting
                    last = exc
        raise RuntimeError(friendly_error(last or RuntimeError("unknown error"), dev))

    def close(self) -> None:
        if self.stream is not None:
            try:
                self.stream.stop()
                self.stream.close()
            except Exception:
                pass
        self.stream = None


class DemoSource:
    """Plays the simulated guitar into the capture engine, one note per target,
    so the whole app can be tried (and tested) with nothing plugged in."""

    fs = 48000.0

    def __init__(self, open_hz: list[float], seed: int = 7):
        self.guitar = synth.DemoGuitar(open_hz, seed)
        self._pending = np.zeros(0)
        self._gap = 0.4                      # seconds of quiet before the next pluck
        self._rng = np.random.default_rng(seed + 1)
        self._t = 0

    def pump(self, seconds: float, target: tuple[int, int] | None, armed: bool) -> np.ndarray:
        n = int(round(seconds * self.fs))
        out = np.zeros(n)
        if len(self._pending):
            take = min(n, len(self._pending))
            out[:take] = self._pending[:take]
            self._pending = self._pending[take:]
            if not len(self._pending):
                self._gap = 0.45
        else:
            self._gap -= seconds
            if self._gap <= 0 and target is not None and armed:
                self._pending = self.guitar.note(target[0], target[1], self.fs)
        t = (self._t + np.arange(n)) / self.fs
        out = out + 10 ** (-78 / 20) * self._rng.standard_normal(n) + 10 ** (-72 / 20) * np.sin(2 * np.pi * 60 * t)
        self._t += n
        return out.astype(np.float32)
