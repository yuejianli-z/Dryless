#!/usr/bin/env bash
set -euo pipefail
# Use only the native Tasks library. No Python runtime or installation.
contents="$1"
test "$(uname -m)" = arm64 || { echo "The 0.10.33 runtime requires Apple silicon" >&2; exit 1; }
name=mediapipe-0.10.33-py3-none-macosx_11_0_arm64.whl
temp="$(mktemp -d)"
trap 'rm -rf "$temp"' EXIT
wheel="${DRYLESS_MEDIAPIPE_WHEEL:-}"
if [[ -z "$wheel" ]]; then
  wheel="$temp/$name"
  curl --fail --location --proto '=https' --proto-redir '=https' \
    "https://files.pythonhosted.org/packages/py3/m/mediapipe/$name" -o "$wheel"
fi
check_digest() {
  [[ "$(shasum -a 256 "$1" | cut -d' ' -f1)" = "$2" ]] || { echo "Digest mismatch for $1" >&2; exit 1; }
}
check_digest "$wheel" f8dd00affe7d02479cb2e5af8ca5899d2618d6cbc316507a56d41cf62cdbc4d2
lib="$temp/libmediapipe.dylib"
unzip -p "$wheel" mediapipe/tasks/c/libmediapipe.dylib > "$lib"
check_digest "$lib" 081bb7ef8fff36d82ca798ae349fa2d5f6e3bc562503eb46b64f1df663f48e79
resources="$contents/Resources/DrylessMac_DrylessMac.bundle"
check_digest "$resources/Models/face_landmarker.task" 64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff
check_digest "$resources/Models/open-closed-eye.onnx" 4daa100034482525a26c9afb9297c16580a531189e66e3d2b2ac7d32becfd593
check_digest "$resources/Models/selfie_segmenter_landscape.tflite" 490e9ea734313e0de10fa0cd9e3c6133e36ea4db2b7a49bde9ef019f72796b8e
check_digest "$resources/Licenses/open-closed-eye-LICENSE.txt" db231b35ec46df91df83044d2a5c376757833423911459743353f54ddb783c2e
check_digest "$resources/Licenses/mediapipe-LICENSE.txt" 8707eef0533987efc5b155d64761eeb6e20793f50b9bd1a68dad1cf4719d0ed8
mkdir -p "$contents/Frameworks"
install -m 755 "$lib" "$contents/Frameworks/libmediapipe.dylib"
codesign --force --sign - "$contents/Frameworks/libmediapipe.dylib"
