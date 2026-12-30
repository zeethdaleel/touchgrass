#!/usr/bin/env bash
# Create the GitHub release for a tag if it does not exist yet, then upload (or replace) the given files.
# The macOS and Linux workflows both call this, in either order.
#
#   packaging/publish_release.sh v0.6.0 file...
set -euo pipefail
TAG="${1:?usage: publish_release.sh TAG FILE...}"
shift
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="${GITHUB_REPOSITORY:?GITHUB_REPOSITORY must be set}"
if ! gh release view "$TAG" --repo "$REPO" >/dev/null 2>&1; then
  # The other workflow may create it at the same moment: if creating fails, it must exist now.
  gh release create "$TAG" --repo "$REPO" --title "TouchGrass ${TAG#v}" --notes-file "$HERE/release-notes.md" \
    || gh release view "$TAG" --repo "$REPO" >/dev/null
fi
gh release upload "$TAG" "$@" --repo "$REPO" --clobber
