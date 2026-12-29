#!/usr/bin/env bash
# Submit a signed .app (zipped) or .dmg to Apple's notary service, wait for the verdict, and staple the ticket.
#
#   packaging/notarize.sh dist/TouchGrass.app
#   packaging/notarize.sh dist/TouchGrass-0.6.0-macos-arm64.dmg
#
# Credentials come from the environment (GitHub Actions secrets). Either an App Store Connect API key:
#   APPLE_API_KEY (the text of the .p8 file), APPLE_API_KEY_ID, APPLE_API_ISSUER_ID
# or an Apple ID with an app-specific password:
#   APPLE_ID, APPLE_APP_SPECIFIC_PASSWORD, APPLE_TEAM_ID
set -euo pipefail

TARGET="${1:?usage: notarize.sh path/to/TouchGrass.app|.dmg}"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

if [ -n "${APPLE_API_KEY:-}" ]; then
  umask 077
  printf '%s\n' "$APPLE_API_KEY" > "$WORK/AuthKey.p8"
  AUTH=(--key "$WORK/AuthKey.p8" --key-id "${APPLE_API_KEY_ID:?APPLE_API_KEY_ID is required}" --issuer "${APPLE_API_ISSUER_ID:?APPLE_API_ISSUER_ID is required}")
elif [ -n "${APPLE_ID:-}" ]; then
  AUTH=(--apple-id "$APPLE_ID" --password "${APPLE_APP_SPECIFIC_PASSWORD:?APPLE_APP_SPECIFIC_PASSWORD is required}" --team-id "${APPLE_TEAM_ID:?APPLE_TEAM_ID is required}")
else
  echo "No notarisation credentials in the environment." >&2
  exit 2
fi

case "$TARGET" in
  *.app) SUBMIT="$WORK/$(basename "$TARGET").zip"; ditto -c -k --keepParent "$TARGET" "$SUBMIT" ;;
  *) SUBMIT="$TARGET" ;;
esac

echo "Submitting $(basename "$SUBMIT") to the Apple notary service..."
xcrun notarytool submit "$SUBMIT" "${AUTH[@]}" --wait --output-format json > "$WORK/result.json"
cat "$WORK/result.json"
STATUS="$(python3 -c "import json,sys; print(json.load(open(sys.argv[1])).get('status',''))" "$WORK/result.json")"
ID="$(python3 -c "import json,sys; print(json.load(open(sys.argv[1])).get('id',''))" "$WORK/result.json")"
if [ "$STATUS" != "Accepted" ]; then
  echo "Notarisation was not accepted (status: $STATUS). Apple's log:" >&2
  xcrun notarytool log "$ID" "${AUTH[@]}" >&2 || true
  exit 1
fi
xcrun stapler staple "$TARGET"
xcrun stapler validate "$TARGET"
echo "Notarised and stapled: $TARGET"
