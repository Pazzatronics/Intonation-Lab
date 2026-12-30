"""The measurement session: guitar setup, captured notes, save / load / export."""
from __future__ import annotations

import copy
import csv
import json
import math
import time
from dataclasses import asdict, dataclass, field

from . import theory

FORMAT_VERSION = 1


@dataclass
class Measurement:
    string: int
    fret: int
    t: float                         # when it was captured (seconds, wall clock)
    freq: float                      # settled fundamental, Hz
    freq_blend: float                # loudness-weighted blend of partials 1-5, Hz
    spread: float = 0.0              # steadiness of the reading, cents
    attack: float = 0.0              # attack pitch minus settled pitch, cents
    peak_db: float = -120.0
    settled: float = 0.0
    partial_cents: list = field(default_factory=list)
    partial_db: list = field(default_factory=list)
    inharmonicity: float | None = None
    contour_t: list = field(default_factory=list)
    contour_cents: list = field(default_factory=list)


class Session:
    def __init__(self):
        self.name = "Untitled session"
        self.tuning_name = "Standard (E A D G B E)"
        self.tuning = list(theory.TUNINGS[self.tuning_name])
        self.n_frets = 22
        self.scale_mm = 25.5 * 25.4
        self.a4 = 440.0
        self.plan = "Key frets"
        self.basis = "fundamental"          # or "blend"
        self.notes: dict[tuple[int, int], Measurement] = {}     # fretted notes
        self.opens: dict[int, list[Measurement]] = {}           # every open-string reading
        self.path: str | None = None
        self.dirty = False

    # ------------------------------------------------------------- basic facts
    @property
    def n_strings(self) -> int:
        return len(self.tuning)

    def midi(self, s: int, fret: int) -> int:
        return self.tuning[s] + fret

    def target_hz(self, s: int, fret: int) -> float:
        return theory.midi_to_hz(self.midi(s, fret), self.a4)

    def string_label(self, s: int) -> str:
        return theory.note_name(self.tuning[s])

    def string_number(self, s: int) -> int:
        return self.n_strings - s            # guitarists count from the thin string

    def hz(self, m: Measurement) -> float:
        return m.freq_blend if self.basis == "blend" and m.freq_blend > 0 else m.freq

    def plan_frets(self) -> list[int]:
        return theory.plan_frets(self.plan, self.n_frets)

    # ---------------------------------------------------------------- editing
    def snapshot(self):
        return copy.deepcopy((self.notes, self.opens))

    def restore(self, snap) -> None:
        self.notes, self.opens = copy.deepcopy(snap)
        self.dirty = True

    def add(self, m: Measurement) -> None:
        if m.fret == 0:
            self.opens.setdefault(m.string, []).append(m)
            self.opens[m.string].sort(key=lambda x: x.t)
        else:
            self.notes[(m.string, m.fret)] = m
        self.dirty = True

    def clear_note(self, s: int, fret: int) -> bool:
        if fret == 0:
            had = bool(self.opens.pop(s, None))
        else:
            had = self.notes.pop((s, fret), None) is not None
        self.dirty = self.dirty or had
        return had

    def clear_all(self) -> None:
        self.notes.clear()
        self.opens.clear()
        self.dirty = True

    def get(self, s: int, fret: int) -> Measurement | None:
        if fret == 0:
            lst = self.opens.get(s)
            return lst[-1] if lst else None
        return self.notes.get((s, fret))

    def has(self, s: int, fret: int) -> bool:
        return self.get(s, fret) is not None

    # ------------------------------------------------------------ the numbers
    def open_hz_at(self, s: int, t: float) -> float | None:
        """The open string's pitch at time t. Strings drift while you work, so a
        fretted note is compared with the open readings taken before and after it."""
        lst = self.opens.get(s)
        if not lst:
            return None
        before = [m for m in lst if m.t <= t]
        after = [m for m in lst if m.t > t]
        if before and after:
            a, b = before[-1], after[0]
            w = (t - a.t) / max(b.t - a.t, 1e-9)
            return self.hz(a) * (self.hz(b) / self.hz(a)) ** w
        return self.hz(before[-1] if before else after[0])

    def open_error(self, s: int) -> float | None:
        """How far the open string is from its nominal pitch (cents)."""
        m = self.get(s, 0)
        return None if m is None else 1200.0 * math.log2(self.hz(m) / self.target_hz(s, 0))

    def open_drift(self, s: int) -> float:
        lst = self.opens.get(s) or []
        if len(lst) < 2:
            return 0.0
        c = [1200.0 * math.log2(self.hz(m) / self.hz(lst[0])) for m in lst]
        return max(c) - min(c)

    def rel_error(self, s: int, fret: int) -> float | None:
        """Fretted note vs. where its fret should put it above its own open string."""
        if fret == 0:
            return 0.0 if self.has(s, 0) else None
        m = self.notes.get((s, fret))
        if m is None:
            return None
        ref = self.open_hz_at(s, m.t)
        if ref is None:
            return None
        return 1200.0 * math.log2(self.hz(m) / ref) - 100.0 * fret

    def abs_error(self, s: int, fret: int) -> float | None:
        """Note vs. the equal-tempered pitch for the chosen A4 (what a tuner would show)."""
        m = self.get(s, fret)
        if m is None:
            return None
        return 1200.0 * math.log2(self.hz(m) / self.target_hz(s, fret))

    def model(self) -> theory.IntonationModel:
        rel: dict[int, dict[int, float]] = {}
        for (s, fret) in self.notes:
            v = self.rel_error(s, fret)
            if v is not None:
                rel.setdefault(s, {})[fret] = v
        open_err = {s: self.open_error(s) for s in range(self.n_strings)}
        return theory.IntonationModel(self.tuning, self.n_frets, self.scale_mm, rel, open_err)

    # ----------------------------------------------------------- what is next
    def next_target(self, s: int, fret: int) -> tuple[int, int] | None:
        """Where the capture should move after (s, fret) is done. Works string by
        string from the low string, open note first, then asks for the open string
        once more at the end of each string so drift can be cancelled out."""
        plan = self.plan_frets()
        order = list(range(self.n_strings))
        order = order[s:] + order[:s]
        for i, st in enumerate(order):
            todo = [f for f in plan if not self.has(st, f)]
            if i == 0:
                later = [f for f in todo if f > fret]
                todo = later + [f for f in todo if f <= fret]
            if todo:
                return (st, todo[0])
            if self.needs_open_recheck(st):
                return (st, 0)
        return None

    def needs_open_recheck(self, s: int) -> bool:
        lst = self.opens.get(s) or []
        fretted = [m for (st, _), m in self.notes.items() if st == s]
        return len(lst) == 1 and len(fretted) >= 3 and max(m.t for m in fretted) > lst[-1].t

    def progress(self) -> tuple[int, int]:
        plan = self.plan_frets()
        total = self.n_strings * len(plan)
        done = sum(1 for s in range(self.n_strings) for f in plan if self.has(s, f))
        return done, total

    # -------------------------------------------------------------- save/load
    def to_dict(self) -> dict:
        return {
            "format": FORMAT_VERSION, "app": "Pazzatronics Intonation Lab", "name": self.name,
            "saved": time.strftime("%Y-%m-%d %H:%M:%S"),
            "guitar": {"tuning_name": self.tuning_name, "tuning_midi": self.tuning,
                       "n_frets": self.n_frets, "scale_mm": self.scale_mm, "a4": self.a4,
                       "plan": self.plan, "basis": self.basis},
            "open_strings": [asdict(m) for lst in self.opens.values() for m in lst],
            "fretted_notes": [asdict(m) for m in self.notes.values()],
        }

    def save(self, path: str) -> None:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(self.to_dict(), fh, indent=1)
        self.path, self.dirty = path, False

    @classmethod
    def load(cls, path: str) -> "Session":
        with open(path, "r", encoding="utf-8") as fh:
            d = json.load(fh)
        if "guitar" not in d or "fretted_notes" not in d:
            raise ValueError("This file is not an Intonation Lab session.")
        s = cls()
        gtr = d["guitar"]
        s.name = d.get("name", s.name)
        s.tuning_name = gtr.get("tuning_name", s.tuning_name)
        s.tuning = [int(v) for v in gtr.get("tuning_midi", s.tuning)]
        s.n_frets = int(gtr.get("n_frets", s.n_frets))
        s.scale_mm = float(gtr.get("scale_mm", s.scale_mm))
        s.a4 = float(gtr.get("a4", s.a4))
        s.plan = gtr.get("plan", s.plan) if gtr.get("plan") in theory.FRET_PLANS else s.plan
        s.basis = gtr.get("basis", s.basis)
        known = set(Measurement.__dataclass_fields__)
        for rec in d.get("open_strings", []) + d.get("fretted_notes", []):
            s.add(Measurement(**{k: v for k, v in rec.items() if k in known}))
        s.path, s.dirty = path, False
        return s

    def export_csv(self, path: str) -> None:
        with open(path, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["string_number", "open_note", "fret", "note", "target_hz", "measured_hz",
                        "relative_to_open_cents", "vs_equal_temperament_cents", "acts_out_of_place_mm",
                        "acts_out_of_place_in", "steadiness_cents", "attack_overshoot_cents",
                        "overtone_2_cents", "overtone_3_cents", "overtone_4_cents", "overtone_5_cents",
                        "inharmonicity_B"])
            for s in range(self.n_strings):
                for fret in range(0, self.n_frets + 1):
                    m = self.get(s, fret)
                    if m is None:
                        continue
                    rel = self.rel_error(s, fret)
                    ab = self.abs_error(s, fret)
                    tgt = self.target_hz(s, fret)
                    mm = None if rel is None or fret == 0 else theory.convert(rel, "mm", tgt, self.scale_mm, fret)
                    pc = (list(m.partial_cents) + [None] * 5)[:5]

                    def r(v, d=3):
                        return "" if v is None else round(v, d)
                    w.writerow([self.string_number(s), self.string_label(s), fret,
                                theory.note_name(self.midi(s, fret)), r(tgt), r(self.hz(m), 4),
                                r(rel), r(ab), r(mm), r(None if mm is None else mm / 25.4, 4),
                                r(m.spread), r(m.attack), r(pc[1]), r(pc[2]), r(pc[3]), r(pc[4]),
                                "" if m.inharmonicity is None else f"{m.inharmonicity:.3e}"])
