# Dryless for macOS 0.3.0

Dryless uses SwiftUI, AVFoundation and Vision on macOS 14 or later. The window and menu bar share the camera, pause and sound controls. Choose English or Simplified Chinese and follow the system appearance or choose light or dark mode.

## Monitoring

- Camera input stays in memory. Hiding the preview keeps detection running. Pausing reminders keeps the numeric history running. Muting silences automatic cues. Stopping the camera ends tracking and remembers the user's choice.
- Vision checks the face first. Eye contours, local contrast, relative width, head pose and pupil position help reject unreliable readings and identify a side view. After sustained face loss, a low-frequency upper-body request can keep the break timer active. Only reliable eye readings count toward blink rates.
- Each eye has its own baseline. A very narrow initial opening needs a bilateral dip and recovery before counting. A blink counts on reopening. Auto can recheck two stable observations at a new angle within 250 ms. Manual gates require a minimum duration or 1–10 consecutive closed samples. A missing sample breaks the run.
- The reminder clock advances only between open observations at most 250 ms apart. Closure or lost tracking stops automatic audio. At 800 ms the whole closure is discarded. The closed-eyes label requires two continuous seconds of deep bilateral closure after confirmed opening.
- Three reminder stages default to 8 seconds, then 5-second intervals. The strongest stage repeats. Polite, Sharp, Ding and Blip each have three sounds. After 20 minutes of presence the break prompt takes priority for up to 30 seconds. Its single sound requires confirmed open eyes.
- Live rates cover the last 60 seconds. The rate and minute chart require 30 valid seconds. A recorded zero remains distinct from missing data. Reports weight rates by tracked time. Stats supports date ranges, hour/day/week/month grouping, drill-down, legacy history and CSV export.

The native Vision checks use different signals from the Windows models. Before distribution, verify front and side gaze, a moving gaze, occlusion, glasses, tracking loss, camera switching between resolutions, sleep and lock on real hardware. Verify the menu bar, all sounds and a full break cycle as well.

## Build and test

Use the Apple Swift toolchain on macOS. From the repository root run

```bash
cd macos
swift build --product DrylessMac
swift run DrylessCoreChecks
```

Core checks use synthetic observations, timestamps, release metadata and temporary stores. They cover gaze transitions, timing gates, sound decisions, rolling and fixed-minute denominators, weighted history, migration and settings.

For a separate preview, run the following from `macos/`.

```bash
out="$(mktemp -d)"
DRYLESS_PREVIEW=1 DRYLESS_OUTPUT_DIR="$out" bash script/package_release.sh 0.3.0
open "$out/Dryless Preview.app"
```

The preview has its own bundle identifier and stores settings and history in `~/Library/Application Support/Dryless Preview`. Leave `DRYLESS_DATA_DIR` unset or point it to an empty test directory. The standard app uses `~/Library/Application Support/Dryless`. The development helper `script/build_and_run.sh` stages and opens a standard local build.

For a standard build, use a new output directory and omit `DRYLESS_PREVIEW`. The script ad-hoc signs and verifies the bundle for the host architecture. It refuses to replace an existing app. The older checked-in app under `release/` is separate from the 0.3.0 source. Developer ID signing and notarization remain distribution steps.

## Version checks and demo

Standard versioned builds can check the [official latest release](https://api.github.com/repos/yuejianli-z/Dryless/releases/latest) at most once per 24 hours automatically while the app window is active. Settings lets you opt out or check manually. Previews check only on request. The check accepts stable version tags and matching project links. It sends no camera input or history. Opening the release page is a user action. Dryless never downloads or installs an update.

For documentation, launch the preview executable with `--readme-demo`, `--readme-demo-language zh` or `en`, and `--readme-demo-image` followed by the path to the [credited portrait](../docs/readme-assets/README.md). Set `DRYLESS_DEMO_PAGE` to `monitor`, `stats` or `settings`. This mode uses a temporary history and a fixed overlay, disables camera acquisition and update checks, and keeps the portrait outside the app.

| Language | Monitor | Stats | Settings |
| --- | --- | --- | --- |
| 简体中文 | [监测](../docs/images/macos/monitor-zh.png) | [统计](../docs/images/macos/stats-zh.png) | [设置](../docs/images/macos/settings-zh.png) |
| English | [Monitor](../docs/images/macos/monitor-en.png) | [Stats](../docs/images/macos/stats-en.png) | [Settings](../docs/images/macos/settings-en.png) |
