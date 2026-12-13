#!/usr/bin/env bash
# Run in a standard, disposable Arch Linux x86_64 build environment.
# The app is installed to /usr, then bundled by the pinned AnyLinux tools.
set -euo pipefail
cd "$(dirname "$0")/.."
test "$(uname -m)" = x86_64
SHARUN_COMMIT=caaa7f9fea6d79c07812c6a9ff0155ce1120a848
SHARUN_SHA256=df955ea266e8a040d59683b3d0fe5efccb25065281e2deb45743b9ddcdfe3a06
curl -fL --retry 3 \
    "https://raw.githubusercontent.com/pkgforge-dev/Anylinux-AppImages/$SHARUN_COMMIT/useful-tools/quick-sharun.sh" \
    -o quick-sharun
echo "$SHARUN_SHA256  quick-sharun" | sha256sum -c -
chmod +x quick-sharun

# Only the extractor source, never tests, generated sprite packs, or user ROMs.
install -Dm644 desktop.py /usr/share/openwalker-extractor/desktop.py
for f in openwalker_extractor/*.py; do install -Dm644 "$f" "/usr/share/openwalker-extractor/$f"; done
install -Dm644 LICENSE /usr/share/openwalker-extractor/LICENSE
install -Dm644 README.md /usr/share/openwalker-extractor/README.md
install -Dm644 packaging/linux/openwalker-extractor.desktop /usr/share/applications/openwalker-extractor.desktop
install -Dm644 packaging/linux/openwalker-extractor.svg /usr/share/icons/openwalker-extractor.svg

# Find the actual Tcl/Tk data locations and the extension loaded by tkinter.
# Explicitly deploy the extension; quick-sharun's system Python deployment
# deliberately skips _tkinter unless the caller requests it.
mapfile -t tk_paths < <(xvfb-run -a /usr/bin/python3 - <<'PY'
import tkinter as tk
import _tkinter
r = tk.Tk()
print(r.tk.eval("info library"))
print(r.tk.eval("set tk_library"))
print(_tkinter.__file__)
r.destroy()
PY
)
test "${#tk_paths[@]}" = 3
tcl_dir=${tk_paths[0]}
tk_dir=${tk_paths[1]}
tk_module=${tk_paths[2]}
test -f "$tcl_dir/init.tcl"
test -f "$tk_dir/tk.tcl"
test -f "$tk_module"
case "$tcl_dir:$tk_dir" in /usr/*:/usr/*) ;; *) echo "Unexpected Tcl/Tk data paths" >&2; exit 1;; esac
# The native installation is traceable as well; in the bundle, use only our
# own Python installation, source modules, and Tcl/Tk data.
cat > /usr/bin/openwalker-extractor <<EOF2
#!/bin/sh
if [ -n "\${APPDIR:-}" ] && [ -x "\$APPDIR/bin/python3" ]; then
    export OPENWALKER_APPIMAGE=1
    export PYTHONHOME="\$APPDIR"
    export PYTHONPATH="\$APPDIR/share/openwalker-extractor"
    export PYTHONNOUSERSITE=1
    export PYTHONDONTWRITEBYTECODE=1
    export TCL_LIBRARY="\$APPDIR/${tcl_dir#/usr/}"
    export TK_LIBRARY="\$APPDIR/${tk_dir#/usr/}"
    exec "\$APPDIR/bin/python3" -s -B "\$APPDIR/share/openwalker-extractor/desktop.py" "\$@"
fi
exec /usr/bin/python3 -s -B /usr/share/openwalker-extractor/desktop.py "\$@"
EOF2
chmod 755 /usr/bin/openwalker-extractor

# Retain the bundled runtime license notices and exact build package inventory.
mkdir -p /usr/share/openwalker-extractor/build-notices
pacman -Q > /usr/share/openwalker-extractor/build-notices/arch-packages.txt
printf '%s\n' "Arch Linux package and source links: https://archlinux.org/packages/" \
  "AnyLinux tool sources: https://github.com/pkgforge-dev/Anylinux-AppImages" \
  "Pinned quick-sharun: $SHARUN_COMMIT" > /usr/share/openwalker-extractor/build-notices/runtime-sources.txt

export APPDIR="$PWD/AppDir"
export ICON=/usr/share/icons/openwalker-extractor.svg
export DESKTOP=/usr/share/applications/openwalker-extractor.desktop
export OUTPATH="$PWD/dist-appimage"
export OUTNAME=OpenWalker-Extractor-x86_64.AppImage
export MAIN_BIN=openwalker-extractor
export DEPLOY_PYTHON=1
# Tk uses X11/Xft, not OpenGL/Vulkan. Trace a real native GUI window to capture
# dynamically loaded Tk dependencies, plus the explicit extension above.
export STRACE_BINARY=python3
export STRACE_FLAGS=/usr/share/openwalker-extractor/desktop.py
export STRACE_TIME=5
./quick-sharun /usr/bin/openwalker-extractor /usr/bin/python3 "$tk_module" \
    "$tcl_dir" "$tk_dir" /usr/share/openwalker-extractor /usr/share/licenses

test -x "$APPDIR/bin/openwalker-extractor"
test -x "$APPDIR/bin/python3"
test -f "$APPDIR/${tcl_dir#/usr/}/init.tcl"
test -f "$APPDIR/${tk_dir#/usr/}/tk.tcl"
test -f "$APPDIR/share/openwalker-extractor/openwalker_extractor/gui.py"
# Test the staged runtime and then the final compressed AppImage, using the
# same full synthetic-ROM GUI path as the standalone desktop builds.
xvfb-run -a python3 tools/smoke_desktop.py "$APPDIR/AppRun"
mkdir -p "$OUTPATH"
./quick-sharun --make-appimage
test -s "$OUTPATH/$OUTNAME"
chmod +x "$OUTPATH/$OUTNAME"
APPIMAGE_EXTRACT_AND_RUN=1 xvfb-run -a python3 tools/smoke_desktop.py "$OUTPATH/$OUTNAME"
(cd "$OUTPATH"; sha256sum "$OUTNAME" > SHA256SUMS)
