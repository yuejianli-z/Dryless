# Dryless for Windows

Use Windows 10 or 11 and 64-bit Python 3.14. From the repository root, set up the Windows project in PowerShell.

```powershell
cd windows
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-windows.lock
.\.venv\Scripts\python -m unittest discover -s tests -v
```

Run `.\.venv\Scripts\python main.py` for the interactive app. To check the UI without opening the camera or reading your history, run `.\.venv\Scripts\python tools/qa_visual_windows.py`. It uses the [public test portrait](../docs/readme-assets/README.md) and writes reports under `qa-output/visual/`.

## Startup and privacy

In Settings, open **Startup & privacy**. Sign-in launch is opt-in. The packaged app asks once, after a visible successful detection. The MSI and standalone EXE share one sign-in choice. The switch reads the current user's Dryless Startup shortcut. Task Manager and group policy may still block it. If you move a standalone copy, re-enable sign-in launch from its new location.

- A login launch defaults to the tray. A manual launch shows the window. Closing the window keeps monitoring in the tray unless you turn that off. Quit from the tray to exit.
- Choose whether the camera remembers its last state, stays off, or starts automatically. A fresh profile starts with the camera off. Locking releases it by default. Sleep and user switches always suspend capture. Resume applies only to previously active monitoring.
- Disabling history keeps live detection and reminders running. Existing records follow the selected retention period. Forever is the default. The 30 and 90 day options include today. Shortening retention and clearing data require confirmation and include migration backups in this profile. Exported CSV files and separate profiles are untouched.
- Offline mode blocks the app's GitHub checks and external links. It preserves the daily update preference. It cannot recall a request sent before the switch changed.

Run `python tools/qa_privacy.py` to exercise the settings with an isolated test profile, simulated sign-in, a local HTTP test double and no camera. These checks cover the application's own requests. They do not monitor native libraries or replace a Windows network audit.

## Build and verify

Run the following in the same `windows/` directory. Keep the repository-level license files in place.

```powershell
.\.venv\Scripts\python build.py
.\.venv\Scripts\python -B tools/installer/build_msi.py
```

The build produces a single-file `Dryless.exe`, a complete `Dryless-portable/` directory and `build-info.json` under `dist/<version>/`. Run `Dryless.exe --self-test report.json` to check the standalone build without a camera. The [installer builder](tools/installer/INSTALLER.md) creates the MSI and its verification report in `qa-output/installer/`.

See [shared behavior](../docs/FEATURE_PARITY.md) and the [Windows build workflow](../.github/workflows/windows-build.yml) for regression checks. Keep local data, build outputs and test reports out of Git.
