#!/usr/bin/env bash
set -euo pipefail
# Finder can attach metadata in Documents. Stage and verify a clean copy again.
app="$1"
dmg="$2"
name="$(basename "$app")"
[[ "$name" == 'Dryless.app' || "$name" == 'Dryless Preview.app' || "$name" == 'Dryless Preview 031D.app' ]]
[[ -d "$app" && "$dmg" == *.dmg && ! -e "$dmg" ]]
tmp="$(mktemp -d)"
cleanup() {
    if mount | grep -Fq " on $tmp/check ("; then
        hdiutil detach "$tmp/check" || return 1
    fi
    rm -rf "$tmp"
}
trap cleanup EXIT
mkdir -p "$tmp/stage" "$tmp/check"
ditto --norsrc --noextattr "$app" "$tmp/stage/$name"
codesign --verify --deep --strict "$tmp/stage/$name"
ln -s /Applications "$tmp/stage/Applications"
hdiutil create -quiet -fs HFS+ -format UDZO -volname "${name%.app}" \
    -srcfolder "$tmp/stage" "$tmp/candidate.dmg"
hdiutil verify "$tmp/candidate.dmg"
hdiutil attach -readonly -nobrowse -mountpoint "$tmp/check" "$tmp/candidate.dmg"
[[ "$(readlink "$tmp/check/Applications")" == /Applications ]]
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
hdiutil detach "$tmp/check"
cp -nX "$tmp/candidate.dmg" "$dmg"
cmp "$dmg" "$tmp/candidate.dmg"
shasum -a 256 "$dmg"
