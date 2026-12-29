#!/usr/bin/env bash
# Mount the finished DMG read-only, verify the app inside it exactly as a user would receive it, and unmount.
#
#   packaging/verify_dmg.sh dist/TouchGrass-0.6.0-macos-arm64.dmg [--require-signature] [--require-camera-entitlement]
set -euo pipefail

DMG="${1:?usage: verify_dmg.sh file.dmg [verify_bundle options]}"
shift || true
HERE="$(cd "$(dirname "$0")" && pwd)"
MOUNT="$(mktemp -d)"
cleanup() { hdiutil detach "$MOUNT" -force >/dev/null 2>&1 || true; rmdir "$MOUNT" 2>/dev/null || true; }
trap cleanup EXIT

hdiutil verify "$DMG"
hdiutil attach "$DMG" -nobrowse -readonly -mountpoint "$MOUNT" >/dev/null
test -d "$MOUNT/TouchGrass.app" || { echo "FAIL  TouchGrass.app is not in the disk image" >&2; exit 1; }
test -L "$MOUNT/Applications" || { echo "FAIL  the Applications shortcut is missing" >&2; exit 1; }
python3 "$HERE/verify_bundle.py" "$MOUNT/TouchGrass.app" "$@"
