# Bundled Resource Provenance

The macOS app uses the same approved Dryless eye assets and alert sounds as the Windows app. Their canonical repository paths are `icon.png`, `assets/icons/`, and `sounds/`. The open-eye line source matches `icon.png`; macOS converts its monochrome ink into a transparent template at runtime.

The GitHub mark is the official Primer Octicon `mark-github-16.svg`, downloaded from `github/primer` at `https://raw.githubusercontent.com/primer/octicons/main/icons/mark-github-16.svg`. It is covered by the bundled `Licenses/github-octicons-LICENSE.md`.

Model sources and runtime notices are in `Licenses/Models.md` and the adjacent licenses.
The packaging script verifies the original arm64 runtime before signing and checks all three model digests.
The app also checks the models before using them.

## SHA-256

```text
64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff  Models/face_landmarker.task
4daa100034482525a26c9afb9297c16580a531189e66e3d2b2ac7d32becfd593  Models/open-closed-eye.onnx
490e9ea734313e0de10fa0cd9e3c6133e36ea4db2b7a49bde9ef019f72796b8e  Models/selfie_segmenter_landscape.tflite
0f239c1d2699b42691b1dfec00e3904e24fa6066483f5fafcc82aec5ac4810a6  Icons/desktop-eye-sage.ico
8257a9a59d9836324aef64024fdb02e55ac3857e52848e45c035dd1bc0045e5f  Icons/desktop-eye-transparent.png
7ecbbf2ee6b04b10b872ed48abef02386649f9e448f1c73c8a0d3508380a66c2  Icons/eye-open-line-source.png
07dabe5540e934c4b4c1f6dc9c06c0df659edf41bffc45aaedba95cfd46cec2f  Icons/eye-closed-source.png
7421820090b50ac79d7c2bf7c951a433d7098a8a9c474809207bdd45f62d9d46  Icons/github-mark.svg
21cafb3a872a6c8f0fb188bf9cfad4238309d47ddde356122220615364804305  Sounds/blip/alert0.wav
8281a4a7903eb8914c809127a0aecc54150dbfba28926b321926436d13b6971c  Sounds/blip/alert1.wav
8a961316032fc65c16989187502647f09e73a3d5c4699d5150ca74aebea395b5  Sounds/blip/alert2.wav
a499d2505adc34a6c769d8f2889ef2958f98f4f84c1b13a70d19f5e65b6041c5  Sounds/microbreak/started.wav
09a4c335af450f2e96a9b4ddba9f644d88650e2e0c0639f4b3ba8e2f3e6195ac  Sounds/original/alert0.wav
9ddbe98ac00f951d7c193cbcfbb2fd206f13bbc8cb345c613c139c89b5e4e46c  Sounds/original/alert1.wav
187d088076ffc81f104d2d62f136ceda65c974fb1425f3a0c947178ec4dff9e8  Sounds/original/alert2.wav
18c58897b773d26c526ad65ac6869a42d58e3372ad0643b606550e77e9eb28fa  Sounds/polite/alert0.wav
688d6c88b1db0211bdc8a09bbf48d1357c69b6bee551202107282ab0e5780641  Sounds/polite/alert1.wav
9cf1b62783a9ca868f2624e55ef85f879e7bba923532e4fd74436cac7f3b0a51  Sounds/polite/alert2.wav
00bb1c9378498320c4545cba6424086e511837087835faf01797af3310d62da5  Sounds/sharp/alert0.wav
67ed523856de3ef5b702554e90e9e2614670ee519b7409459168d5a0146291f5  Sounds/sharp/alert1.wav
cd303960231b09aaedd32dd90bc659852a1c45d3bc2f35e189bf99253c17fcc8  Sounds/sharp/alert2.wav
```
