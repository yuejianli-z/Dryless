# Dryless v0.3.0

English · [简体中文](README.zh-CN.md)

**Blink more, dry less.**

Dryless uses your computer’s camera to track blinks while you work. If you
go too long without blinking, you’ll see a gentle reminder. After 20 minutes
at your desk, Dryless suggests a short break. Review your blink rhythm over
time or export your records to CSV.

**Privacy.** Dryless processes camera frames in memory on your device. It never
saves or uploads photos, video, or facial templates. Your settings and
minute-by-minute blink data stay on your computer. No account is required.

## Download and run

**v0.3.0** is available as [source code](#build-from-source) for Windows and
macOS. The latest published version is **v0.2.0**.

- **Windows 10 or 11 (x64)** — Download `Dryless-0.2.0-windows.exe` from
  [GitHub Releases](https://github.com/yuejianli-z/Dryless/releases/latest).
  Quit any running copy of Dryless from the system tray, then run the downloaded file.
- **macOS 14 or later (Apple silicon)** — Download or clone this repository on
  your Mac, then open [`macos/release/Dryless.app`](macos/release/Dryless.app)
  in Finder. Keep the app bundle intact. This copy is **v0.2.0**.

## Updates

If you use v0.2.0, install v0.3.0 manually once it is published. Starting with
v0.3.0, standard builds check GitHub automatically at most once every 24 hours.
In **Settings → Software updates** (under **General** on Windows), you can
turn off automatic checks, check manually or skip a version.

Dryless offers an update only when GitHub lists a matching package for your
platform. You choose when to open the release page and download it.

## Get started

1. Open **Monitor** and turn on the camera. Allow camera access if prompted.
   Face the camera with your eyes naturally open while Dryless calibrates.
2. Check your open-eye timer and your current blink rate. The rate
   appears once Dryless has tracked your eyes for at least 30 seconds in the
   past minute. A gap in the chart means there wasn’t enough data. A zero means
   Dryless tracked your eyes and counted no blinks.
3. In **Settings**, adjust the first reminder and the repeat interval. By
   default, reminders start after 8 seconds with your eyes open and grow stronger
   every 5 seconds. The third level repeats until you blink or monitoring
   resets. Preview all three levels with Polite, Sharp, Ding, or Blip.
4. In **Stats**, choose a date range and group records by hour, day, week, or
   month. The average is the total number of blinks divided by tracked minutes.
   When clocks turn back, UTC offsets distinguish the repeated hour. Once the
   selected range has loaded, use **Export CSV** to save its records.

After 20 minutes of continuous presence, a short break prompt takes priority
over blink reminders. Tracking continues during the prompt.

### Camera and reminder controls

| Action | What happens |
| --- | --- |
| Hide the preview | The camera keeps running and Dryless keeps counting blinks. |
| Mute sounds | Visual reminders stay on. |
| Pause reminders | Both sound and visual reminders pause. Blink tracking continues. |
| Stop the camera | Dryless releases the camera and ends the session. |

Use the Windows notification area or the macOS menu bar to reopen Dryless,
control the camera and reminders, or quit. Dryless remembers your camera
choice the next time you open the app. Both apps support English and
Simplified Chinese.

### Windows controls

- **Monitor** can show the last 15, 30, or 60 minutes, or choose the window
  automatically. Each cell represents one minute. Use the left and right
  arrow keys on the chart to inspect individual minutes.
- The timer pauses when you close your eyes or tracking briefly drops out.
  A confirmed blink, a longer rest or an extended tracking loss starts a new
  interval. Time spent resting with your eyes closed or out of view is
  excluded from your blink rate. Reopening after a rest adds no blink.
- If you glance toward the edge of the screen, **Side-view monitoring**
  means Dryless can still track your eyes. When it detects someone at the
  desk but cannot see their face, only the break timer keeps running.
- In **Stats**, higher bubbles indicate faster blink rates. Larger bubbles
  mean more tracked time. Select a bubble to explore a shorter period.
  Hollow dots mark missing data. The dashed line shows your average for the
  selected range.
- In **Settings → General**, choose System, Light, or Warm gray. If Dryless
  counts brief squints as blinks, open **Advanced detection** to set a minimum
  closure time or require 1–10 consecutive closed-eye samples. Try **Auto**
  first if Dryless misses blinks when you look to the side. You can also
  check for updates in **General**.

## Screenshots

The monitor previews use a [licensed portrait](#documentation-artwork-credit).
They contain no private camera footage.

### Windows

#### Monitor

<img src="docs/images/windows/monitor-en.png" alt="Dryless Windows Monitor" width="100%">

#### Stats

<img src="docs/images/windows/stats-en.png" alt="Dryless Windows Stats" width="100%">

#### Settings

<img src="docs/images/windows/settings-en.png" alt="Dryless Windows Settings" width="100%">

### macOS

#### Monitor

<img src="docs/images/macos/monitor-en.png" alt="Dryless macOS Monitor" width="100%">

#### Stats

<img src="docs/images/macos/stats-en.png" alt="Dryless macOS Stats" width="100%">

#### Settings

<img src="docs/images/macos/settings-en.png" alt="Dryless macOS Settings" width="100%">

## Build from source

### Windows

The [Windows app](main.py) uses Python, PyQt6, and MediaPipe. Run these
commands from the repository root with Python 3.14 x64.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-windows.lock
.venv\Scripts\python -m unittest discover -s tests -v
.venv\Scripts\python main.py
.venv\Scripts\python build.py
.venv\Scripts\python -B tools/installer/build_msi.py
```

The build writes a standalone `Dryless.exe` and a `Dryless-portable` folder
under `dist/<version>/`. Keep the folder together when using the portable build.
The [installer builder](tools/installer/INSTALLER.md) writes the MSI to `qa-output/installer/`.

### macOS

The [Mac app](macos/README.md) uses SwiftUI, AVFoundation, and MediaPipe,
with Vision as a fallback. On an Apple silicon Mac running macOS 14 or later
with a compatible Swift toolchain, run these commands from the repository root.

```bash
cd macos
swift build --product DrylessMac
swift run DrylessCoreChecks
./script/build_and_run.sh
```

The development app is staged at `macos/dist/Dryless.app`. See the
[macOS build and packaging instructions](macos/README.md#build-and-test)
to package v0.3.0 in a separate directory.

## Documentation artwork credit

The README monitor previews use **“Woman looking at the camera”** by
[Marek Pospisil](https://unsplash.com/photos/woman-looking-at-the-camera--wTtFwEfvZo),
licensed under the [Unsplash License](https://unsplash.com/license). The
source image and usage boundary are recorded in
[docs/readme-assets/README.md](docs/readme-assets/README.md).

## License and notices

Dryless-owned source is released under the [MIT License](LICENSE). Third-party
components keep their own terms. In particular, the packaged Windows PyQt6
application includes GPLv3 components. Read
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and bundled notices before
redistributing a package.

## Contributing

Keep the product contract aligned across platforms without forcing identical
pixel layouts. Do not add camera captures, personal data, generated history,
or README artwork to either runtime target. Read
[docs/FEATURE_PARITY.md](docs/FEATURE_PARITY.md) before changing shared behavior.
