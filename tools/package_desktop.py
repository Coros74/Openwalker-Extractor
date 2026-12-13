"""Freeze the desktop entry point and gather applicable runtime notices."""
import ast
import importlib.metadata
import os
from pathlib import Path
import shutil
import subprocess
import sys
import sysconfig

ROOT = Path(__file__).resolve().parents[1]
NAME = "OpenWalker-Extractor"
DIST = ROOT / "dist"
BUNDLE = ROOT / "package"
NOTICES = BUNDLE / "third-party-notices"


def copy_notice(file, name=None):
    file = Path(file)
    if not file.is_file():
        return False
    target = NOTICES / (name or file.name)
    if not target.exists():
        shutil.copyfile(file, target)
    return True


def gather_notices():
    # CPython license includes numerous libraries bundled with its stdlib.
    base = Path(sys.base_prefix)
    python_paths = (base / "LICENSE.txt", base / "LICENSE", Path(sysconfig.get_path("stdlib")) / "LICENSE.txt")
    if not any(copy_notice(path, "Python-LICENSE.txt") for path in python_paths):
        raise RuntimeError("Cannot find the Python runtime license.")
    for package in ("pyinstaller", "pyinstaller-hooks-contrib"):
        dist = importlib.metadata.distribution(package)
        for path in dist.files or ():
            if path.name.lower().startswith(("license", "copying")):
                copy_notice(dist.locate_file(path), f"{package}-{path.name}")
    # Tcl/Tk distribution license files, including Windows CPython's copies.
    for directory in (base / "tcl", base / "lib", base / "share"):
        if directory.is_dir():
            for path in directory.glob("tcl*/license.terms"):
                copy_notice(path, "Tcl-license.terms")
            for path in directory.glob("tk*/license.terms"):
                copy_notice(path, "Tk-license.terms")
    if sys.platform.startswith("linux"):
        # PyInstaller records the files it collects. For bundled distro
        # libraries, preserve the package's copyright and license notices.
        analysis = ROOT / "build" / NAME / "Analysis-00.toc"
        toc = ast.literal_eval(analysis.read_text(encoding="utf-8"))
        candidates = set()
        def walk(value):
            if isinstance(value, (list, tuple)):
                if len(value) == 3 and value[-1] in ("BINARY", "EXTENSION") and isinstance(value[1], str):
                    candidates.add(value[1])
                for child in value:
                    walk(child)
        walk(toc)
        packages = {"libtcl8.6", "libtk8.6"}
        for src in candidates:
            for path in {src, os.path.realpath(src)}:
                result = subprocess.run(["dpkg-query", "-S", path], capture_output=True, text=True)
                for line in result.stdout.splitlines():
                    if ": " in line:
                        packages.add(line.split(": ", 1)[0].split(":", 1)[0])
        for pkg in sorted(packages):
            copy_notice(Path("/usr/share/doc") / pkg / "copyright", f"{pkg}-copyright.txt")
    # Windows Tcl/Tk license files can live under the Python tcl directory
    # (license.terms), or the root of each installation. CPython's runtime
    # license also carries applicable third-party distribution notices.


def main():
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
                    "--onefile", "--windowed", "--name", NAME, "desktop.py"],
                   cwd=ROOT, check=True)
    executable = DIST / (NAME + ".exe" if os.name == "nt" else NAME)
    BUNDLE.mkdir(exist_ok=True)
    NOTICES.mkdir(exist_ok=True)
    shutil.copy2(executable, BUNDLE / executable.name)
    shutil.copyfile(ROOT / "LICENSE", BUNDLE / "LICENSE")
    (BUNDLE / "README.txt").write_text(
        "OpenWalker Extractor\n\n"
        "Launch the executable, select your own HeartGold or SoulSilver .nds ROM, "
        "click Extract and choose a destination folder.\n"
        "A new OpenWalker-sprites folder contains the pack's manifest.json and artwork.\n"
        "No games or artwork are included. Runs offline; the ROM is never modified.\n"
        "On Linux, if needed: chmod +x OpenWalker-Extractor\n"
        "Source and details: https://github.com/Coros74/Openwalker-Extractor\n",
        encoding="utf-8")
    gather_notices()


if __name__ == "__main__":
    main()
