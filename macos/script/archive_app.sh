#!/usr/bin/env bash
set -euo pipefail
# Finder can attach metadata in Documents. Stage and verify a clean copy again.
app="$1"
zip="$2"
name="$(basename "$app")"
[[ "$name" == 'Dryless.app' || "$name" == 'Dryless Preview.app' ]]
[[ -d "$app" && "$zip" == *.zip && ! -e "$zip" ]]
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/stage" "$tmp/check"
ditto --norsrc --noextattr "$app" "$tmp/stage/$name"
codesign --verify --deep --strict "$tmp/stage/$name"
ditto -c -k --norsrc --noextattr --keepParent "$tmp/stage/$name" "$tmp/candidate.zip"
unzip -tq "$tmp/candidate.zip"
ditto -x -k "$tmp/candidate.zip" "$tmp/check"
contents="$tmp/check/$name/Contents"
codesign --verify --deep --strict --verbose=2 "$tmp/check/$name"
plutil -lint "$contents/Info.plist"
for executable in "$contents/MacOS/DrylessMac" "$contents/Frameworks/libmediapipe.dylib"; do
    file "$executable"
    [[ "$(lipo -archs "$executable")" == arm64 ]]
    if otool -L "$executable" | tail -n +2 | grep -Ev '^[[:space:]]+(/usr/lib/|/System/Library/|@rpath/)' ; then
        echo "Unexpected dynamic dependency" >&2
        exit 1
    fi
done
cp -nX "$tmp/candidate.zip" "$zip"
cmp "$zip" "$tmp/candidate.zip"
shasum -a 256 "$zip"
