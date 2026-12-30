#!/usr/bin/env bash
# Turn the PyInstaller folder build (dist/TouchGrass) into a single TouchGrass AppImage.
#
#   packaging/linux/build_appimage.sh dist/TouchGrass dist/TouchGrass-0.6.0-linux-x86_64.AppImage
#
# appimagetool is downloaded from a fixed release and checked against its SHA-256 before use.
set -euo pipefail

SRC="${1:?usage: build_appimage.sh dist/TouchGrass output.AppImage}"
OUT="${2:?usage: build_appimage.sh dist/TouchGrass output.AppImage}"
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
TOOL_VERSION="1.9.1"
TOOL_SHA256="ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0"
TOOL_URL="https://github.com/AppImage/appimagetool/releases/download/$TOOL_VERSION/appimagetool-x86_64.AppImage"
CACHE="${APPIMAGETOOL_CACHE:-$ROOT/build/appimagetool}"
TOOL="$CACHE/appimagetool-$TOOL_VERSION-x86_64.AppImage"

test -x "$SRC/TouchGrass" || { echo "No PyInstaller build at $SRC" >&2; exit 1; }

mkdir -p "$CACHE"
if [ ! -f "$TOOL" ] || ! echo "$TOOL_SHA256  $TOOL" | sha256sum -c --quiet - 2>/dev/null; then
  echo "Downloading appimagetool $TOOL_VERSION"
  curl -fsSL -o "$TOOL.part" "$TOOL_URL"
  echo "$TOOL_SHA256  $TOOL.part" | sha256sum -c --quiet - || { echo "appimagetool checksum mismatch" >&2; rm -f "$TOOL.part"; exit 1; }
  mv "$TOOL.part" "$TOOL"
fi
chmod +x "$TOOL"

APPDIR="$(mktemp -d)/TouchGrass.AppDir"
trap 'rm -rf "$(dirname "$APPDIR")"' EXIT
mkdir -p "$APPDIR/usr/lib" "$APPDIR/usr/share/applications" "$APPDIR/usr/share/icons/hicolor/256x256/apps"
cp -a "$SRC" "$APPDIR/usr/lib/touchgrass"
install -m 755 "$HERE/AppRun" "$APPDIR/AppRun"
install -m 644 "$HERE/touchgrass.desktop" "$APPDIR/touchgrass.desktop"
install -m 644 "$HERE/touchgrass.desktop" "$APPDIR/usr/share/applications/touchgrass.desktop"
QT_QPA_PLATFORM=offscreen python "$ROOT/packaging/make_icon.py" --png "$APPDIR/touchgrass.png" 256
cp "$APPDIR/touchgrass.png" "$APPDIR/usr/share/icons/hicolor/256x256/apps/touchgrass.png"
ln -s touchgrass.png "$APPDIR/.DirIcon"

mkdir -p "$(dirname "$OUT")"
rm -f "$OUT"
# Extract-and-run: appimagetool is itself an AppImage, and build machines (containers) often lack FUSE.
ARCH=x86_64 APPIMAGE_EXTRACT_AND_RUN=1 "$TOOL" --no-appstream "$APPDIR" "$OUT"
chmod +x "$OUT"
echo "Created $OUT ($(du -h "$OUT" | cut -f1))"
