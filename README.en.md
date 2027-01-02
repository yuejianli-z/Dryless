# Dryless

[简体中文](README.md) · English

**Blink reminders and short breaks for Windows and macOS.**

Dryless uses your camera to track blinks on your device. It reminds you to blink when you keep your eyes open for too long and suggests a short break after 20 minutes at your desk.

**[Download the latest release](https://github.com/yuejianli-z/Dryless/releases/latest)** · Choose the **MSI** for Windows or the **DMG** for an Apple silicon Mac. You need only one file. No Python installation or source archive is required.

| System | Download | Install or update |
| --- | --- | --- |
| Windows 10 or 11, x64 | **Installer** [.msi](https://github.com/yuejianli-z/Dryless/releases/download/v0.3.1/Dryless-0.3.1-Windows-x64.msi) | Quit Dryless in the system tray, then run the installer. |
| macOS 14 or later, Apple silicon | **Disk image** [.dmg](https://github.com/yuejianli-z/Dryless/releases/download/v0.3.1/Dryless-0.3.1-macOS-arm64.dmg) | Quit Dryless, open the DMG and drag the app into Applications. |
| Windows 10 or 11, x64 | Portable app [.exe](https://github.com/yuejianli-z/Dryless/releases/download/v0.3.1/Dryless-0.3.1-Windows-x64.exe) | Download and run the app directly. |

Windows files are unsigned and may trigger a warning. The Mac app has an ad hoc signature and has not been notarized. Gatekeeper may block it.

**Privacy** · No account is required. Dryless processes camera frames in memory on your device and does not save or upload photos or video. Update checks contact GitHub for version information. You can turn them off in Settings or enable offline mode to disable both checks and external links.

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

### Startup and privacy

- **Start at login** is off by default. In **Settings**, choose whether to start in
  the background at login and whether closing the window keeps Dryless running. Reopen
  it from the Windows notification area or the macOS menu bar.
- Have the camera start on, start off, or remember your last choice. Choose
  whether to release it when you lock the screen and resume when you return.
- Stable builds offer manual and automatic update checks. A prompt appears only when a matching download is available. You decide when to download and install it. Monitoring and local history still work offline.
- Turn off history to stop saving new records. Keep existing records indefinitely
  or for 90 or 30 days. Export a CSV before shortening the retention period or
  clearing history if you need a copy.

### Read the rhythm chart

**Monitor** and **Stats** share one row of bars for the current session.
Choose 15, 30 or 60 minutes on either page, or let Auto expand the window.
The date range and grouping of the history chart stay independent.

Each bar represents one completed minute. Its height and coloured tip show
the blink rate. Rates above 20 blinks/min share the last colour. Select a
bar to see the time, rate, blink count and tracked seconds.

A hollow circle means less than 30 seconds of usable tracking or no record.
A **0** means enough tracking time with no blinks recorded. The average
divides total blinks by tracked time across qualifying minutes.

### Windows controls

- Use the left and right arrow keys to inspect individual minutes.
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

These three screenshots show macOS 0.3.0. The minute chart and settings layout changed in 0.3.1.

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

The monitor previews use **“Woman looking at the camera”** by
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
