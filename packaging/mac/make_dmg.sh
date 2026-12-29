#!/bin/bash
# The Mac disk image (PLAN.md Phase 12): Sciribe.app, a link to Applications and how
# to open an app that isn't signed with an Apple certificate.
#     packaging/mac/make_dmg.sh DIST_FOLDER OUT.dmg
set -euo pipefail
dist="$1"; out="$2"
here="$(cd "$(dirname "$0")" && pwd)"
stage="$(mktemp -d)"
trap 'rm -rf "$stage"' EXIT
ditto "$dist/Sciribe.app" "$stage/Sciribe.app"
ln -s /Applications "$stage/Applications"
cp "$here/How to open Sciribe.txt" "$stage/"
codesign --verify --deep --strict "$stage/Sciribe.app"
rm -f "$out"
hdiutil create -volname "Sciribe" -srcfolder "$stage" -fs HFS+ -format UDZO \
  -imagekey zlib-level=9 -ov "$out"
hdiutil verify "$out"
