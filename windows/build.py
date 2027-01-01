"""Build a versioned Windows portable EXE without deleting previous builds."""
import json
import os
from pathlib import Path
import platform
import subprocess
import shutil
import sys
from importlib import metadata
from version import VERSION

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent

def main():
    if sys.platform != "win32":
        raise SystemExit("This builder targets Windows. See macos/README.md for macOS.")
    # Resolve Git before PATH isolation. Source ZIPs carry SOURCE_COMMIT instead.
    git = shutil.which("git")
    if git and (REPO / ".git").exists():
        revision = subprocess.run([git, "-c", "safe.directory=" + str(REPO),
            "rev-parse", "HEAD"], cwd=REPO, capture_output=True, text=True, check=True).stdout.strip()
    elif (REPO / "SOURCE_COMMIT").is_file():
        revision = (REPO / "SOURCE_COMMIT").read_text().strip()
    else:
        revision = os.environ.get("GITHUB_SHA", "unversioned-source")
    # Prevent DLLs from unrelated installed software from entering the package.
    windows = Path(os.environ["SystemRoot"])
    os.environ["PYINSTALLER_CONFIG_DIR"] = str(ROOT / "build" / VERSION / "cache")
    os.environ["PATH"] = os.pathsep.join(map(str, (
        Path(sys.prefix) / "Scripts", Path(sys.base_prefix),
        Path(sys.base_prefix) / "DLLs", windows / "System32", windows)))
    out = ROOT / "dist" / VERSION
    work = ROOT / "build" / VERSION
    out.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    spec = work / "Dryless.spec"
    shutil.copyfile(ROOT / "tools" / "windows.spec.in", spec)
    args = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
            "--distpath", str(out), "--workpath", str(work / "pyinstaller"), str(spec)]
    subprocess.run(args, cwd=ROOT, check=True)
    portable = out / "Dryless-portable"
    (portable / "Dryless-loader.exe").rename(portable / "Dryless.exe")
    info = {"version": VERSION, "platform": platform.platform(), "python": sys.version,
            "revision": revision, "packages": {d.metadata["Name"]: d.version for d in metadata.distributions()}}
    (out / "build-info.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    print(str(out / "Dryless.exe"))

if __name__ == "__main__":
    main()
