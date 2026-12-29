#!/bin/bash
# The Mac disk image for one kind of Mac (PLAN.md Phase 12), built on a Mac with
# Apple Silicon (the Intel one under Rosetta):
#     packaging/mac/build.sh arm64|x86_64 WORK_FOLDER
# A Python of its own (uv's, which runs on macOS 11 and later) and packages chosen for
# macOS 13 (pypdfium2 needs it); Tectonic's release; the TeX files seeded; PyInstaller; then checked: every
# binary runs on macOS 13, the self-test offline in a folder with ø, the UI in a
# browser, no keys or personal names. The image lands in build/release/.
set -euo pipefail
arch="$1"; work="$(mkdir -p "$2" && cd "$2" && pwd)"
root="$(cd "$(dirname "$0")/../.." && pwd)"
TECTONIC=0.17.0
MIN_MACOS=13.0
case "$arch" in
  arm64) name=mac-apple-silicon; triple=aarch64-apple-darwin; run=(arch -arm64) ;;
  x86_64) name=mac-intel; triple=x86_64-apple-darwin; run=(arch -x86_64) ;;
  *) echo "arm64 or x86_64"; exit 2 ;;
esac
export MACOSX_DEPLOYMENT_TARGET=$MIN_MACOS
cd "$root"

echo "== Python and packages for macOS $MIN_MACOS ($arch)"
uv python install "cpython-3.12-macos-$arch"
rm -rf "$work/venv"
uv venv --no-config --python "cpython-3.12-macos-$arch" "$work/venv"
uv export --frozen --no-dev --no-emit-project > "$work/requirements.txt"
uv pip install --python "$work/venv/bin/python" --python-platform "$triple" \
  -r "$work/requirements.txt" pyinstaller==6.22.3
py=("${run[@]}" "$work/venv/bin/python")

echo "== Tectonic $TECTONIC"
if [ ! -x "$work/tectonic/tectonic" ]; then
  mkdir -p "$work/tectonic" "$work/dl"
  curl -sSfL -o "$work/dl/t.tar.gz" \
    "https://github.com/tectonic-typesetting/tectonic/releases/download/tectonic%40$TECTONIC/tectonic-$TECTONIC-$triple.tar.gz"
  tar xzf "$work/dl/t.tar.gz" -C "$work/tectonic"
  rm -rf "$work/dl"
fi
if otool -L "$work/tectonic/tectonic" | tail -n +2 | grep -v -E "^\s+(/System/|/usr/lib/)"; then
  echo "Tectonic needs libraries a Mac doesn't have"; exit 1
fi

echo "== The TeX files"
if [ ! -f "$work/tectonic-cache/VERSION" ]; then
  PYTHONPATH="$root" "${py[@]}" packaging/seed_tectonic_cache.py "$work/tectonic/tectonic" "$work/tectonic-cache"
fi

echo "== PyInstaller"
(cd sciribe/ui/components && [ -f dist/index.js ]) || { echo "build the components first"; exit 1; }
SCIRIBE_BUILD="$work" "${py[@]}" -m PyInstaller --noconfirm --distpath "$work/dist" \
  --workpath "$work/pyi" packaging/sciribe.spec > "$work/pyinstaller.log" 2>&1 \
  || { tail -30 "$work/pyinstaller.log"; exit 1; }
app="$work/dist/Sciribe.app"

echo "== Every binary for $arch and macOS $MIN_MACOS"
bad=0
while IFS= read -r -d '' f; do
  file -b "$f" | grep -q Mach-O || continue
  if ! lipo -archs "$f" | grep -qw "$arch"; then echo "not $arch: $f"; bad=1; fi
  v=$(otool -l -arch "$arch" "$f" | awk '/LC_BUILD_VERSION/{b=1} b&&/minos/{print $2; exit} /LC_VERSION_MIN_MACOSX/{m=1} m&&/ version/{print $2; exit}')
  if [ -n "$v" ] && [ "$(printf '%s\n%s\n' "$v" "$MIN_MACOS" | sort -V | tail -1)" != "$MIN_MACOS" ]; then
    echo "needs macOS $v: $f"; bad=1
  fi
done < <(find "$app" -type f -print0)
[ $bad = 0 ] || exit 1
codesign --verify --deep --strict "$app"

echo "== Self-test, offline, in a folder with ø"
rm -rf "$work/self-test ø" "$work/home ø"
(export HTTPS_PROXY=http://127.0.0.1:9 HTTP_PROXY=http://127.0.0.1:9 https_proxy=http://127.0.0.1:9 http_proxy=http://127.0.0.1:9
 SCIRIBE_HOME="$work/home ø" PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring \
   "$app/Contents/MacOS/Sciribe" --self-test "$work/self-test ø" > /dev/null 2>&1) || true
cat "$work/self-test ø/self-test.txt" | cut -c1-160
grep -q '^PASSED$' "$work/self-test ø/self-test.txt"

echo "== The UI in a browser"
rm -rf "$work/smoke ø"
uv run --with playwright python packaging/smoke_ui.py "$app/Contents/MacOS/Sciribe" "$work/smoke ø" | tail -3

echo "== The disk image"
mkdir -p build/release
version=$(sed -n 's/^version = "\(.*\)"/\1/p' pyproject.toml)
dmg="build/release/Sciribe-$version-$name.dmg"
packaging/mac/make_dmg.sh "$work/dist" "$dmg" > /dev/null
uv run python packaging/scan_release.py "$app" "$dmg"
ls -la "$dmg"
