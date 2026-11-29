#!/usr/bin/env bash
# Build Granum as a single self-contained AppImage: Python, every dependency, the dashboard
# and the Electron desktop inside one executable file.
#
#   packaging/linux/build-appimage.sh            -> dist/Granum-<version>-x86_64.AppImage
#
# Needs: curl, tar, Node.js 20+ (to build the dashboard). Build on the oldest Linux you want
# to support, then qualify the final artifact in a fresh desktop session.
set -euo pipefail
export PYTHONNOUSERSITE=1
unset PYTHONPATH

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PBS_TAG="${PBS_TAG:-20260901}"
PY_FULL="${PY_FULL:-3.12.14}"
BUILD="$REPO/build/appimage"
CACHE="$REPO/build/cache"
APPDIR="$BUILD/Granum.AppDir"
VERSION="$(sed -n 's/^version = "\(.*\)"/\1/p' "$REPO/pyproject.toml" | head -1)"
OUT="$REPO/dist/Granum-$VERSION-x86_64.AppImage"

say() { printf '\033[1;36mbuild\033[0m %s\n' "$*"; }
fetch() { [ -s "$2" ] || { say "downloading $(basename "$2")"; curl -fsSL --retry 6 --retry-all-errors --retry-delay 5 -o "$2.partial" "$1" && mv "$2.partial" "$2"; }; }

mkdir -p "$CACHE" "$REPO/dist"
rm -rf "$APPDIR"
mkdir -p "$APPDIR/usr/lib"

# 1. A relocatable CPython.
PBS="cpython-$PY_FULL+$PBS_TAG-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz"
fetch "https://github.com/astral-sh/python-build-standalone/releases/download/$PBS_TAG/${PBS/+/%2B}" "$CACHE/$PBS"
tar -xzf "$CACHE/$PBS" -C "$APPDIR/usr"
PY="$APPDIR/usr/python/bin/python3"

# 2. The dashboard and the Granum wheel.
say "building the dashboard"
(cd "$REPO/web" && npm ci --no-audit --no-fund >/dev/null && npm run build >/dev/null)
rm -rf "$BUILD/wheel"
say "building the granum wheel"
"$PY" -m pip install --quiet --disable-pip-version-check build
"$PY" -m build --wheel --outdir "$BUILD/wheel" "$REPO" >/dev/null
WHEEL="$(ls "$BUILD"/wheel/granum-*.whl)"
"$PY" -I "$REPO/tools/release_manifest.py" --wheel "$WHEEL" --version "$VERSION" >/dev/null

# 3. Everything Granum needs, into the bundled Python.
say "installing granum and its dependencies"
"$PY" -m pip install --quiet --disable-pip-version-check --no-warn-script-location \
  "$WHEEL[service,images,pandas]"
"$PY" -m pip uninstall --quiet -y build pyproject_hooks >/dev/null 2>&1 || true

# 4. Trim what an app never uses.
say "trimming"
PYLIB="$APPDIR/usr/python/lib/python${PY_FULL%.*}"
rm -rf "$PYLIB"/{test,idlelib,tkinter,turtledemo,lib2to3,ensurepip/_bundled} "$APPDIR/usr/python/include" \
       "$APPDIR/usr/python/share" "$APPDIR"/usr/python/lib/{libtcl*,libtk*,tcl*,tk*,itcl*,thread*} 2>/dev/null || true
find "$APPDIR/usr/python" -type d \( -name __pycache__ -o -name tests -o -name testing \) -prune -exec rm -rf {} + 2>/dev/null || true

# Fail the build, not the user's first launch, if trimming broke anything.
say "checking the bundle imports"
PYTHONNOUSERSITE=1 "$PY" -c "import granum.service.app, granum.cli.desktop, pandas, pyarrow, PIL, fastapi, uvicorn; print('bundle imports ok')"
"$PY" -I "$REPO/tools/smoke_package.py"

# 5. Stage the pinned Electron desktop and place Python inside its resources.
"$PY" "$REPO/tools/desktop_runtime.py" --output "$APPDIR/usr/desktop" --platform linux --cache "$CACHE"
mv "$APPDIR/usr/python" "$APPDIR/usr/desktop/resources/python"
PY="$APPDIR/usr/desktop/resources/python/bin/python3"

# 6. Precompile, since the AppImage is read-only at run time.
"$PY" -m compileall -q -j 0 --invalidation-mode unchecked-hash "$APPDIR/usr/desktop/resources/python/lib" >/dev/null || true

# 7. AppDir metadata and the image.
install -m 755 "$REPO/packaging/linux/AppRun" "$APPDIR/AppRun"
sed "s/@VERSION@/$VERSION/" "$REPO/packaging/linux/granum.desktop" > "$APPDIR/granum.desktop"
cp "$REPO/src/granum/assets/granum-256.png" "$APPDIR/granum.png"
cp "$REPO/src/granum/assets/granum-256.png" "$APPDIR/.DirIcon"

fetch "https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage" "$CACHE/appimagetool"
chmod +x "$CACHE/appimagetool"
fetch "https://github.com/AppImage/type2-runtime/releases/download/continuous/runtime-x86_64" "$CACHE/runtime-x86_64"
say "packing $(du -sh "$APPDIR" | cut -f1) into one file"
ARCH=x86_64 "$CACHE/appimagetool" --appimage-extract-and-run --no-appstream --comp zstd \
  --runtime-file "$CACHE/runtime-x86_64" "$APPDIR" "$OUT" >/dev/null
"$PY" -I "$REPO/tools/release_manifest.py" --wheel "$WHEEL" --version "$VERSION" --artifact "$OUT" --desktop-runtime "$APPDIR/usr/desktop/resources/desktop-runtime.json" >/dev/null
say "done: $OUT ($(du -h "$OUT" | cut -f1))"
