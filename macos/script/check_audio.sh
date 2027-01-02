#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
swift build --disable-sandbox --scratch-path "${BUILD_ROOT:-$T/build}" --product DrylessMac
B=$(swift build --disable-sandbox --scratch-path "${BUILD_ROOT:-$T/build}" --show-bin-path)
M=Sources/DrylessMac
# Exercise AVAudioPlayer without changing system volume or playing audible cues.
sed '/let player = try AVAudioPlayer(contentsOf: url)/a\
        player.volume = 0
' "$M/Services/AlertService.swift" > "$T/AlertService.swift"
grep -q 'player.volume = 0' "$T/AlertService.swift"
cp -R "$B/DrylessMac_DrylessMac.bundle" "$T/"
swiftc -parse-as-library -I "$B/Modules" -I "$B/CMediaPipe.build" \
  "$B"/DrylessCore.build/*.swift.o "$B"/CMediaPipe.build/Tracker.c.o \
  "$M"/Models/*.swift "$M"/Stores/AppController.swift \
  "$M"/Services/{CameraService,FaceGeometry,FrameAnalyzer,IntelEyes,VisionBlinkDetector,ReleaseCheck}.swift \
  "$M"/Support/{AppResources,BrandAssets,Formatters,L10n,ReadmeDemoFixture,StatusPresentation}.swift \
  "$T/AlertService.swift" Tests/AudioRegression/Check.swift -o "$T/check"
"$T/check" "$@" muted &
pid=$!
"$T/check" "$@" sound
wait "$pid"
