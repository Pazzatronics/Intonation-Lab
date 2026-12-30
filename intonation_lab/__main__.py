"""Start the app:  python -m intonation_lab
    --demo           start on the simulated guitar (nothing plugged in)
    --no-asio        load the audio library without ASIO (WASAPI, DirectSound, MME still work)
    --list-devices   print what each driver type exposes, then exit
    --selftest       run a simulated guitar through the measuring engine and report accuracy
    --smoke          open the window on the simulated guitar for a few seconds, then exit (build check)
    --out FILE       write what --list-devices, --selftest or --smoke print to FILE as well
                     (the stand-alone exe has no console window to print to)
"""
import contextlib
import io
import os
import sys


def main() -> int:
    out = None
    if "--out" in sys.argv:
        i = sys.argv.index("--out")
        out = sys.argv[i + 1] if i + 1 < len(sys.argv) else None
        del sys.argv[i:i + 2]
    if out is None and sys.stdout is not None:
        return _main()
    buf = io.StringIO()                              # windowed exe: stdout is None, so collect and save
    code = 1
    try:
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            try:
                code = _main()
            except SystemExit as exc:
                code = int(exc.code or 0) if not isinstance(exc.code, str) else 1
            except Exception:
                import traceback
                traceback.print_exc()
    finally:
        text = buf.getvalue()
        if out:
            with open(out, "w", encoding="utf-8") as f:
                f.write(text + f"exit code {code}\n")
        if sys.__stdout__ is not None:
            sys.__stdout__.write(text)
    return code


def _main() -> int:
    if "--no-asio" in sys.argv:                      # must be decided before the audio library loads
        os.environ["INTONATION_NO_ASIO"] = "1"
        sys.argv.remove("--no-asio")
    if "--list-devices" in sys.argv:
        from . import audio
        print("Audio library:", audio.library_summary())
        if audio.sd is None:
            print("Audio support is not available:", audio.SD_ERROR)
            return 1
        print("Driver types in this library:", ", ".join(audio.driver_types()) or "none")
        devs = audio.list_inputs()
        for api in audio.api_names(devs):
            print(audio.api_label(api))
            for d in devs:
                if d.api == api:
                    print(f"    {d.name}   ({d.channels} in, {d.samplerate / 1000:g} kHz)")
        return 0
    if "--selftest" in sys.argv:
        return selftest()
    from .ui.app import run
    return run(sys.argv)


def selftest() -> int:
    """No screen, no interface: proves the install measures correctly on this machine."""
    from . import audio, capture
    from .session import Measurement, Session
    ses = Session()
    demo = audio.DemoSource([ses.target_hz(i, 0) for i in range(ses.n_strings)])
    eng = capture.CaptureEngine(demo.fs)
    target, clock = (0, 0), 0.0
    eng.set_target(ses.target_hz(*target))
    while target is not None and clock < 1200:
        eng.feed(demo.pump(0.03, target, eng.state == eng.ARMED))
        clock += 0.03
        for ev in eng.tick():
            if ev[0] == "captured":
                r = ev[1]
                ses.add(Measurement(target[0], target[1], clock, r.freq, r.freq_blend))
                target = ses.next_target(*target)
                eng.set_target(ses.target_hz(*target) if target else None)
    done, total = ses.progress()
    errs = [abs(ses.rel_error(s, f) - demo.guitar.true_relative_error(s, f))
            for s in range(ses.n_strings) for f in ses.plan_frets()[1:] if ses.has(s, f)]
    worst = max(errs) if errs else 99.0
    print(f"Captured {done} of {total} simulated notes.")
    print(f"Largest difference from the simulated guitar's true intonation: {worst:.3f} cents.")
    ok = done == total and worst < 0.3
    print("Self-test passed." if ok else "Self-test FAILED.")
    print("Audio library:", audio.library_summary())
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
