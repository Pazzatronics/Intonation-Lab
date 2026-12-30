"""Check the built stand-alone copy on Windows:   python tools/smoke_exe.py

Run after tools/build_exe.py. It checks, on the real exe:
  1. no ASIO library is anywhere in the folder or the zip
  2. the self-test passes, the plain audio library loads, the window opens
  3. on a COPY of the folder: asio/Add ASIO.bat fetches the right file, and the exe then loads it

There is no audio hardware on a build server, so this proves the program starts and loads its
libraries. It does not prove a note is measured through a real interface.
"""
from __future__ import annotations

import hashlib
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
APP = "Intonation Lab"
OUT = ROOT / "dist" / APP
ASIO_FILE = "libportaudio64bit-asio.dll"
ASIO_SHA256 = "e38618a0cb83a0287bee3b8bd68a710ae0d34178217ef4fa21ed56f765111943"   # same value as in Add ASIO.bat


def run_exe(folder: pathlib.Path, *args: str, env: dict | None = None) -> tuple[int, str]:
    out = pathlib.Path(tempfile.mkdtemp()) / "out.txt"
    p = subprocess.run([str(folder / f"{APP}.exe"), *args, "--out", str(out)], timeout=600,
                       env={**os.environ, **(env or {})}, cwd=folder)
    text = out.read_text(encoding="utf-8") if out.exists() else "(the exe wrote no output file)"
    print(f"--- {APP}.exe {' '.join(args)}  ->  exit {p.returncode}\n{text.rstrip()}\n")
    return p.returncode, text


def asio_libs(folder: pathlib.Path) -> list[str]:
    return sorted(str(f.relative_to(folder)) for f in folder.rglob("*")
                  if f.is_file() and "asio" in f.name.lower() and f.suffix.lower() in (".dll", ".pyd", ".lib", ".exe"))


def main() -> int:
    assert (OUT / f"{APP}.exe").is_file(), "run tools/build_exe.py first"
    for name in ("LICENSE", "NOTICE", "README.md", "THIRD-PARTY-NOTICES.txt", "asio/README.txt", "asio/Add ASIO.bat",
                 "licenses/LGPL-3.0.txt", "licenses/GPL-3.0.txt", "licenses/PortAudio.txt"):
        assert (OUT / name).is_file(), f"missing from the build: {name}"

    # 1. no ASIO library in the folder or in the zip
    assert asio_libs(OUT) == [], f"ASIO library found in the build: {asio_libs(OUT)}"
    zips = sorted((ROOT / "dist").glob("*.zip"))
    assert len(zips) == 1, zips
    names = zipfile.ZipFile(zips[0]).namelist()
    in_zip = [n for n in names if "asio" in n.lower() and n.lower().endswith((".dll", ".pyd", ".lib", ".exe"))]
    assert in_zip == [], f"ASIO library found in the zip: {in_zip}"
    assert f"{APP}/{APP}.exe" in names and f"{APP}/asio/Add ASIO.bat" in names
    print(f"no ASIO library in the folder or in {zips[0].name} ({len(names)} files, "
          f"{zips[0].stat().st_size / 1e6:.0f} MB)\n")

    # 2. the exe as shipped
    code, text = run_exe(OUT, "--selftest")
    assert code == 0 and "Self-test passed." in text, "self-test failed in the built exe"
    assert "libportaudio64bit.dll, ASIO off" in text, "the plain audio library should be the one loaded"
    code, text = run_exe(OUT, "--list-devices")
    assert code == 0, "the device list failed in the built exe"
    types = next(line for line in text.splitlines() if line.startswith("Driver types in this library:"))
    assert "ASIO" not in types and "WASAPI" in types, types
    code, text = run_exe(OUT, "--smoke", env={"QT_QPA_PLATFORM": "offscreen"})
    assert code == 0 and "Window opened" in text, "the window did not open in the built exe"

    # 3. adding ASIO, on a copy so the release folder is never touched
    copy = pathlib.Path(tempfile.mkdtemp()) / APP
    shutil.copytree(OUT, copy)
    p = subprocess.run(["cmd", "/c", "Add ASIO.bat", "/y"], cwd=copy / "asio", timeout=300,
                       capture_output=True, text=True)
    print(f"--- asio\\Add ASIO.bat /y  ->  exit {p.returncode}\n{p.stdout.rstrip()}\n{p.stderr.rstrip()}\n")
    got = copy / "asio" / ASIO_FILE
    assert p.returncode == 0 and got.is_file(), "Add ASIO.bat did not fetch the file"
    assert hashlib.sha256(got.read_bytes()).hexdigest() == ASIO_SHA256, "Add ASIO.bat fetched a different file"
    assert not list((copy / "asio").glob("*.part")), "a half-downloaded file was left behind"
    code, text = run_exe(copy, "--list-devices")
    assert code == 0 and "ASIO on (from the asio folder)" in text, "the exe did not load the added ASIO library"
    types = next(line for line in text.splitlines() if line.startswith("Driver types in this library:"))
    assert "ASIO" in types, f"ASIO is not among the driver types after adding it: {types}"
    code, text = run_exe(copy, "--selftest")
    assert code == 0 and "Self-test passed." in text
    # a damaged file must not stop the app from starting
    got.write_bytes(b"not a library")
    code, text = run_exe(copy, "--list-devices")
    assert code == 0 and "ASIO off" in text and "could not be loaded" in text, "a damaged ASIO file broke start-up"
    shutil.rmtree(copy.parent, ignore_errors=True)

    assert asio_libs(OUT) == [], "the release folder changed during the checks"
    print("BUILT COPY CHECKS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
