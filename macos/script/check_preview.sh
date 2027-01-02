#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/home" "$tmp/data" "$tmp/temp"
export HOME="$tmp/home" CFFIXED_USER_HOME="$tmp/home" TMPDIR="$tmp/temp/"
export DRYLESS_DATA_DIR="$tmp/data"
build="${BUILD_ROOT:-$tmp/build}"
swift build --disable-sandbox --scratch-path "$build" --product DrylessCoreChecks
bin="$(swift build --disable-sandbox --scratch-path "$build" --show-bin-path)"
"$bin/DrylessCoreChecks"
swiftc Sources/DrylessMac/Support/Formatters.swift Tests/RateFormatting/Check.swift -o "$tmp/formats"
"$tmp/formats"
core=(-parse-as-library -target arm64-apple-macosx14.0 -I "$bin/Modules" "$bin"/DrylessCore.build/*.swift.o)
swiftc "${core[@]}" Sources/DrylessMac/Services/ReleaseCheck.swift Tests/UpdateRegression/Check.swift -o "$tmp/update"
"$tmp/update"
# Generate the resource bundle and C module without running the standard application.
swift build --disable-sandbox --scratch-path "$build" --product DrylessMac
ln -s "$bin/DrylessMac_DrylessMac.bundle" "$tmp/DrylessMac_DrylessMac.bundle"
sources=()
while IFS= read -r f; do sources+=("$f"); done < <(find Sources/DrylessMac -name '*.swift' ! -name DrylessMacApp.swift)
swiftc "${core[@]}" -DDRYLESS_CAMERA_FREE -I "$bin/CMediaPipe.build" "$bin"/CMediaPipe.build/Tracker.c.o \
    "${sources[@]}" Tests/CameraFreeRegression/Check.swift -o "$tmp/preview"
nm -u "$tmp/preview" > "$tmp/imports"
if grep -Eq 'AVCapture|SMAppService|SMLogin' "$tmp/imports"; then exit 1; fi
"$tmp/preview"
test -z "$(ls -A "$tmp/data")"
