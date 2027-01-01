# Dryless for macOS 0.3.1

Dryless uses SwiftUI and AVFoundation on Apple silicon with macOS 14 or later. The window and menu bar share the camera, pause and sound controls. Choose English or Simplified Chinese and follow the system appearance or choose light or warm gray. New profiles start in warm gray.

## Startup and privacy

Start at login is off by default. After the first successful eye tracking sample in normal use, Dryless offers it once in the foreground. Change it later in Settings. Dryless reads the system login item status via [SMAppService](https://developer.apple.com/documentation/servicemanagement/smappservice). If macOS requires approval, use Login Items in System Settings.

Manual launches show the window. Login launches start in the menu bar by default. Closing the window normally keeps Dryless running. Both behaviors are adjustable. Choose **Quit Dryless** to stop it. Camera startup defaults to Remember last, initially off. Switching back to Remember last uses the current camera state, then follows manual changes. Always off and Auto start override that choice. Grant camera access by starting the camera manually. Automatic launches and resumes never request permission.

Locking releases the camera by default. Sleep and user switching always interrupt capture. The separate resume switch applies to all three interruptions. When enabled, only previously active monitoring resumes, after all interruptions end.

History saving defaults to on with no expiry. Turning it off keeps live counts and reminders working. The 30- and 90-day options count local calendar days including today. Shortening retention and clearing history require confirmation and apply to app-managed migration backups as well. Clear leaves settings and exported CSV files in place. Saving resumes with the next full minute to avoid writing earlier observations.

Offline mode defaults to off. Turning it on cancels the app’s update check and blocks automatic checks, manual checks and external links, including the project and issue tracker. Detection always uses local models. These controls cover Dryless code. Network behavior of third-party libraries and macOS has not been independently audited.

## Monitoring

- Camera input stays in memory. Hiding the preview keeps detection running. Pausing reminders keeps counting blinks and respects the history setting. Muting silences automatic cues. Stopping the camera ends tracking and remembers the user's choice.
- MediaPipe Face Landmarker locates the face and both eyes. Pose, contour geometry and local contrast gate two registered 32×32 BGR eye crops. Accelerate evaluates Intel open-closed-eye-0001 with the original weights and (pixel − 127) / 255 normalization. The detector combines each score with eyelid motion and a separate baseline for each eye.
- The advanced detection interval is 1–5 frames (default 2). Motion can trigger extra samples. A clear, steady open view may reuse locations for less than 120 ms. Every such sample gets new scores. The diagnostics button and ⇧⌘D show immediate decisions, quality, scores and separate rates for sampling and landmark refresh. Control-Shift-D also works on Monitor. Diagnostics require a running camera and a visible preview. Hiding the preview hides the panel until the preview returns. Stopping the camera clears the selection. Settings shows the measured interval. A closed-eye frame means an analyzed sample.
- Hidden, repeatedly empty scenes use a motion check and periodic full probes. After 400 ms without a face, Selfie Segmenter Landscape checks presence. Two consistent votes are required. Presence alone advances only the microbreak clock. Loss of tracking immediately suspends automatic audio and resets the reminder clock after 750 ms.
- Each eye has its own baseline. A narrow opening can calibrate from strong bilateral open scores. Uncertain scores require a bilateral dip and recovery, which do not count as a blink. A blink counts on reopening. Auto can recheck two stable observations at a new angle within 250 ms. Manual gates require a minimum duration or 1–10 consecutive closed samples. A missing sample breaks the run. After a partial closure and brief occlusion, the reminder stays paused until the eyes reopen clearly or recover for 200 ms.
- The reminder clock advances only between open observations at most 250 ms apart. Closure or lost tracking stops automatic audio. At 800 ms the whole closure is discarded. The closed-eyes label requires two continuous seconds of deep bilateral closure after confirmed opening.
- Three reminder stages default to 8 seconds, then 5-second intervals. The strongest stage repeats. Polite, Sharp, Ding and Blip each have three sounds. After 20 minutes of presence the break prompt takes priority for up to 30 seconds. Its single sound requires confirmed open eyes.
- Live rates cover the trailing 60 seconds, including during a rest while 30 valid seconds remain. Exposure stops accruing during the rest. Durations within 1e-8 seconds of 30 normalize to 30 before rolling and minute eligibility checks. A 29.999-second record is still ineligible. Three continuous seconds without a usable video frame signal a disconnect independently of face tracking and inference intervals.
- Monitor and Stats share one single-row timeline. Automatic mode shows 15, 30 or 60 minutes. The window can also be selected manually. Gray bars use a common scale based on the most recent 60 minutes with a minimum ceiling of 30 blinks/min. Each bar has a 4-point color mark. Changing the window leaves the history range, bubbles and CSV export unchanged. The color mark, legend, ring and trend bubbles use the unrounded rate and the same sRGB stops at 0, 1, 3, 4.5, 6, 7.5, 9, 11, 12, 15 and 20 in both themes. Color caps at 20, ring sweep at 40. A true zero shows a 0 with a colored mark and a ring origin. An empty outline can be selected to inspect missing data.
- Values below the bars use up to one decimal when a cell is at least 18 points wide and the text fits. Other cells use rounded integers. The selected detail retains one decimal. The window average is 60 times total blinks divided by total valid seconds in eligible minutes. Positive rates below 0.1 display as `<0.1` in averages and details. Zero displays as `0.0`.
- Reports weight rates by tracked time. Stats supports date ranges, hour/day/week/month grouping, drill-down, legacy history and CSV export.

The packaged app uses MediaPipe Tasks 0.10.33 through a native C bridge. It works offline without Python. If face tracking cannot initialize, Vision provides a fallback with different geometry and upper-body detection. An unavailable eye model leaves geometry-only decisions. Missing or uncertain segmentation stays unconfirmed. The three pinned model files and accompanying notices live in [Resources](Sources/DrylessMac/Resources/README.md).

The app includes the project license and repository-wide third-party inventory under `Contents/Resources/ProjectNotices`. The inventory also lists dependencies used only by the Windows build.

Before distribution, verify front and side gaze, a moving gaze, occlusion, glasses, tracking loss, camera switching between resolutions, sleep and lock on real hardware. Verify the menu bar, all sounds and a full break cycle as well.

## Build and test

Use the Apple Swift toolchain on macOS. From the repository root run

```bash
cd macos
swift build --product DrylessMac
swift run DrylessCoreChecks
```

Core checks use synthetic observations, timestamps, release metadata and temporary stores. They cover gaze transitions, timing gates, sound decisions, rolling and fixed-minute denominators, weighted history, migration, camera interruptions, offline policy and retention. The audio regression also checks that disabled and cleared minutes cannot return after saving resumes.

Run `bash script/check_audio.sh` to replay 1,321 observations at 20 Hz with reminders enabled and disabled in separate temporary profiles. The test sets each player’s volume to zero. Both runs must retain seven blinks in memory and on disk. Add `--bulk` to preload 86,400 history rows. The test exercises scheduling and persistence, not human blink accuracy or audible output.

Audio preparation and playback run outside the main actor. Cancelling a cue invalidates pending playback. History writes, report reads and CSV exports share a serial background queue. Normal shutdown drains pending writes. Hourly charts follow local midnight boundaries, including both occurrences of a repeated hour.

For the full camera pipeline use a packaged app. A plain SwiftPM build has no embedded Tasks library. Packaging extracts just the arm64 library from the pinned distribution. Set `DRYLESS_MEDIAPIPE_WHEEL` to a local copy of `mediapipe-0.10.33-py3-none-macosx_11_0_arm64.whl` to package offline. Otherwise the packaging step downloads it from PyPI. The script checks the wheel, library, model and license digests before signing. The C declarations and ONNX offsets are version-specific.

The 031D trial has a separate bundle identifier and a synthetic profile in a temporary directory. It ignores `DRYLESS_DATA_DIR`, removes the sample files on normal exit and excludes camera capture, permission requests and login item registration from the build. Set `DRYLESS_MEDIAPIPE_WHEEL` to the verified local wheel above. Run the following from `macos/` for an offline preview.

```bash
bash script/check_preview.sh
out="$(mktemp -d)"
DRYLESS_PREVIEW=1 DRYLESS_OUTPUT_DIR="$out" bash script/package_release.sh 0.3.1
app="$out/Dryless Preview 031D.app"
"$app/Contents/MacOS/DrylessMac" --verify-camera-free
bash script/archive_app.sh "$app" "$out/Dryless-0.3.1-Preview-031D-macOS-arm64.dmg"
```

The packaged check opens, closes and reopens its own SwiftUI window. Sleep and wake events are simulated inside the process. Open the app directly for interactive testing. The suite uses synthetic inputs, isolated stores and a mock release service. The standard app and `script/build_and_run.sh` use the regular profile and are outside this test.

For a standard build, use a new output directory and omit `DRYLESS_PREVIEW`. The script ad-hoc signs and verifies the bundle for the host architecture. It refuses to replace an existing app. To create a distribution image after the release commit has been confirmed, run `bash script/archive_app.sh "$out/Dryless.app" "$out/Dryless-0.3.1-macOS-arm64.dmg"` with the signed app. The script verifies the mounted read-only image and the Applications shortcut. It refuses to overwrite an existing image. Install by dragging Dryless into Applications after quitting any running copy. Settings and history live outside the bundle. Verify Developer ID signing, notarization and Gatekeeper separately before public distribution.

Use [GitHub Releases](https://github.com/yuejianli-z/Dryless/releases) for published disk images. Keep generated apps and disk images outside version control. The shared license files live at the repository root. Paths to Windows resources in the notices are relative to `windows/`.

## Offline evaluation

In the standard build, the model check accepts an optional second directory with matching Float32 `synthetic.bin` and `reference.bin` files for 256 normalized crops. It uses a portrait, a forced missing-face observation, black frames and synthetic timestamps. These checks do not measure blink accuracy.

Developers with an authorized local Eyeblink8 dataset can run the following optional benchmark with Python, NumPy and OpenCV. The driver uses the same AVI decoding and annotation rules as Windows commit `e248085`. It sends pixels and timestamps over a local pipe to the packaged detector. The camera and profile remain unopened. Each ID matches once between its start and 150 ms after its end. The optional Windows report must use the same clips and settings. Output must be a new file.

```bash
python3 script/eyeblink8.py "$DATASET" --app "$app" --output "$out/mac.json" --windows "$WINDOWS_REPORT"
```

## Version checks and demo

Standard versioned builds can check the [official latest release](https://api.github.com/repos/yuejianli-z/Dryless/releases/latest) at most once per 24 hours automatically even when the window is closed and the app continues in the menu bar. Settings lets you opt out or check manually. Offline mode, previews and demos disable both automatic and manual checks. The check requires a stable version tag, a matching project link and a nonempty, uploaded `Dryless-X.Y.Z-macOS-arm64.dmg` with the corresponding GitHub download URL before offering an update. It sends no camera input or history. Opening the release page is a user action. Dryless never downloads or installs an update.

For documentation, launch the preview executable with `--readme-demo`, `--readme-demo-language zh` or `en`, and `--readme-demo-image` followed by the path to the [credited portrait](../docs/readme-assets/README.md). Set `DRYLESS_DEMO_PAGE` to `monitor`, `stats` or `settings`. This mode uses a temporary history and a fixed overlay, disables camera acquisition and update checks, and keeps the portrait outside the app.

| Language | Monitor | Stats | Settings |
| --- | --- | --- | --- |
| 简体中文 | [监测](../docs/images/macos/monitor-zh.png) | [统计](../docs/images/macos/stats-zh.png) | [设置](../docs/images/macos/settings-zh.png) |
| English | [Monitor](../docs/images/macos/monitor-en.png) | [Stats](../docs/images/macos/stats-en.png) | [Settings](../docs/images/macos/settings-en.png) |
