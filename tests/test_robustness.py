"""Things that are NOT a single plucked note must never be captured.

Written after the first run on a real interface (30 Dec 2026): with a live input that
was not a clean single note, v0.1 recorded wild values and moved on. Each case below
streams a nuisance signal into the capture engine and requires zero captures; the last
block checks that realistic, imperfect notes are still captured accurately.
"""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import numpy as np
from intonation_lab import capture, dsp, synth

FS = 48000.0
TARGETS = {"E2": 82.41, "A2": 110.0, "A#2": 116.54, "B2": 123.47, "F#3": 185.0, "G3": 196.0,
           "B3": 246.94, "D4": 293.66, "E4": 329.63, "A4": 440.0}


def stream(signal, target_hz, fs=FS):
    """Feed a whole signal through the engine in 30 ms steps. Returns (captures, events)."""
    eng = capture.CaptureEngine(fs)
    eng.set_target(target_hz)
    step = int(0.03 * fs)
    caps, kinds = [], []
    for i in range(0, len(signal) - step, step):
        eng.feed(signal[i:i + step])
        for ev in eng.tick():
            if ev[0] == "captured":
                caps.append(ev[1])
            elif ev[0] in ("rejected", "wrong"):
                kinds.append(ev[0])
    return caps, kinds


def db(x):
    return 10 ** (x / 20)


def bursts(n, rng, base_db=-35.0, jump_db=12.0, every=1.1, fs=FS):
    """A level that keeps jumping, like a live input: this is what trips the onset detector."""
    env = np.full(n, db(base_db))
    t = 0.3
    while t * fs < n:
        a, b = int(t * fs), int(min(n, (t + rng.uniform(0.3, 1.6)) * fs))
        env[a:b] *= db(jump_db)
        t += every + rng.uniform(0, 0.8)
    return env


def run():
    rng = np.random.default_rng(11)
    n = int(24 * FS)
    t = np.arange(n) / FS
    total = {}

    def expect_none(name, sig):
        got = 0
        for label, hz in TARGETS.items():
            caps, _ = stream(sig, hz)
            got += len(caps)
            assert not caps, f"{name}: captured {len(caps)} junk reading(s) for target {label}, first {caps[0].freq:.2f} Hz"
        total[name] = got

    # 1. hiss with a jumping level
    expect_none("white noise bursts", rng.standard_normal(n) * bursts(n, rng))
    # 2. rumble / low-passed noise
    low = np.convolve(rng.standard_normal(n), np.hanning(400) / 200, mode="same")
    expect_none("low rumble bursts", low / np.abs(low).max() * 0.5 * bursts(n, rng, -30))
    # 3. mains buzz whose level steps when the strings are touched (60 Hz and its harmonics
    #    sit within half a semitone of B2, F#3, B3 and D4)
    buzz = sum(np.sin(2 * np.pi * 60 * k * t + k) / k for k in range(1, 30))
    expect_none("60 Hz buzz steps", buzz / np.abs(buzz).max() * bursts(n, rng, -38, 14, every=2.0))
    buzz50 = sum(np.sin(2 * np.pi * 50 * k * t + k) / k for k in range(1, 30))
    expect_none("50 Hz buzz steps", buzz50 / np.abs(buzz50).max() * bursts(n, rng, -38, 14, every=2.0))
    # 4. a voice-like sound: harmonics on a wandering pitch
    f0 = 115 + 25 * np.sin(2 * np.pi * 0.7 * t) + 10 * np.sin(2 * np.pi * 2.3 * t)
    ph = 2 * np.pi * np.cumsum(f0) / FS
    voice = sum(np.sin(k * ph) / k for k in range(1, 12))
    expect_none("wandering voice", voice / np.abs(voice).max() * bursts(n, rng, -30, 10))
    # 5. someone just playing: fast random notes and chords. The riff never contains the
    #    target note itself (any octave) or the note a twelfth below it, so anything
    #    captured would be junk. (Those two cases are checked on their own in 7.)
    got = 0
    for label, hz in TARGETS.items():
        play = np.zeros(n)
        pos = int(0.2 * FS)
        pc = round(12 * np.log2(hz / 82.41)) % 12
        notes = [82.41 * 2 ** (k / 12) for k in range(0, 40) if k % 12 not in (pc, (pc - 7) % 12)]
        while pos < n - int(1.0 * FS):
            for f in rng.choice(notes, size=rng.integers(2, 4), replace=False):
                seg = synth.pluck(float(f) * 2 ** (rng.uniform(-10, 10) / 1200), 0.9, FS, rng=rng, noise_db=-120, hum_db=-120)
                play[pos:pos + len(seg)] += seg[: n - pos]
            pos += int(rng.uniform(0.25, 0.5) * FS)
        caps, _ = stream(play, hz)
        got += len(caps)
        assert not caps, f"riffs: captured junk for target {label}: {caps[0].freq:.2f} Hz"
    total["fast riffs and chords"] = got
    # 6. a steady test tone on the target, switched on and off (no fade, no overtones)
    for label, hz in list(TARGETS.items())[:4]:
        tone = np.sin(2 * np.pi * hz * t) * bursts(n, rng, -90, 60, every=2.5)
        caps, _ = stream(tone, hz)
        assert not caps, f"held test tone captured for {label}"
    total["held test tones"] = 0
    for name in total:
        print(f"  no captures: {name}")

    # 7. the wrong fret is named, not stored
    for off in (100, 200, -100, 300):
        sig = np.concatenate([np.zeros(int(0.5 * FS)), synth.pluck(110.0 * 2 ** (off / 1200), 1.9, FS, rng=rng), np.zeros(int(0.5 * FS))])
        caps, kinds = stream(sig, 110.0)
        assert not caps and "wrong" in kinds, (off, kinds)
    print("  wrong fret (1, 2, 3 frets off): named, not stored")
    # 7b. a lower note whose overtone lands on the target: the open string instead of its
    #     12th fret (an octave below), or the wrong string (a twelfth or two octaves below)
    for label, hz in (("E3", 164.81), ("B3", 246.94), ("E4", 329.63), ("A3", 220.0)):
        for div in (2, 3, 4):
            if hz / div < 60:
                continue
            for pick in (0.17, 0.5):            # plucked normally, and at mid-string (weak even overtones)
                sig = np.concatenate([np.zeros(int(0.5 * FS)), synth.pluck(hz / div, 1.9, FS, pick_pos=pick, rng=rng), np.zeros(int(0.5 * FS))])
                caps, kinds = stream(sig, hz)
                assert not caps, f"target {label}: a note {div}x lower (pick {pick}) was stored as {caps[0].freq:.2f} Hz"
    print("  lower note with an overtone on the target (octave, twelfth, two octaves below): not stored")

    # 8. imperfect but genuine notes are still captured, and accurately
    worst = 0.0
    count = 0
    for label, hz in TARGETS.items():
        for case in ("hum and hiss", "slow settle", "neighbours ringing", "quiet", "bright", "dark"):
            true = hz * 2 ** (rng.uniform(-25, 25) / 1200)
            kw = dict(rng=rng)
            if case == "slow settle":
                kw.update(glide_cents=9.0, glide_tau=0.45)
            if case == "bright":
                kw.update(pick_pos=0.07)
            if case == "dark":
                kw.update(pick_pos=0.5)
            note = synth.pluck(true, 1.9, FS, **kw)
            if case == "hum and hiss":
                tt = np.arange(len(note)) / FS
                note = note + db(-48) * np.sin(2 * np.pi * 60 * tt) + db(-52) * np.sin(2 * np.pi * 180 * tt) + db(-58) * rng.standard_normal(len(note))
            if case == "neighbours ringing":
                for other in (82.41, 110.0, 146.83):
                    if abs(dsp.cents(other, hz)) > 50:
                        note = note + 0.03 * synth.pluck(other * 1.002, 1.9, FS, rng=rng, noise_db=-120, hum_db=-120)
            if case == "quiet":
                note = note * db(-22)
            sig = np.concatenate([db(-80) * rng.standard_normal(int(0.6 * FS)), note, db(-80) * rng.standard_normal(int(0.6 * FS))])
            caps, kinds = stream(sig, hz)
            assert len(caps) == 1, f"{label} / {case}: expected 1 capture, got {len(caps)} ({kinds})"
            err = abs(dsp.cents(caps[0].freq, true))
            # a slow-settling pluck genuinely sits sharp during the window; allow for that case only
            limit = 3.5 if case == "slow settle" else 0.4
            assert err < limit, f"{label} / {case}: off by {err:.2f} cents"
            if case != "slow settle":
                worst = max(worst, err)
            count += 1
    print(f"  genuine imperfect notes: {count} of {count} captured, worst error {worst:.3f} cents (slow-settle case within 3.5)")

    # 8b. seen on the real guitar: high notes whose overtones are gone before the settle window
    #     opens (v0.2 refused two of these as "no clean overtones"), and a long-sustaining open
    #     string that fades by under 3 dB across the reading
    for hz in (657.4, 659.5, 880.0, 1103.97):
        sig = np.concatenate([db(-80) * rng.standard_normal(int(0.6 * FS)),
                              synth.pluck(hz, 1.9, FS, t60=1.6, overtone_t60=0.22, rng=rng),
                              db(-80) * rng.standard_normal(int(0.6 * FS))])
        caps, kinds = stream(sig, hz)
        assert len(caps) == 1 and abs(dsp.cents(caps[0].freq, hz)) < 0.4, (hz, len(caps), kinds)
        assert all(v is None for v in caps[0].partial_cents[1:]), "this case must really have no late overtones"
    slow = synth.pluck(146.7, 1.9, FS, t60=40.0, overtone_t60=30.0, rng=rng)
    caps, kinds = stream(np.concatenate([np.zeros(int(0.6 * FS)), slow, np.zeros(int(0.6 * FS))]), 146.83)
    assert len(caps) == 1 and 0.8 < caps[0].diag["decay_db"] < 3.0, (len(caps), kinds)
    print(f"  fast-dying overtones (4 high notes) and a {caps[0].diag['decay_db']} dB slow fade: captured")

    # 9. a LOUD neighbour a semitone away is refused with advice, never stored as a doubtful value
    note = synth.pluck(116.54, 1.9, FS, rng=rng) + 0.25 * synth.pluck(110.2, 1.9, FS, rng=rng, noise_db=-120, hum_db=-120)
    caps, kinds = stream(np.concatenate([np.zeros(int(0.6 * FS)), note, np.zeros(int(0.6 * FS))]), 116.54)
    assert not caps and "rejected" in kinds, (len(caps), kinds)
    print("  loud string ringing a semitone away: refused, with advice to mute")
    print("ROBUSTNESS TESTS PASSED")


if __name__ == "__main__":
    run()
