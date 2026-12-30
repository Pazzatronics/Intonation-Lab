"""A simulated guitar: used by Demo mode and by the self-tests.

The string model is deliberately realistic in the ways that matter to a tuner:
stiff-string overtones that run sharp, a pitch that starts sharp and settles,
partials that die at different rates, a pick transient, hum and hiss.
"""
from __future__ import annotations

import numpy as np


def pluck(f1: float, dur: float, fs: float, B: float = 1.0e-4, glide_cents: float = 5.0,
          glide_tau: float = 0.10, level: float = 0.25, pick_pos: float = 0.17,
          t60: float = 5.0, noise_db: float = -78.0, hum_db: float = -70.0,
          rng: np.random.Generator | None = None, overtone_t60: float | None = None) -> np.ndarray:
    """One plucked note whose *settled fundamental* is exactly f1 Hz."""
    rng = rng or np.random.default_rng(0)
    n = int(dur * fs)
    t = np.arange(n) / fs
    glide = 2.0 ** (glide_cents * np.exp(-t / glide_tau) / 1200.0)
    out = np.zeros(n)
    k = 1
    while k <= 24:
        fk = k * f1 * np.sqrt((1 + B * k * k) / (1 + B))
        if fk > 0.45 * fs:
            break
        phase = 2 * np.pi * np.cumsum(fk * glide) / fs + rng.uniform(0, 2 * np.pi)
        ak = (abs(np.sin(np.pi * k * pick_pos)) + 0.05) / k ** 1.15
        decay = np.exp(-t * (6.91 / t60) * (1 + 0.22 * (k - 1)))
        if overtone_t60 is not None and k > 1:        # overtones that die much faster than the fundamental
            decay = np.exp(-t * 6.91 / overtone_t60)
        out += ak * decay * np.sin(phase)
        k += 1
    out *= 1 - np.exp(-t / 0.0015)
    out += 0.4 * rng.standard_normal(n) * np.exp(-t / 0.004)      # pick click
    out *= level / (np.max(np.abs(out)) + 1e-12)
    out += 10 ** (noise_db / 20) * rng.standard_normal(n)
    out += 10 ** (hum_db / 20) * np.sin(2 * np.pi * 60.0 * t)
    return out


class DemoGuitar:
    """A guitar with believable intonation faults, for trying the app with no
    interface plugged in. Low E at index 0."""

    def __init__(self, open_hz: list[float], seed: int = 7):
        rng = np.random.default_rng(seed)
        self.open_hz = list(open_hz)
        n = len(open_hz)
        self.tuning_error = rng.uniform(-6, 6, n)                 # how far each open string is off
        self.nut_term = np.linspace(2.6, 0.9, n) + rng.uniform(-0.5, 0.5, n)
        self.saddle_term = rng.uniform(-3.5, 5.0, n)              # cents at fret 12
        self.nut_excess = np.linspace(2.2, 0.6, n)                # extra sharpness at frets 1-3
        self.fret_noise = rng.normal(0, 0.45, (n, 25))
        self.B = np.array([1.2e-4, 0.9e-4, 0.7e-4, 1.6e-4, 0.8e-4, 0.4e-4])[:n]
        self.rng = rng

    def true_relative_error(self, s: int, fret: int) -> float:
        if fret == 0:
            return 0.0
        g = 2.0 ** (fret / 12.0) - 1.0
        extra = self.nut_excess[s] * np.exp(-(fret - 1) / 1.6)
        return float(self.nut_term[s] + self.saddle_term[s] * g + extra + self.fret_noise[s, fret])

    def freq(self, s: int, fret: int) -> float:
        open_f = self.open_hz[s] * 2.0 ** (self.tuning_error[s] / 1200.0)
        return open_f * 2.0 ** ((100.0 * fret + self.true_relative_error(s, fret)) / 1200.0)

    def note(self, s: int, fret: int, fs: float, dur: float = 1.9) -> np.ndarray:
        b = float(self.B[s]) * 4.0 ** (fret / 12.0)               # shorter string = stiffer
        t60 = max(1.6, 6.0 - 0.12 * fret - 0.5 * s)
        return pluck(self.freq(s, fret), dur, fs, B=b, glide_cents=float(self.rng.uniform(3, 7)),
                     t60=t60, rng=self.rng)
