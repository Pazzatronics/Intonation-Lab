"""Tunings, temperaments, and the intonation / sweetening maths.

Sign convention everywhere: + cents = sharp, - cents = flat.
Strings are indexed 0..5 from the LOWEST string (low E) to the highest.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
LN2 = math.log(2.0)


def midi_to_hz(m: float, a4: float = 440.0) -> float:
    return a4 * 2.0 ** ((m - 69) / 12.0)


def note_name(m: int, octave: bool = True) -> str:
    return NOTE_NAMES[m % 12] + (str(m // 12 - 1) if octave else "")


def hz_to_midi(f: float, a4: float = 440.0) -> float:
    return 69 + 12 * math.log2(f / a4)


TUNINGS: dict[str, list[int]] = {
    "Standard (E A D G B E)": [40, 45, 50, 55, 59, 64],
    "Half step down (Eb)": [39, 44, 49, 54, 58, 63],
    "Whole step down (D)": [38, 43, 48, 53, 57, 62],
    "Drop D": [38, 45, 50, 55, 59, 64],
    "Drop C": [36, 43, 48, 53, 57, 62],
    "C standard": [36, 41, 46, 51, 55, 60],
    "B standard (baritone)": [35, 40, 45, 50, 54, 59],
    "DADGAD": [38, 45, 50, 55, 57, 62],
    "Open G (D G D G B D)": [38, 43, 50, 55, 59, 62],
    "Open D (D A D F# A D)": [38, 45, 50, 54, 57, 62],
    "Open E (E B E G# B E)": [40, 47, 52, 56, 59, 64],
}

SCALE_LENGTHS_IN: dict[str, float] = {
    '25.5 in / 647.7 mm (Strat, Tele)': 25.5,
    '25 in / 635 mm (PRS)': 25.0,
    '24.75 in / 628.7 mm (Les Paul, SG)': 24.75,
    '24 in / 609.6 mm (Jaguar, Mustang)': 24.0,
    '26.5 in / 673.1 mm (7-string, baritone)': 26.5,
    '27 in / 685.8 mm (baritone)': 27.0,
}

FRET_PLANS: dict[str, list[int] | None] = {
    "Key frets": [1, 3, 5, 7, 9, 12, 15, 17, 19, 21, 24],
    "Every fret": None,
    "12th fret only": [12],
}


def plan_frets(plan: str, n_frets: int) -> list[int]:
    """Frets to measure on each string. The open string (0) always comes first."""
    picks = FRET_PLANS.get(plan)
    frets = list(range(1, n_frets + 1)) if picks is None else [f for f in picks if f <= n_frets]
    return [0] + frets


# ------------------------------------------------------------------ temperament
# 5-limit just intonation: where each note of the chromatic scale sits when it
# is a pure whole-number ratio above the key note.
JI_RATIOS = [1 / 1, 16 / 15, 9 / 8, 6 / 5, 5 / 4, 4 / 3, 45 / 32, 3 / 2, 8 / 5, 5 / 3, 16 / 9, 15 / 8]
JI_NAMES = ["root", "minor 2nd", "major 2nd", "minor 3rd", "major 3rd", "4th", "tritone", "5th",
            "minor 6th", "major 6th", "minor 7th", "major 7th"]
#: cents each just interval differs from the equal-tempered fret (major 3rd = -13.7, 5th = +2.0 ...)
JI_OFFSETS = [1200.0 * math.log2(r) - 100.0 * i for i, r in enumerate(JI_RATIOS)]


def reference_offset(midi: int, reference: str, key_pc: int) -> float:
    """Where the chosen reference tuning puts this note, in cents from equal temperament."""
    if reference != "just":
        return 0.0
    return JI_OFFSETS[(midi - key_pc) % 12]


# ------------------------------------------------------------------------ units
UNITS = ["cents", "percent", "hz", "mm", "in"]
UNIT_LABELS = {"cents": "¢", "percent": "%", "hz": "Hz", "mm": "mm", "in": "in"}
UNIT_HELP = {
    "cents": "Cents. 100 cents = one fret, so 1 cent is 1% of the way to the next note.",
    "percent": "Percent of the note's frequency (1 cent is about 0.058%).",
    "hz": "Hertz above or below the target frequency.",
    "mm": "How far the fret acts out of place, in millimetres. + means it plays as if it "
          "were too close to the bridge (sharp).",
    "in": "How far the fret acts out of place, in inches. + means it plays as if it were "
          "too close to the bridge (sharp).",
}


def convert(c: float, unit: str, target_hz: float, scale_mm: float, fret: int) -> float:
    if unit == "cents":
        return c
    ratio = 2.0 ** (c / 1200.0)
    if unit == "percent":
        return 100.0 * (ratio - 1.0)
    if unit == "hz":
        return target_hz * (ratio - 1.0)
    length = scale_mm / 2.0 ** (fret / 12.0)          # vibrating length when fretted there
    mm = length * (1.0 - 1.0 / ratio)
    return mm if unit == "mm" else mm / 25.4


def format_value(v: float, unit: str) -> str:
    digits = {"cents": 1, "percent": 2, "hz": 2, "mm": 2, "in": 3}[unit]
    s = f"{v:+.{digits}f}"
    if float(s) == 0:
        s = s.replace("-", "+")
    return s.replace("-", "\u2212")


def fmt_len(mm: float) -> str:
    """Both unit systems, always."""
    return f"{abs(mm):.2f} mm ({abs(mm) / 25.4:.3f} in)"


# --------------------------------------------------------------- nut/saddle fit
def g(fret: int) -> float:
    """How strongly a saddle move acts at this fret (0 at the nut, 1 at fret 12)."""
    return 2.0 ** (fret / 12.0) - 1.0


@dataclass
class StringFit:
    ok: bool = False
    basis: str = ""             # "fit" (several frets) or "12th" (classic single check)
    n: int = 0
    nut_c: float = 0.0          # sharpness every fretted note shares (cents)
    saddle_c12: float = 0.0     # extra sharpness that grows up the neck, cents at fret 12
    resid_rms: float = 0.0      # what the two-part model does not explain
    nut_excess: float | None = None   # extra sharpness on frets 1-3 (high nut slot)
    saddle_mm: float = 0.0      # + = move the saddle back, away from the neck
    nut_mm: float = 0.0         # equivalent nut compensation, + = toward the bridge
    saddle_se_mm: float = 0.0   # one-sigma uncertainty of saddle_mm


def fit_string(rel: dict[int, float], scale_mm: float) -> StringFit:
    """Split a string's errors into a nut-end part (the same on every fret) and a
    saddle-end part (grows up the neck as 2^(n/12) - 1).

    Moving the saddle back by d lowers fret n by (1200/ln2) * (d/L) * (2^(n/12) - 1)
    cents relative to the open string; shortening the open string at the nut by d
    lowers every fretted note by (1200/ln2) * (d/L)."""
    frets = sorted(f for f in rel if f > 0)

    def spans(fs):
        return len(fs) >= 3 and g(max(fs)) - g(min(fs)) >= 0.35

    upper = [f for f in frets if f >= 4]
    use = upper if spans(upper) else frets
    if spans(use):
        a_mat = np.array([[1.0, g(f)] for f in use])
        y = np.array([rel[f] for f in use])
        (a, b), *_ = np.linalg.lstsq(a_mat, y, rcond=None)
        err = a_mat @ np.array([a, b]) - y
        resid = float(np.sqrt(np.mean(err ** 2)))
        # Uncertainty of the saddle term. Never trust scatter below half a cent:
        # finger pressure alone moves a fretted note by about that much.
        s2 = max(float(err @ err) / max(1, len(use) - 2), 0.5 ** 2)
        se_b = float(np.sqrt(s2 * np.linalg.inv(a_mat.T @ a_mat)[1, 1]))
        low = [f for f in frets if f <= 3 and f not in use]
        excess = float(np.mean([rel[f] - (a + b * g(f)) for f in low])) if low else None
        fit = StringFit(True, "fit", len(use), float(a), float(b), resid, excess)
    elif 12 in rel:
        fit = StringFit(True, "12th", 1, 0.0, float(rel[12]), 0.0, None)
        se_b = 1.0                                   # one reading: good to about a cent
    else:
        return StringFit(False)
    fit.saddle_se_mm = se_b * scale_mm * LN2 / 1200.0
    fit.saddle_mm = fit.saddle_c12 * scale_mm * LN2 / 1200.0
    fit.nut_mm = fit.nut_c * scale_mm * LN2 / 1200.0
    return fit


# ----------------------------------------------------------------------- chords
@dataclass(frozen=True)
class Chord:
    key: str                # shape id, e.g. "G" or "E@5"
    name: str               # what it sounds as in the current tuning
    frets: tuple            # per string, low to high; None = not played
    root_string: int
    group: str              # "open" or "barre"


#: Fingerings for standard-interval tunings: (shape id, frets low->high, root string, group).
#: They move with the tuning: tuned down a half step the "E" shape sounds Eb, and
#: the names and maths follow.
_SHAPES = [
    ("E", (0, 2, 2, 1, 0, 0), 0, "open"),
    ("A", (None, 0, 2, 2, 2, 0), 1, "open"),
    ("D", (None, None, 0, 2, 3, 2), 2, "open"),
    ("G", (3, 2, 0, 0, 0, 3), 0, "open"),
    ("C", (None, 3, 2, 0, 1, 0), 1, "open"),
    ("Em", (0, 2, 2, 0, 0, 0), 0, "open"),
    ("Am", (None, 0, 2, 2, 1, 0), 1, "open"),
    ("Dm", (None, None, 0, 2, 3, 1), 2, "open"),
    ("E@1", (1, 3, 3, 2, 1, 1), 0, "barre"),
    ("Em@2", (2, 4, 4, 2, 2, 2), 0, "barre"),
    ("A@2", (None, 2, 4, 4, 4, 2), 1, "barre"),
    ("Am@2", (None, 2, 4, 4, 3, 2), 1, "barre"),
    ("E@5", (5, 7, 7, 6, 5, 5), 0, "barre"),
    ("A@5", (None, 5, 7, 7, 7, 5), 1, "barre"),
    ("E@7", (7, 9, 9, 8, 7, 7), 0, "barre"),
]

#: (label template, shape ids, semitones from the low string to the key note or None)
_CHORD_SETS = [
    ("Key of {} (I, IV, V, vi)", ["G", "C", "D", "Em"], 3),
    ("Key of {} (I, IV, V, vi)", ["C", "E@1", "G", "Am"], 8),
    ("Key of {} (I, IV, V, vi)", ["D", "G", "A", "Am@2"], 10),
    ("Key of {} (I, IV, V, vi)", ["A", "D", "E", "Em@2"], 5),
    ("Key of {} (I, IV, V)", ["E", "A", "A@2"], 0),
    ("All open chords", ["E", "A", "D", "G", "C", "Em", "Am", "Dm"], None),
    ("Barre chords", ["E@1", "Em@2", "A@2", "Am@2", "E@5", "A@5", "E@7"], None),
]


def chords_for_tuning(tuning: list[int], n_frets: int) -> list[Chord]:
    """Chord shapes that make sense in this tuning, named for how they sound in it."""
    steps = [b - a for a, b in zip(tuning, tuning[1:])]
    out: list[Chord] = []
    if steps == [5, 5, 5, 4, 5]:
        for key, frets, root_s, group in _SHAPES:
            if max(f or 0 for f in frets) > n_frets:
                continue
            root = tuning[root_s] + frets[root_s]
            pcs = {(tuning[s] + f - root) % 12 for s, f in enumerate(frets) if f is not None}
            name = note_name(root, False) + ("m" if 3 in pcs else "")
            if group == "barre":
                name += f" (barre, fret {min(f for f in frets if f is not None)})"
            out.append(Chord(key, name, frets, root_s, group))
        return out
    for third in (4, 3):                         # open major / minor tunings: straight barres
        for root_s in range(len(tuning)):
            rel = sorted({(m - tuning[root_s]) % 12 for m in tuning})
            if rel == [0, third, 7]:
                for f in (0, 5, 7):
                    if f <= n_frets:
                        name = note_name(tuning[root_s] + f, False) + ("m" if third == 3 else "")
                        name += " (open strings)" if f == 0 else f" (barre, fret {f})"
                        out.append(Chord(f"bar{f}", name, tuple([f] * len(tuning)), root_s,
                                         "open" if f == 0 else "barre"))
                return out
    return out


def chord_sets(tuning: list[int], chords: list[Chord]) -> dict[str, list[Chord]]:
    """Named groups of chords to sweeten for."""
    by_key = {c.key: c for c in chords}
    if not chords:
        return {}
    if chords[0].key.startswith("bar"):
        return {"Open strings and barres": list(chords)}
    out: dict[str, list[Chord]] = {}
    for label, keys, semis in _CHORD_SETS:
        members = [by_key[k] for k in keys if k in by_key]
        if len(members) < 2:
            continue
        out[label.format(note_name(tuning[0] + semis, False)) if semis is not None else label] = members
    return out


# -------------------------------------------------------------------- the model
SWEETEN_MODES = [
    ("off", "Off",
     "The map shows your guitar exactly as you measured it."),
    ("straight", "Straight tuner",
     "Every open string dead on the tuner, the usual way to tune. Use this as the baseline."),
    ("balanced", "Balanced to your frets",
     "Each open string is nudged so the notes you actually fret average out in tune, instead of "
     "the open string being perfect and every fretted note running sharp."),
    ("taylor", "James Taylor offsets",
     "His published offsets: every string a few cents flat, more on the bass side. It allows for "
     "strings going sharp when fretted, plucked hard or capoed."),
    ("chords", "Chord-tuned",
     "Open strings are nudged so the thirds and fifths in the chords you pick land closer to "
     "pure, beat-free intervals. Sweeter in those chords, a little rougher elsewhere."),
]
TAYLOR_OFFSETS = [-12.0, -10.0, -8.0, -4.0, -6.0, -3.0]      # low E to high E, cents
ZONES = {"Frets 0-5 (open position)": (0, 5), "Frets 0-12": (0, 12), "Whole neck": (0, 99),
         "Frets 5-17 (up the neck)": (5, 17)}
MAX_OFFSET = 15.0


class IntonationModel:
    """Everything the screens need, worked out from the measured notes.

    rel[s][fret]  = measured error of that fretted note relative to its own open string (cents)
    open_err[s]   = how far the open string itself is from its nominal pitch (cents), or None
    """

    def __init__(self, tuning: list[int], n_frets: int, scale_mm: float,
                 rel: dict[int, dict[int, float]], open_err: dict[int, float | None]):
        self.tuning = list(tuning)
        self.n_strings = len(tuning)
        self.n_frets = n_frets
        self.scale_mm = scale_mm
        self.rel = {s: dict(rel.get(s, {})) for s in range(self.n_strings)}
        self.open_err = {s: open_err.get(s) for s in range(self.n_strings)}
        self.fits = {s: fit_string(self.rel[s], scale_mm) for s in range(self.n_strings)}
        self.chords = chords_for_tuning(self.tuning, n_frets)
        self.chord_sets = chord_sets(self.tuning, self.chords)

    # -- lookups
    def midi(self, s: int, fret: int) -> int:
        return self.tuning[s] + fret

    def measured_count(self) -> int:
        return sum(len(v) for v in self.rel.values())

    def estimate_rel(self, s: int, fret: int, apply_saddle: bool = False) -> float:
        """Relative error at any fret: measured if we have it, otherwise read between
        the nearest measured frets (or from the fit beyond the last one)."""
        v = self._estimate(s, fret)
        fit = self.fits[s]
        if apply_saddle and fit.ok:
            v -= fit.saddle_c12 * g(fret)
        return v

    def _estimate(self, s: int, fret: int) -> float:
        if fret == 0:
            return 0.0
        pts = self.rel[s]
        if fret in pts:
            return pts[fret]
        if not pts:
            return 0.0
        known = sorted(pts)
        lower = [f for f in known if f < fret]
        upper = [f for f in known if f > fret]
        lo = lower[-1] if lower else 0
        lo_v = pts[lo] if lower else 0.0
        if upper:
            hi = upper[0]
            return lo_v + (pts[hi] - lo_v) * (fret - lo) / (hi - lo)
        fit = self.fits[s]
        if fit.ok and fit.basis == "fit":
            return fit.nut_c + fit.saddle_c12 * g(fret) + (lo_v - (fit.nut_c + fit.saddle_c12 * g(lo)))
        return lo_v

    # -- sweetening
    def offsets(self, mode: str, zone: tuple = (0, 5), chords: list[Chord] | None = None,
                strength: float = 0.6) -> list[float]:
        """Open-string tuning offsets (cents from the straight tuner) for a sweetening mode."""
        n = self.n_strings
        if mode == "off":
            return [self.open_err[s] or 0.0 for s in range(n)]
        if mode == "balanced":
            out = []
            for s in range(n):
                vals = [v for f, v in self.rel[s].items() if zone[0] <= f <= zone[1]]
                if not vals:
                    out.append(0.0)
                    continue
                if zone[0] == 0:
                    vals.append(0.0)                      # the open string counts as a note too
                out.append(float(np.clip(-np.mean(vals), -MAX_OFFSET, MAX_OFFSET)))
            return out
        if mode == "taylor":
            return (TAYLOR_OFFSETS + [0.0] * n)[:n] if n == 6 else [0.0] * n
        if mode == "chords" and chords:
            return self._chord_offsets(chords, strength)
        return [0.0] * n

    def _chord_offsets(self, chords: list[Chord], strength: float) -> list[float]:
        """Least-squares open-string offsets that pull the chosen chords toward just
        intervals, using the measured intonation at the frets those chords use.
        Each chord may float up or down as a whole; only its internal intervals matter."""
        n = self.n_strings
        rows, rhs = [], []
        for ci, ch in enumerate(chords):
            root = self.midi(ch.root_string, ch.frets[ch.root_string])
            for s, fret in enumerate(ch.frets):
                if fret is None:
                    continue
                row = np.zeros(n + len(chords))
                row[s] = 1.0
                row[n + ci] = -1.0
                rows.append(row)
                rhs.append(JI_OFFSETS[(self.midi(s, fret) - root) % 12] - self.estimate_rel(s, fret))
        for s in range(n):                               # keep the offsets small and the answer unique
            row = np.zeros(n + len(chords))
            row[s] = 0.15
            rows.append(row)
            rhs.append(0.0)
        sol, *_ = np.linalg.lstsq(np.array(rows), np.array(rhs), rcond=None)
        return [float(np.clip(strength * v, -MAX_OFFSET, MAX_OFFSET)) for v in sol[:n]]

    # -- what you would hear
    def abs_error(self, s: int, fret: int, offsets: list[float], apply_saddle: bool = False) -> float:
        """Error of a note against the equal-tempered pitch, with the open strings
        tuned to `offsets`."""
        return offsets[s] + self.estimate_rel(s, fret, apply_saddle)

    def map_rms(self, offsets: list[float], apply_saddle: bool = False,
                reference: str = "et", key_pc: int = 4) -> float | None:
        vals = []
        for s in range(self.n_strings):
            for fret in [0] + sorted(self.rel[s]):
                if fret == 0 and not self.rel[s]:
                    continue
                vals.append(self.abs_error(s, fret, offsets, apply_saddle)
                            - reference_offset(self.midi(s, fret), reference, key_pc))
        return float(np.sqrt(np.mean(np.square(vals)))) if vals else None

    def chord_impurity(self, ch: Chord, offsets: list[float] | None,
                       apply_saddle: bool = False) -> float:
        """How far the chord's internal intervals are from pure, as an RMS in cents.
        offsets=None gives the figure for a theoretically perfect equal-tempered guitar."""
        root = self.midi(ch.root_string, ch.frets[ch.root_string])
        d = []
        for s, fret in enumerate(ch.frets):
            if fret is None:
                continue
            e = 0.0 if offsets is None else self.abs_error(s, fret, offsets, apply_saddle)
            d.append(e - JI_OFFSETS[(self.midi(s, fret) - root) % 12])
        d = np.array(d)
        return float(np.sqrt(np.mean((d - d.mean()) ** 2)))
