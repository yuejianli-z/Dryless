# Third-party materials

Dryless-owned source retains the MIT license in LICENSE. This does not relicense
third-party code or assets. The combined executable contains GPLv3 components
(PyQt6 and the specified sounds); it must not be described as MIT-only.
Public releases include the corresponding Dryless source and build instructions.
Distribution must retain dependency licenses and their corresponding-source
obligations, including Qt/PyQt.

| Component | Source / terms |
| --- | --- |
| PyQt6 | https://www.riverbankcomputing.com/software/pyqt — GPLv3 distribution |
| Qt 6 | https://www.qt.io/licensing/open-source-lgpl-obligations — retain actual module terms |
| MediaPipe | https://github.com/google-ai-edge/mediapipe — Apache-2.0 |
| Google MediaPipe SelfieSegmenter (landscape, float16, v1) | [Model information](https://developers.google.com/edge/mediapipe/solutions/vision/image_segmenter) · [Original model](https://storage.googleapis.com/mediapipe-models/image_segmenter/selfie_segmenter_landscape/float16/1/selfie_segmenter_landscape.tflite) |
| OpenCV | https://github.com/opencv/opencv — Apache-2.0 |
| Intel Open Model Zoo open-closed-eye-0001 | [Model and checksum](https://github.com/openvinotoolkit/open_model_zoo/blob/2023.3.0/models/public/open-closed-eye-0001/model.yml) · [Original ONNX weights](https://storage.openvinotoolkit.org/repositories/open_model_zoo/public/2022.1/open-closed-eye-0001/open_closed_eye.onnx) · [Apache-2.0](open-closed-eye-LICENSE.txt) |
| Inter / Noto derived fonts | assets/fonts/README.md and bundled OFL files |
| Polite / Sharp | akx notifications; CC0 option; sounds/akx-LICENSE.md |
| Blip | BreakTimer commit b8156788e54e5f3f81cb6d232239bfcfb975bfd7; sounds/breaktimer-LICENSE.md (GPLv3) |
| Microbreak | Workrave commit 0ce618303e09c0d006ddcda8e29240786661805a; sounds/workrave-COPYING (GPLv3) |

Exact original audio source paths and transformations are documented in
sounds/BUILTIN-SOUNDS.md. The selected Dryless sounds and approved logo are retained in the release.
This notice is an inventory, not a claim that an independent legal audit occurred.

GitHub mark: Primer Octicons, https://github.com/primer/octicons; bundled MIT license at assets/icons/octicons-LICENSE.txt. SVG source: https://raw.githubusercontent.com/primer/octicons/main/icons/mark-github-16.svg. Downloaded 2026-09-13; exact bundled hash is in release-assets.json.
