#!/usr/bin/env bash
# Sign TouchGrass.app inside-out: every Mach-O file, then each framework, then the app itself.
#
#   packaging/sign_app.sh dist/TouchGrass.app
#
# With MACOS_SIGN_IDENTITY set (for example "Developer ID Application: Name (TEAMID)") the app is signed with
# the hardened runtime and a secure timestamp, as notarisation requires. Without it the app is signed ad hoc
# ("-"), which Apple Silicon needs in order to run it at all, but Gatekeeper will not trust it.
set -euo pipefail

APP="${1:?usage: sign_app.sh path/to/TouchGrass.app}"
HERE="$(cd "$(dirname "$0")" && pwd)"
IDENTITY="${MACOS_SIGN_IDENTITY:--}"

if [ "$IDENTITY" = "-" ]; then
  OPTS=(--force --sign -)
  echo "Signing ad hoc (no Developer ID identity supplied)."
else
  OPTS=(--force --sign "$IDENTITY" --options runtime --timestamp)
  echo "Signing with the Developer ID identity, hardened runtime on."
fi

count=0
while IFS= read -r -d '' file; do
  if file -b "$file" | grep -q "Mach-O"; then
    codesign "${OPTS[@]}" "$file"
    count=$((count + 1))
  fi
done < <(find "$APP" -type f -print0)
echo "Signed $count Mach-O files."

# Framework bundles (Qt ships as frameworks), deepest first.
while IFS= read -r -d '' framework; do
  codesign "${OPTS[@]}" "$framework"
done < <(find "$APP" -type d -name "*.framework" -print0 | sort -rz)

codesign "${OPTS[@]}" --entitlements "$HERE/entitlements.plist" "$APP"
codesign --verify --deep --strict --verbose=2 "$APP"
echo "Signature verified."
