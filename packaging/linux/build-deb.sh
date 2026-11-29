#!/usr/bin/env bash
# Build the system-installed Linux desktop from the AppDir staged by build-appimage.sh.
# The package manager owns the Chromium sandbox helper; no sandbox-disabling flags are used.
set -euo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
APPDIR="$REPO/build/appimage/Granum.AppDir"
DESKTOP="$APPDIR/usr/desktop"
VERSION="$(sed -n 's/^version = "\(.*\)"/\1/p' "$REPO/pyproject.toml" | head -1)"
STAGE="$REPO/build/deb/Granum"
OUT="$REPO/dist/granum_${VERSION}_amd64.deb"
if [ ! -x "$DESKTOP/granum" ]; then
  echo "Build packaging/linux/build-appimage.sh first to stage the bundled runtime." >&2
  exit 1
fi
rm -rf "$STAGE"
mkdir -p "$STAGE/opt" "$STAGE/DEBIAN" "$STAGE/usr/bin" "$STAGE/usr/share/applications" "$STAGE/usr/share/icons/hicolor/256x256/apps"
cp -a "$DESKTOP" "$STAGE/opt/granum"
chmod 4755 "$STAGE/opt/granum/chrome-sandbox"
install -m 755 "$REPO/packaging/linux/granum-cli" "$STAGE/usr/bin/granum"
install -m 755 "$REPO/packaging/linux/require-stopped" "$STAGE/DEBIAN/preinst"
install -m 755 "$REPO/packaging/linux/require-stopped" "$STAGE/DEBIAN/prerm"
sed "s/@VERSION@/$VERSION/" "$REPO/packaging/linux/granum.desktop" > "$STAGE/usr/share/applications/granum.desktop"
cp "$REPO/src/granum/assets/granum-256.png" "$STAGE/usr/share/icons/hicolor/256x256/apps/granum.png"
cat > "$STAGE/DEBIAN/control" <<EOF
Package: granum
Version: $VERSION
Section: science
Priority: optional
Architecture: amd64
Maintainer: Siddharth Umakarthikeyan <siddharthumakarthikeyan@gmail.com>
Depends: libc6 (>= 2.35), libnss3, libnspr4, libatk1.0-0, libatk-bridge2.0-0, libcups2, libdrm2, libdbus-1-3, libxkbcommon0, libx11-6, libxcomposite1, libxdamage1, libxext6, libxfixes3, libxrandr2, libgbm1, libasound2 | libasound2t64, libpango-1.0-0, libcairo2, libgtk-3-0 | libgtk-3-0t64
Installed-Size: $(du -sk "$STAGE/opt/granum" | cut -f1)
Description: Granum data and model workspace
 A standalone desktop with a bundled local Python engine and command-line tools.
EOF
dpkg-deb --root-owner-group --build "$STAGE" "$OUT"
PY="$DESKTOP/resources/python/bin/python3"
WHEEL="$(ls "$REPO"/build/appimage/wheel/granum-*.whl)"
"$PY" -I "$REPO/tools/release_manifest.py" --wheel "$WHEEL" --version "$VERSION" --artifact "$OUT" --desktop-runtime "$DESKTOP/resources/desktop-runtime.json"
