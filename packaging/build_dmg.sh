#!/usr/bin/env bash
# Package a (signed) TouchGrass.app into a compressed disk image with an Applications shortcut.
#
#   packaging/build_dmg.sh dist/TouchGrass.app dist/TouchGrass-0.6.0-macos-arm64.dmg
set -euo pipefail

APP="${1:?usage: build_dmg.sh TouchGrass.app output.dmg}"
OUT="${2:?usage: build_dmg.sh TouchGrass.app output.dmg}"
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT

# ditto keeps symlinks, extended attributes and the code signature intact (cp -R can break them).
ditto "$APP" "$STAGE/$(basename "$APP")"
ln -s /Applications "$STAGE/Applications"
rm -f "$OUT"
hdiutil create -volname "TouchGrass" -srcfolder "$STAGE" -fs HFS+ -format UDZO -imagekey zlib-level=9 -ov "$OUT"
echo "Created $OUT ($(du -h "$OUT" | cut -f1))"
