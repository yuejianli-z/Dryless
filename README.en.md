# Dryless

[简体中文](README.md) · English

**Blink more, dry less.**

Dryless uses your computer’s camera to track blinks on your device. It reminds you to blink when your eyes stay open too long and suggests a short break after 20 minutes at your desk. Review your blink history or export it to CSV.

## Download and install

Choose one file for your computer. You can skip the source archives. Neither app requires Python.

| System | Download 0.3.0 | Install or upgrade |
| --- | --- | --- |
| Windows 10 / 11, x64 | **[Windows installer (MSI)](https://github.com/yuejianli-z/Dryless/releases/download/v0.3.0/Dryless-0.3.0-Windows-x64.msi)** | Quit Dryless from the system tray, then run the installer. |
| macOS 14 or later, Apple silicon | **[Mac disk image (DMG)](https://github.com/yuejianli-z/Dryless/releases/download/v0.3.0/Dryless-0.3.0-macOS-arm64.dmg)** | Quit Dryless, open the disk image and drag the app into Applications. |
| Windows 10 / 11, x64 | [Portable Windows app (EXE)](https://github.com/yuejianli-z/Dryless/releases/download/v0.3.0/Dryless-0.3.0-Windows-x64.exe) | Download and run the file directly. |

[Latest release and notes](https://github.com/yuejianli-z/Dryless/releases/latest) · [0.3.0 checksums (SHA-256)](https://github.com/yuejianli-z/Dryless/releases/download/v0.3.0/SHA256SUMS.txt)

**Installation**　Windows may warn about the unsigned files. The Mac app has an ad hoc signature and has not been notarized by Apple. Gatekeeper blocked it in testing.

**Updates**　If you use 0.2.0, upgrade manually once. Then use Settings to check for updates, turn off automatic checks or skip a version. Dryless offers an update only when a new stable release has a matching package for your platform.

**Privacy**　No account is required. Dryless processes camera frames in memory on your device. It never saves or uploads photos, video or facial templates. Your settings and minute-by-minute blink history stay on your computer. Update checks contact GitHub for version information. See [security and privacy](.github/SECURITY.md).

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

Each platform shows Monitor, Stats and Settings with example data.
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

## Source and development

Both apps live on `main`. Choose the build guide for your platform.

| Directory | Contents |
| --- | --- |
| [windows/](windows/README.md) | Python, PyQt6, local models, tests and Windows packaging tools |
| [macos/](macos/README.md) | SwiftUI, local models, native checks and disk image packaging |
| [docs/](docs/FEATURE_PARITY.md) | Shared behavior, test scenarios and screenshots |

See the [contribution guide](.github/CONTRIBUTING.md) and [security policy](.github/SECURITY.md).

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
