"""Pitch engine accuracy against synthesized strings of known pitch."""
import sys, pathlib, time
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import numpy as np
from intonation_lab import dsp, synth


def run():
    rng = np.random.default_rng(1)
    worst = 0.0
    worst_b = 0.0
    rows = []
    for fs in (44100, 48000, 96000, 192000):
        for f in (61.74, 82.41, 110.0, 146.83, 196.0, 246.94, 329.63, 440.0, 659.26, 987.77, 1318.5):
            for B in (2e-5, 2e-4, 8e-4):
                err_in = float(rng.uniform(-30, 30))
                f_true = f * 2 ** (err_in / 1200)
                x = np.concatenate([np.zeros(int(0.1 * fs)),
                                    synth.pluck(f_true, 1.7, fs, B=B, glide_cents=6, rng=rng)])
                t0 = time.perf_counter()
                r = dsp.analyze_note(x, fs, f)
                dt = time.perf_counter() - t0
                assert r.ok, (fs, f, B, r.reason)
                e = dsp.cents(r.freq, f_true)
                worst = max(worst, abs(e))
                if r.inharmonicity is not None and f < 700:
                    worst_b = max(worst_b, abs(r.inharmonicity - B) / B)
                rows.append((fs, f, B, e, r.attack_cents, r.spread_cents, dt))
    print(f"notes analysed: {len(rows)}")
    print(f"worst fundamental error: {worst:.4f} cents")
    print(f"mean |error|: {np.mean([abs(r[3]) for r in rows]):.4f} cents")
    print(f"worst inharmonicity estimate error: {100*worst_b:.1f} %")
    print(f"attack overshoot read (true 6 c at t=0, tau 0.10 s): mean {np.mean([r[4] for r in rows]):.2f} c")
    print(f"mean analysis time: {1000*np.mean([r[6] for r in rows]):.1f} ms, max {1000*max(r[6] for r in rows):.1f} ms")
    # the worst case is always the 61.7 Hz low B: the simulated 60 Hz mains hum sits 1.7 Hz from it
    assert worst < 0.15

    # overtone readout matches stiff-string theory
    fs, f, B = 48000, 196.0, 4e-4
    r = dsp.analyze_note(np.concatenate([np.zeros(4800), synth.pluck(f, 1.7, fs, B=B, rng=rng)]), fs, f)
    theory = [1200 * np.log2(np.sqrt((1 + B * k * k) / (1 + B))) for k in range(1, 6)]
    print("overtone stretch measured:", r.partial_cents)
    print("overtone stretch theory:  ", [round(v, 3) for v in theory])
    for m, t in zip(r.partial_cents, theory):
        assert abs(m - t) < 0.15

    # live reading + wrong-note handling
    x = synth.pluck(110.0 * 2 ** (4 / 1200), 0.6, 48000, rng=rng)[9600:9600 + 12000]
    got = dsp.live_pitch(x, 48000, 110.0)
    print("live reading error:", round(dsp.cents(got[0], 110.0) - 4.0 - 6*np.exp(-0.3/0.1)*0, 3), "c (includes residual glide), clarity", round(got[1], 3))
    free = dsp.detect_pitch(synth.pluck(82.41, 0.5, 48000, rng=rng)[4800:4800 + 8192], 48000)
    print("free detection of E2:", round(free[0], 2), "Hz")
    assert abs(dsp.cents(free[0], 82.41)) < 15

    # failures are reported, not guessed
    assert not dsp.analyze_note(np.zeros(48000), 48000, 110.0).ok
    short = np.concatenate([np.zeros(4800), synth.pluck(110.0, 0.3, 48000, rng=rng), np.zeros(48000)])
    r = dsp.analyze_note(short, 48000, 110.0)
    print("short note ->", r.ok, r.reason)
    assert not r.ok
    print("DSP TESTS PASSED")


if __name__ == "__main__":
    run()
