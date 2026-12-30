"""Build the stand-alone Windows copy:   python tools/build_exe.py [--with-asio]

Makes  dist/Intonation Lab/                              the folder to run from
       dist/Intonation-Lab-<version>-windows-x64.zip     the same folder, zipped for a release

Python and every library are inside the folder, so the person using it installs nothing.

ASIO: the sounddevice package carries two PortAudio libraries, one built with Steinberg's ASIO SDK.
This script leaves the ASIO one OUT of the build and stops if any trace of it remains, so the zip
can be handed out without redistributing Steinberg's technology. People add it for their own use
with asio/Add ASIO.bat (see asio/README.txt).

--with-asio keeps the ASIO library inside. Use it only if you hold your own ASIO SDK license from
Steinberg and follow its terms: the result is then yours to answer for, not this project's.
"""
from __future__ import annotations

import importlib.metadata as md
import os
import pathlib
import platform
import shutil
import stat
import subprocess
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
APP = "Intonation Lab"
DIST = ROOT / "dist"
OUT = DIST / APP
# PyInstaller works in the system temp folder, not in the project folder: if the project sits in a
# synced folder (OneDrive, Dropbox), the sync program holds new files open and the build fails
# with "Access is denied". Only the finished result is copied into dist/.
WORK = pathlib.Path(tempfile.gettempdir()) / "intonation-lab-build"
STAGE = WORK / "dist" / APP
sys.path.insert(0, str(ROOT))


def remove_tree(path: pathlib.Path) -> None:
    """Delete a folder even when a sync or antivirus program has just had its files open.
    (In a OneDrive folder a plain delete fails with "Access is denied" for a few seconds.)"""
    def writable_then_retry(func, target, _exc):
        os.chmod(target, stat.S_IWRITE)
        func(target)
    handler = {"onexc": writable_then_retry} if sys.version_info >= (3, 12) else {"onerror": writable_then_retry}
    for attempt in range(20):
        if not path.exists():
            return
        try:
            shutil.rmtree(path, **handler)
            return
        except OSError as exc:
            if attempt == 19:
                raise
            print(f"  waiting for {path.name} to be released ({exc.__class__.__name__}), try {attempt + 1}")
            time.sleep(3)


def version_of(*names: str) -> str:
    for n in names:
        try:
            return md.version(n)
        except md.PackageNotFoundError:
            pass
    return "version not recorded"


def asio_files(folder: pathlib.Path) -> list[pathlib.Path]:
    """Any library file with ASIO in its name. The stand-alone copy must have none."""
    return sorted(f for f in folder.rglob("*") if f.is_file() and "asio" in f.name.lower()
                  and f.suffix.lower() in (".dll", ".pyd", ".lib", ".exe"))


def copy_package_licenses(dest: pathlib.Path) -> list[str]:
    """Each bundled package's own license files, as its makers shipped them."""
    done = []
    for name in ("numpy", "PySide6_Essentials", "shiboken6", "sounddevice", "cffi", "pycparser", "pyinstaller"):
        try:
            dist = md.distribution(name)
        except md.PackageNotFoundError:
            continue
        n = 0
        for f in dist.files or []:
            parts = [p.lower() for p in f.parts]
            base = parts[-1]
            if ".dist-info" in "/".join(parts) and ("licen" in "/".join(parts) or base.startswith(("copying", "notice"))):
                src = pathlib.Path(dist.locate_file(f))
                if src.is_file():
                    inside = f.parts[[i for i, q in enumerate(parts) if q.endswith(".dist-info")][0] + 1:]
                    target = dest / dist.metadata["Name"] / "_".join(inside)      # keeps same-named files apart
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(src, target)
                    n += 1
        done.append(f"{dist.metadata['Name']} {dist.version}: {n} license file(s)")
    py_license = pathlib.Path(sys.base_prefix) / "LICENSE.txt"
    if py_license.is_file():
        (dest / "Python").mkdir(parents=True, exist_ok=True)
        shutil.copyfile(py_license, dest / "Python" / "LICENSE.txt")
        done.append(f"Python {platform.python_version()}: 1 license file(s)")
    return done


def notices(app_version: str, with_asio: bool) -> str:
    pyside = version_of("PySide6_Essentials", "PySide6-Essentials", "PySide6")
    qt_series = ".".join(pyside.split(".")[:2])
    asio_line = ("    This copy was built WITH the ASIO library inside by whoever made it. ASIO is a trademark\n"
                 "    and software of Steinberg Media Technologies GmbH; its use is subject to Steinberg's terms."
                 if with_asio else
                 "    This is the build WITHOUT ASIO. No ASIO software is in this folder; asio\\README.txt\n"
                 "    explains how to add it for your own use.")
    return f"""Intonation Lab {app_version}: third-party software in this folder
==================================================================

Intonation Lab's own code is covered by the LICENSE file beside this one. This stand-alone copy
also contains the software below, each under its own license. The license texts are in the
licenses folder.

THIS PROGRAM USES Qt UNDER THE GNU LESSER GENERAL PUBLIC LICENSE, VERSION 3.

Qt 6 and Qt for Python (PySide6 {pyside}, Shiboken6 {version_of("shiboken6")})
    Copyright (C) The Qt Company Ltd and other contributors. https://www.qt.io
    License: GNU Lesser General Public License version 3. See licenses\\LGPL-3.0.txt and the
    GNU General Public License it builds on, licenses\\GPL-3.0.txt.
    Qt is not built into "Intonation Lab.exe". It sits in separate files under _internal\\PySide6
    and _internal\\shiboken6, and you may replace those files with your own builds of compatible
    versions. Nothing in Intonation Lab's license limits that, or limits studying the program
    to make such a change work.
    Source code for exactly these versions (PySide6 {pyside} is built on Qt {pyside}):
      Qt for Python  https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-{pyside}-src/
      Qt             https://download.qt.io/official_releases/qt/{qt_series}/{pyside}/
    Releases that have left those folders are kept under https://download.qt.io/archive/

Python {platform.python_version()}
    Copyright (c) Python Software Foundation. PSF License Agreement. https://www.python.org

NumPy {version_of("numpy")}
    Copyright (c) NumPy Developers. BSD 3-Clause License, with the licenses of the libraries
    it carries listed in its own license file. https://numpy.org

sounddevice {version_of("sounddevice")}
    Copyright (c) Matthias Geier. MIT License. https://github.com/spatialaudio/python-sounddevice

PortAudio (the libportaudio file under _internal\\_sounddevice_data\\portaudio-binaries)
    Copyright (c) Ross Bencina and Phil Burk. MIT-style license, licenses\\PortAudio.txt.
    http://www.portaudio.com   Built by https://github.com/spatialaudio/portaudio-binaries
{asio_line}

cffi {version_of("cffi")} and pycparser {version_of("pycparser")}
    MIT License and BSD 3-Clause License. https://cffi.readthedocs.io

PyInstaller {version_of("pyinstaller")} (the small start-up program inside "Intonation Lab.exe")
    GPL 2.0 or later, with an exception that lets programs built with it be distributed under
    any terms. https://pyinstaller.org
"""


def main() -> int:
    with_asio = "--with-asio" in sys.argv
    import intonation_lab
    app_version = intonation_lab.__version__
    remove_tree(WORK)
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--windowed",
                    "--name", APP, "--collect-all", "_sounddevice_data",
                    "--distpath", str(WORK / "dist"), "--workpath", str(WORK / "work"),
                    "--specpath", str(WORK / "work"),
                    str(ROOT / "IntonationLab.py")], check=True, cwd=ROOT)

    # 1. ASIO out, and proof that it is out
    removed = []
    if with_asio:
        print("\n--with-asio: the ASIO library stays inside. Distributing this build needs your own\n"
              "ASIO SDK license from Steinberg. Do not publish it as this project's release.\n")
    else:
        for f in asio_files(STAGE):
            f.unlink()
            removed.append(f.relative_to(STAGE).as_posix())
        left = asio_files(STAGE)
        if left:
            print("STOPPING: ASIO files are still in the build:", [str(f) for f in left])
            return 1
    for junk in list(STAGE.rglob("libportaudio.dylib")) + [d for d in STAGE.rglob(".github") if d.is_dir()]:
        shutil.rmtree(junk) if junk.is_dir() else junk.unlink()          # macOS library, upstream CI files
    plain = [f for f in STAGE.rglob("libportaudio*.dll") if "asio" not in f.name.lower()]
    if not plain:
        print("STOPPING: the plain PortAudio library is missing from the build.")
        return 1

    # 2. what travels with the exe
    for name in ("LICENSE", "NOTICE", "README.md"):
        shutil.copyfile(ROOT / name, STAGE / name)
    shutil.copytree(ROOT / "asio", STAGE / "asio", ignore=shutil.ignore_patterns("*.dll", "*.part"))
    shutil.copytree(ROOT / "licenses", STAGE / "licenses")
    license_report = copy_package_licenses(STAGE / "licenses")
    (STAGE / "THIRD-PARTY-NOTICES.txt").write_text(notices(app_version, with_asio), encoding="utf-8")
    if not with_asio and asio_files(STAGE):
        print("STOPPING: an ASIO file was copied into the build:", asio_files(STAGE))
        return 1

    # 3. the zip, then the finished result into dist/
    tag = "-with-asio-NOT-FOR-RELEASE" if with_asio else ""
    zip_name = f"Intonation-Lab-{app_version}-windows-x64{tag}"
    shutil.make_archive(str(WORK / "dist" / zip_name), "zip", root_dir=WORK / "dist", base_dir=APP)
    remove_tree(DIST)
    shutil.copytree(WORK / "dist", DIST)
    archive = DIST / f"{zip_name}.zip"
    if not with_asio and asio_files(OUT):
        print("STOPPING: an ASIO file is in dist:", asio_files(OUT))
        return 1
    size = sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file())
    print(f"\nBuilt {OUT}")
    print(f"  version {app_version}, {size / 1e6:.0f} MB unpacked, zip {archive.stat().st_size / 1e6:.0f} MB")
    print(f"  ASIO libraries removed: {removed or 'none found'}" if not with_asio else "  ASIO library kept inside")
    print(f"  audio library inside: {[f.name for f in plain]}")
    for line in license_report:
        print("  licenses copied for", line)
    print(f"  zip: {archive}")
    try:
        remove_tree(WORK)
    except OSError:
        pass                                   # a leftover temp folder is harmless
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
