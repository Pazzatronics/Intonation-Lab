"""Runs every check. Exit code 0 means all passed."""
import os, pathlib, subprocess, sys

here = pathlib.Path(__file__).resolve().parent
env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
failed = []
for name in ("test_dsp.py", "test_pipeline.py", "test_robustness.py", "test_audio.py", "test_ui.py"):
    print(f"\n===== {name} =====", flush=True)
    if subprocess.run([sys.executable, str(here / name)], env=env).returncode != 0:
        failed.append(name)
print("\nALL TESTS PASSED" if not failed else f"\nFAILED: {', '.join(failed)}")
sys.exit(1 if failed else 0)
