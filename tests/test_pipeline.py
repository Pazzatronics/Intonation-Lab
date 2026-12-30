"""End to end without the screen: simulated guitar -> capture engine -> session ->
intonation maths, compared with the faults that were built into the guitar."""
import sys, pathlib, tempfile, os, math
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import numpy as np
from intonation_lab import audio, capture, session as sess, theory, dsp


def measure_guitar(plan="Every fret", seed=7, tuning=None):
    s = sess.Session()
    if tuning:
        s.tuning_name, s.tuning = tuning, list(theory.TUNINGS[tuning])
    s.plan = plan
    demo = audio.DemoSource([s.target_hz(i, 0) for i in range(s.n_strings)], seed)
    eng = capture.CaptureEngine(demo.fs)
    target = (0, 0)
    eng.set_target(s.target_hz(*target))
    clock, rejected, wrong, steps = 0.0, 0, 0, 0
    while target is not None and steps < 400000:
        steps += 1
        eng.feed(demo.pump(0.03, target, eng.state == eng.ARMED))
        clock += 0.03
        for ev in eng.tick():
            if ev[0] == "captured":
                r = ev[1]
                s.add(sess.Measurement(target[0], target[1], clock, r.freq, r.freq_blend, r.spread_cents,
                                       r.attack_cents, r.peak_db, r.settled_seconds, r.partial_cents,
                                       r.partial_db, r.inharmonicity, r.contour_t, r.contour_cents))
                target = s.next_target(*target)
                eng.set_target(s.target_hz(*target) if target else None)
            elif ev[0] == "rejected":
                rejected += 1
            elif ev[0] == "wrong":
                wrong += 1
    return s, demo.guitar, clock, rejected, wrong


def run():
    s, gtr, clock, rejected, wrong = measure_guitar()
    done, total = s.progress()
    print(f"captured {done}/{total} notes in {clock/60:.1f} simulated minutes; rejected {rejected}, wrong-note {wrong}")
    assert done == total and rejected == 0 and wrong == 0
    assert all(len(v) == 2 for v in s.opens.values()), "each open string is read at the start and end of its pass"

    rel_err, open_err = [], []
    for st in range(6):
        open_err.append(s.open_error(st) - gtr.tuning_error[st])
        for fret in range(1, s.n_frets + 1):
            rel_err.append(s.rel_error(st, fret) - gtr.true_relative_error(st, fret))
    print(f"relative intonation vs truth: worst {max(map(abs, rel_err)):.3f} c, rms {np.sqrt(np.mean(np.square(rel_err))):.3f} c")
    print(f"open-string tuning vs truth:  worst {max(map(abs, open_err)):.3f} c")
    assert max(map(abs, rel_err)) < 0.25 and max(map(abs, open_err)) < 0.2

    m = s.model()
    print("string  saddle term (fit / true)   nut term (fit / true)   saddle move")
    for st in range(6):
        f = m.fits[st]
        print(f"  {s.string_label(st):3s}   {f.saddle_c12:+6.2f} / {gtr.saddle_term[st]:+6.2f} c"
              f"        {f.nut_c:+5.2f} / {gtr.nut_term[st]:+5.2f} c      "
              f"{'back' if f.saddle_mm > 0 else 'forward'} {theory.fmt_len(f.saddle_mm)}"
              f"   nut excess {f.nut_excess:+.2f}")
        assert abs(f.saddle_c12 - gtr.saddle_term[st]) < 0.8
        assert abs(f.nut_c - gtr.nut_term[st]) < 0.8

    # relative intonation must not care how the open strings are tuned
    s2, gtr2, *_ = measure_guitar(plan="Key frets", seed=7)
    d = [s2.rel_error(st, f) - gtr2.true_relative_error(st, f) for st in range(6) for f in s2.plan_frets()[1:]]
    print(f"key-frets pass: {len(d)} notes, worst {max(map(abs, d)):.3f} c")
    assert max(map(abs, d)) < 0.25

    # sweetening
    straight = m.offsets("straight")
    bal = m.offsets("balanced", (0, 5))
    print("balanced offsets:", [round(v, 1) for v in bal])
    print(f"map RMS vs ET: as tuned {m.map_rms(m.offsets('off')):.2f} c, straight {m.map_rms(straight):.2f} c, "
          f"balanced(whole neck) {m.map_rms(m.offsets('balanced', (0, 99))):.2f} c, "
          f"straight + saddle fix {m.map_rms(straight, True):.2f} c")
    assert m.map_rms(m.offsets("balanced", (0, 99))) < m.map_rms(straight)
    assert m.map_rms(straight, True) < m.map_rms(straight)

    opens = m.chord_sets["All open chords"]
    ch = m.offsets("chords", chords=opens, strength=1.0)
    print("chord-tuned offsets (open chords, full strength):", [round(v, 1) for v in ch])
    for c in opens:
        print(f"  {c.name:4s} perfect-ET guitar {m.chord_impurity(c, None):4.1f} c | straight {m.chord_impurity(c, straight):4.1f}"
              f" | balanced {m.chord_impurity(c, bal):4.1f} | chord-tuned {m.chord_impurity(c, ch):4.1f}"
              f" | Taylor {m.chord_impurity(c, m.offsets('taylor')):4.1f}")
    mean = lambda off: float(np.mean([m.chord_impurity(c, off) for c in opens]))
    assert mean(ch) < mean(straight)
    key_g = m.chord_sets['Key of G (I, IV, V, vi)']
    kg = m.offsets('chords', chords=key_g, strength=1.0)
    mg = lambda off: float(np.mean([m.chord_impurity(c, off) for c in key_g]))
    print(f'key of G set: straight {mg(straight):.2f} c -> chord-tuned {mg(kg):.2f} c, offsets', [round(v, 1) for v in kg])
    assert mg(kg) < mg(straight) - 1.0

    # perfect guitar sanity: ET major triad impurity and just-intonation reference
    perfect = theory.IntonationModel(s.tuning, 22, s.scale_mm, {}, {})
    e_chord = perfect.chords[0]
    print(f"E major on a perfect equal-tempered guitar: {perfect.chord_impurity(e_chord, None):.2f} c from pure")
    assert abs(theory.JI_OFFSETS[4] + 13.686) < 0.01 and abs(theory.JI_OFFSETS[7] - 1.955) < 0.01
    assert abs(theory.JI_OFFSETS[3] - 15.641) < 0.01 and abs(theory.JI_OFFSETS[5] + 1.955) < 0.01

    # saddle formula: 1 mm back on a 25.5 in scale lowers fret 12 by 1200/ln2 * 1/647.7 = 2.673 c
    fit = theory.fit_string({12: 2.673}, 647.7)
    assert abs(fit.saddle_mm - 1.0) < 0.002, fit.saddle_mm
    # exact geometry check of that formula
    L, dmm, n = 647.7, 1.0, 12
    exact = 1200 * math.log2(((L + dmm) / (L / 2 ** (n / 12) + dmm)) / 2 ** (n / 12))
    print(f"1 mm of saddle setback at fret 12: formula -2.673 c, exact geometry {exact:.3f} c")
    assert abs(exact + 2.673) < 0.01

    # units
    assert abs(theory.convert(2.673, "mm", 164.81, 647.7, 12) - 0.4997) < 0.01
    assert abs(theory.convert(10, "percent", 100, 647.7, 0) - 0.5793) < 0.001
    assert abs(theory.convert(10, "hz", 440, 647.7, 0) - 2.549) < 0.01

    # save / load / export round trip
    tmp = tempfile.mkdtemp()
    p = os.path.join(tmp, "s.json")
    s.save(p)
    s3 = sess.Session.load(p)
    assert abs(s3.rel_error(2, 12) - s.rel_error(2, 12)) < 1e-9 and s3.progress() == s.progress()
    s.export_csv(os.path.join(tmp, "s.csv"))
    rows = open(os.path.join(tmp, "s.csv")).read().splitlines()
    print("csv rows:", len(rows), "|", rows[0][:80], "...")
    print(rows[14])
    assert len(rows) == 1 + 6 * 23

    # other tunings and pitch basis
    s4, gtr4, *_ = measure_guitar(plan="Key frets", tuning="Drop C")
    d = [s4.rel_error(st, f) - gtr4.true_relative_error(st, f) for st in range(6) for f in s4.plan_frets()[1:]]
    print(f"Drop C (low C2 = {s4.target_hz(0,0):.2f} Hz): worst {max(map(abs, d)):.3f} c")
    assert max(map(abs, d)) < 0.3
    s.basis = "blend"
    shift = [s.rel_error(st, 12) for st in range(6)]
    s.basis = "fundamental"
    base = [s.rel_error(st, 12) for st in range(6)]
    print("12th fret, overtone-blend reading minus fundamental reading:", [round(a - b, 2) for a, b in zip(shift, base)])
    assert all(a > b for a, b in zip(shift, base)), "stiffer fretted string => blend reads sharper"
    print("PIPELINE TESTS PASSED")


if __name__ == "__main__":
    run()
