"""Turns a live audio stream into captured notes.

The audio driver thread only ever calls feed(); everything else runs on the
screen-refresh timer via tick(), so no audio driver can stall the interface.
"""
from __future__ import annotations

import queue
from collections import deque

import numpy as np

from . import dsp

RECORD_SECONDS = 1.45        # a little past the end of dsp.SETTLE_WINDOW
PRE_ROLL = 0.08
CHECK_AT = 0.30              # when a recording is checked for "is this the right note?"
WRONG_NOTE_CENTS = 80.0
COOLDOWN = 0.25
ONSET_DB = 6.0


class CaptureEngine:
    ARMED, RECORDING, COOLDOWN_STATE = "armed", "recording", "cooldown"

    def __init__(self, fs: float):
        self.fs = float(fs)
        self._q: queue.SimpleQueue = queue.SimpleQueue()
        self._buf = np.zeros(int(self.fs * 8), dtype=np.float32)
        self._n = 0                       # samples written so far
        self.target: float | None = None
        self.state = self.ARMED
        self.floor_db = -75.0
        self._levels: deque = deque(maxlen=6)
        self._onset_n = 0
        self._checked = False
        self._cool_until = 0
        self._near = 0
        self._fresh = True                # silence (or a new target) seen since the last capture
        self._last_peak = -120.0
        self.clip = False
        self.last_segment: np.ndarray | None = None     # audio behind the latest verdict
        self.last_result = None                         # dsp.NoteResult behind the latest verdict

    # -------------------------------------------------------- audio thread side
    def feed(self, block: np.ndarray) -> None:
        self._q.put(np.asarray(block, dtype=np.float32).copy())

    # ------------------------------------------------------------ helpers
    def _drain(self) -> int:
        got = 0
        size = len(self._buf)
        while True:
            try:
                b = self._q.get_nowait()
            except queue.Empty:
                break
            if len(b) >= size:
                b = b[-size:]
            if np.max(np.abs(b), initial=0.0) >= 0.985:
                self.clip = True
            i = self._n % size
            first = min(len(b), size - i)
            self._buf[i: i + first] = b[:first]
            if first < len(b):
                self._buf[: len(b) - first] = b[first:]
            self._n += len(b)
            got += len(b)
        return got

    def _span(self, n0: int, n1: int) -> np.ndarray:
        size = len(self._buf)
        n0 = max(n0, self._n - size, 0)
        idx = np.arange(n0, n1) % size
        return self._buf[idx].astype(np.float64)

    def _last(self, seconds: float) -> np.ndarray:
        return self._span(self._n - int(seconds * self.fs), self._n)

    def set_target(self, hz: float | None) -> None:
        if hz != self.target:
            self.target = hz
            self._near = 0
            self._fresh = True
            if self.state == self.RECORDING:
                self.state = self.ARMED

    @property
    def gate_db(self) -> float:
        return max(self.floor_db + 14.0, -58.0)

    # ---------------------------------------------------------------- UI side
    def tick(self) -> list[tuple]:
        """Process whatever audio has arrived. Returns a list of events:
        ("level", dBFS) ("live", Hz, clarity) ("state", name, progress 0..1)
        ("captured", NoteResult) ("rejected", reason) ("wrong", heard Hz)"""
        ev: list[tuple] = []
        if self._drain() == 0 or self._n < int(0.05 * self.fs):
            return ev
        lvl = dsp.level_db(self._last(0.04))
        ev.append(("level", lvl))

        # slow-rising, fast-falling noise floor
        self.floor_db = lvl if lvl < self.floor_db else min(self.floor_db + 0.02, lvl)
        gate = self.gate_db
        if lvl < gate:
            self._fresh = True

        live = None
        if lvl > gate and self._n > int(0.25 * self.fs):
            try:
                live = dsp.live_pitch(self._last(0.24), self.fs, self.target)
            except Exception:            # never let one bad buffer stop the meter
                live = None
        if live:
            ev.append(("live", live[0], live[1]))

        prev_min = min(self._levels) if self._levels else lvl
        self._levels.append(lvl)

        if self.state == self.COOLDOWN_STATE and self._n >= self._cool_until:
            self.state = self.ARMED

        if self.state == self.ARMED and self.target:
            onset = lvl > gate and (lvl - prev_min) >= ONSET_DB
            near = bool(live and live[1] > 0.8 and abs(dsp.cents(live[0], self.target)) < WRONG_NOTE_CENTS)
            self._near = self._near + 1 if near else 0
            if onset:
                self._start(self._n - int(0.07 * self.fs))
            elif self._near >= 4 and self._fresh:
                self._start(self._n - int(0.28 * self.fs))

        elif self.state == self.RECORDING:
            elapsed = (self._n - self._onset_n) / self.fs
            self._last_peak = max(self._last_peak, lvl)
            if not self._checked and elapsed >= CHECK_AT:
                self._checked = True
                if live is None or live[1] < 0.75:
                    self.state = self.ARMED          # a thump or a squeak, not a note
                elif abs(dsp.cents(live[0], self.target)) > WRONG_NOTE_CENTS:
                    self.state = self.ARMED
                    if live[1] > 0.85:
                        ev.append(("wrong", live[0]))
            died = lvl < gate and elapsed > 0.5
            if self.state == self.RECORDING and (elapsed >= RECORD_SECONDS or died):
                seg = self._span(self._onset_n - int(PRE_ROLL * self.fs), self._n)
                res = dsp.analyze_note(seg, self.fs, self.target)
                self.last_segment, self.last_result = seg, res
                self._fresh = False
                self._near = 0
                if res.ok:
                    self.state = self.COOLDOWN_STATE
                    self._cool_until = self._n + int(COOLDOWN * self.fs)
                    ev.append(("captured", res))
                elif res.kind == "off_note":
                    self.state = self.ARMED
                    ev.append(("wrong", res.heard))
                else:
                    self.state = self.ARMED
                    ev.append(("rejected", res.reason))

        prog = 0.0
        if self.state == self.RECORDING:
            prog = float(np.clip((self._n - self._onset_n) / self.fs / RECORD_SECONDS, 0, 1))
        ev.append(("state", self.state, prog))
        return ev

    def _start(self, onset_n: int) -> None:
        self.state = self.RECORDING
        self._onset_n = max(onset_n, 0)
        self._checked = False
        self._last_peak = -120.0
        self._near = 0
