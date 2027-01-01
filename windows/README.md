# Dryless for Windows

Use Windows 10 or 11 and 64-bit Python 3.14. From the repository root, set up the Windows project in PowerShell.

```powershell
cd windows
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-windows.lock
.\.venv\Scripts\python -m unittest discover -s tests -v
```

Run `.\.venv\Scripts\python main.py` for the interactive app. To check the UI without opening the camera or reading your history, run `.\.venv\Scripts\python tools/qa_visual_windows.py`. It uses the [public test portrait](../docs/readme-assets/README.md) and writes reports under `qa-output/visual/`.

## Build and verify

Run the following in the same `windows/` directory. Keep the repository-level license files in place.

```powershell
.\.venv\Scripts\python build.py
.\.venv\Scripts\python -B tools/installer/build_msi.py
```

The build produces a single-file `Dryless.exe`, a complete `Dryless-portable/` directory and `build-info.json` under `dist/<version>/`. Run `Dryless.exe --self-test report.json` to check the standalone build without a camera. The [installer builder](tools/installer/INSTALLER.md) creates the MSI and its verification report in `qa-output/installer/`.

See [shared behavior](../docs/FEATURE_PARITY.md) and the [Windows build workflow](../.github/workflows/windows-build.yml) for regression checks. Keep local data, build outputs and test reports out of Git.
