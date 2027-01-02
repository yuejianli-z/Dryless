"""Build and verify a per-user x64 MSI from Dryless-portable. Does not run it."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import uuid

if sys.platform != "win32":
    raise SystemExit("Run this builder on Windows.")
sys.dont_write_bytecode = True
from msi_database import Database

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from version import VERSION, PREVIEW
from startup import INSTALLED_LINK

OUTPUT = ROOT / "qa-output" / "installer"
PORTABLE = ROOT / "dist" / VERSION / "Dryless-portable"
SYSTEM = Path(os.environ["SystemRoot"]) / "System32"
REPO = "https://github.com/yuejianli-z/Dryless"
NAMESPACE = uuid.UUID("58ca3381-f652-42ec-9057-bce6906340be")


def identity(version):
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)(?:-preview\.(\d+))?", version)
    if not match:
        raise ValueError("Expected a stable x.y.z or x.y.z-preview.n version")
    major, minor, patch = map(int, match.groups()[:3])
    preview = match[4] is not None
    if preview:
        # MSI only compares three fields. Reserve 1000 preview builds per patch.
        build = int(match[4])
        if build >= 1000:
            raise ValueError("Preview ordinal must be below 1000")
        patch = patch * 1000 + build
    if major > 255 or minor > 255 or patch > 65535:
        raise ValueError("Outside Windows Installer version limits")
    return ("Dryless Preview" if preview else "Dryless"), f"{major}.{minor}.{patch}"


NAME, MSI_VERSION = identity(VERSION)


def guid(*parts):
    return "{" + str(uuid.uuid5(NAMESPACE, "/".join(parts))).upper() + "}"


UPGRADE_CODE = guid(NAME, "upgrade")
ICON = ROOT / "assets" / "icons" / "desktop-eye-sage.ico"
BUILD_NAME = f"Dryless-{VERSION}-Windows-x64"
# The * mark indicates a primary key. Lowercase fields allow NULL.
TABLES = {
    "Property": "*Property:S72 Value:L0",
    "Directory": "*Directory:S72 Directory_Parent:s72 DefaultDir:L255",
    "Component": "*Component:S72 ComponentId:s38 Directory_:S72 Attributes:I Condition:s255 KeyPath:s72",
    "Feature": "*Feature:S38 Feature_Parent:s38 Title:l64 Description:l255 Display:i Level:I Directory_:s72 Attributes:I",
    "FeatureComponents": "*Feature_:S38 *Component_:S72",
    "File": "*File:S72 Component_:S72 FileName:L255 FileSize:J Version:s72 Language:s20 Attributes:i Sequence:I",
    "Registry": "*Registry:S72 Root:I Key:L255 Name:l255 Value:l0 Component_:S72",
    "Shortcut": "*Shortcut:S72 Directory_:S72 Name:L128 Component_:S72 Target:S72 Arguments:s255 Description:l255 Hotkey:i Icon_:s72 IconIndex:i ShowCmd:i WkDir:s72 DisplayResourceDLL:s255 DisplayResourceId:i DescriptionResourceDLL:s255 DescriptionResourceId:i",
    "MsiShortcutProperty": "*MsiShortcutProperty:S72 Shortcut_:S72 PropertyKey:S255 PropVariantValue:L255",
    "Media": "*DiskId:I LastSequence:I DiskPrompt:l64 Cabinet:s255 VolumeLabel:s32 Source:s72",
    "Upgrade": "*UpgradeCode:S38 *VersionMin:s20 *VersionMax:s20 *Language:s255 *Attributes:J Remove:s255 ActionProperty:S72",
    "LaunchCondition": "*Condition:S255 Description:L255",
    "InstallExecuteSequence": "*Action:S72 Condition:s255 Sequence:i",
    "InstallUISequence": "*Action:S72 Condition:s255 Sequence:i",
    "CustomAction": "*Action:S72 Type:I Source:s72 Target:s255",
    "RemoveFile": "*FileKey:S72 Component_:S72 FileName:l255 DirProperty:S72 InstallMode:I",
    "Icon": "*Name:S72 Data:V",
}
# A type 51 action only sets an internal MSI property. No scripts or executables.
LOGIN_ACTION = ("SetLoginCleanupFolder", 51, "LoginCleanupFolder", "[StartupFolder]")
LOGIN_CONDITION = 'REMOVE="ALL" AND NOT UPGRADINGPRODUCTCODE'
LOGIN_FILE = "DL58CA33.lnk|" + INSTALLED_LINK
PREPARE = [
    ("FindRelatedProducts", 25), ("LaunchConditions", 100),
    ("CostInitialize", 800), ("FileCost", 900), ("CostFinalize", 1000)
]
EXECUTE = [
    ("InstallValidate", 1400), ("InstallInitialize", 1500),
    ("RemoveExistingProducts", 1501), ("ProcessComponents", 1600),
    ("UnpublishFeatures", 1800), ("RemoveRegistryValues", 2600),
    ("RemoveShortcuts", 3200), ("RemoveFiles", 3500), ("RemoveFolders", 3600),
    ("CreateFolders", 3700), ("InstallFiles", 4000), ("CreateShortcuts", 4500),
    ("WriteRegistryValues", 5000), ("RegisterUser", 6000), ("RegisterProduct", 6100),
    ("PublishFeatures", 6300), ("PublishProduct", 6400), ("InstallFinalize", 6600),
]


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def inventory():
    build = json.loads((PORTABLE.parent / "build-info.json").read_text(encoding="utf-8"))
    if build["version"] != VERSION or {p.name for p in PORTABLE.iterdir()} != {"Dryless.exe", "_internal"}:
        raise ValueError(f"Rebuild dist/{VERSION} with build.py before packaging")
    for p in [PORTABLE, *PORTABLE.rglob("*")]:
        if p.lstat().st_file_attributes & 0x400:  # FILE_ATTRIBUTE_REPARSE_POINT
            raise ValueError(f"Link in portable package: {p.name}")
    output = {}
    names = set()
    for source in sorted(p for p in PORTABLE.rglob("*") if p.is_file()):
        rel = source.relative_to(PORTABLE)
        if not re.fullmatch(r"[a-zA-Z0-9._/+-]+", rel.as_posix()) or rel.as_posix().casefold() in names:
            raise ValueError(f"Unsupported or duplicate cabinet name: {rel}")
        names.add(rel.as_posix().casefold())
        output[f"F{len(output) + 1:05}"] = (rel, digest(source), source.stat().st_size)
    if len(output) > 32000 or sum(row[2] for row in output.values()) >= 2**31:
        raise ValueError("Payload exceeds single-CAB limits")
    for path in ["Dryless.exe", "_internal/face_landmarker.task", "_internal/release-assets.json"]:
        if path.casefold() not in names:
            raise ValueError(f"Missing portable asset: {path}")
    return output


def cabinet(files, work):
    spec = [
        ".OPTION EXPLICIT", ".Set Cabinet=ON", ".Set Compress=ON",
        ".Set CompressionType=LZX", ".Set CompressionMemory=17",
        ".Set CabinetNameTemplate=Dryless.cab", ".Set DiskDirectoryTemplate=.",
        ".Set MaxDiskSize=0", ".Set MaxCabinetSize=0", ".Set FolderSizeThreshold=0",
        ".Set InfFileName=layout.inf", ".Set RptFileName=layout.rpt"
    ]
    for token, (name, _, _) in files.items():
        source = os.path.relpath(PORTABLE / name, work)
        spec.append(f'"{source}" {token}')
    (work / "layout.ddf").write_text("\n".join(spec) + "\n", encoding="ascii")
    run_tool("makecab.exe", ["/V1", "/F", "layout.ddf"], work)
    return work / "Dryless.cab"


def run_tool(exe, args, work):
    env = dict(os.environ, TMP=str(work), TEMP=str(work))
    result = subprocess.run([str(SYSTEM / exe), *args], cwd=work, env=env, capture_output=True)
    if result.returncode:
        details = (result.stdout + result.stderr).decode("mbcs", errors="replace")[-1600:]
        raise RuntimeError(f"{exe} returned {result.returncode}. {details}")


def schema(db):
    cols = {"_Streams": ["Name", "Data"]}
    for table, fields in TABLES.items():
        columns = []
        keys = []
        for field in fields.split():
            name, code = field.split(":")
            if name.startswith("*"):
                name = name[1:]
                keys.append(name)
            kind = code[0].upper()
            sql = {"S": "CHAR", "L": "CHAR", "I": "SHORT", "J": "LONG", "V": "OBJECT"}[kind]
            if code[1:]:
                sql += f"({code[1:]})"
            if code.isupper():
                sql += " NOT NULL"
            if kind == "L":
                sql += " LOCALIZABLE"
            columns.append((name, sql))
        db.create_table(table, columns, keys)
        cols[table] = [key for key, _ in columns]

    def add(table, *row):
        db.insert(table, cols[table], row)

    return add


def msi_name(name, prefix, n):
    if re.fullmatch(r"[A-Za-z0-9_]{1,8}(?:\.[A-Za-z0-9_]{1,3})?", name):
        return name
    suffix = Path(name).suffix[1:4]
    short = f"{prefix}{n:06d}" + (("." + suffix) if suffix.isalnum() else "")
    return f"{short}|{name}"


def create_package(path, cab, files):
    signature = hashlib.sha256()
    for rel, sha, _ in files.values():
        signature.update(f"{rel.as_posix()} {sha}\n".encode("utf-8"))
    product_code = guid(NAME, VERSION, signature.hexdigest())
    with Database(path, create=True) as db:
        # Compressed payload, long names, no elevation, x64, Windows Installer 5.
        db.summary({2: "Installation Database", 3: NAME, 4: "Dryless", 5: "Installer",
                    7: "x64;1033", 9: "{" + str(uuid.uuid4()).upper() + "}",
                    14: 500, 15: 10, 18: "Dryless MSI Builder", 19: 2})
        add = schema(db)
        properties = {
            "ProductName": NAME, "ProductVersion": MSI_VERSION, "ProductLanguage": "1033",
            "Manufacturer": "Dryless", "ProductCode": product_code, "UpgradeCode": UPGRADE_CODE,
            "ARPPRODUCTICON": "Dryless.ico", "ARPURLINFOABOUT": REPO, "ARPHELPLINK": REPO + "/issues",
            "LIMITUI": "1", "ARPNOMODIFY": "1", "INSTALLLEVEL": "1",
            "SecureCustomProperties": "OLDERDRYLESS;NEWERDRYLESS",
        }
        for prop, value in properties.items():
            add("Property", prop, value)
        # Same-version rebuilds with a changed payload replace the older product too.
        add("Upgrade", UPGRADE_CODE, None, MSI_VERSION, None, 512, None, "OLDERDRYLESS")
        add("Upgrade", UPGRADE_CODE, MSI_VERSION, None, None, 2, None, "NEWERDRYLESS")
        add("LaunchCondition", "Installed OR NOT NEWERDRYLESS", f"A newer version of {NAME} is already installed.")
        add("LaunchCondition", "Installed OR NOT ALLUSERS", "Dryless installs for the current user only.")
        for action, seq in PREPARE + EXECUTE:
            add("InstallExecuteSequence", action, None, seq)
        for action, seq in PREPARE + [("ExecuteAction", 1300)]:
            add("InstallUISequence", action, None, seq)
        add("Feature", "Main", None, NAME, None, 1, 1, None, 0)
        for folder in ("LocalAppDataFolder", "ProgramMenuFolder", "DesktopFolder"):
            add("Directory", folder, "TARGETDIR", ".")
        if not PREVIEW:
            add("Directory", "StartupFolder", "TARGETDIR", ".")
            add("CustomAction", *LOGIN_ACTION)
            add("InstallExecuteSequence", LOGIN_ACTION[0], LOGIN_CONDITION, 1450)
        add("Directory", "TARGETDIR", None, "SourceDir")
        add("Directory", "Programs", "LocalAppDataFolder", "Programs")
        add("Directory", "AppFolder", "Programs", msi_name(NAME, "D", 0))
        dirs = {Path("."): "AppFolder"}
        parents = {parent for rel, _, _ in files.values() for parent in rel.parents if parent != Path(".")}
        for i, parent in enumerate(sorted(parents), 1):
            code = f"D{i:05d}"
            dirs[parent] = code
            add("Directory", code, dirs[parent.parent], msi_name(parent.name, "D", i))
        # Registry key paths are HKCU only, as required for per-user components.
        # Empty-folder removal has a NULL filename and cannot erase user files.
        for rel, code in dirs.items():
            component, key = "C" + code, "R" + code
            tag = guid(NAME, "folder", rel.as_posix().casefold())
            add("Component", component, tag, code, 260, None, key)
            add("FeatureComponents", "Main", component)
            add("Registry", key, 1, "Software\\Dryless\\" + NAME + "\\Components",
                tag, MSI_VERSION, component)
            add("RemoveFile", "Empty" + code, component, None, code, 2)
        if not PREVIEW:
            # No startup file is installed. Only clean the opt-in installed
            # shortcut on uninstall, preserving it during a major upgrade.
            add("RemoveFile", "LoginShortcut", "CAppFolder", LOGIN_FILE, "LoginCleanupFolder", 2)
        for seq, (token, (rel, _, size)) in enumerate(files.items(), 1):
            add("File", token, "C" + dirs[rel.parent], msi_name(rel.name, "F", seq),
                size, None, None, 16384, seq)
        launcher = next(token for token, (rel, _, _) in files.items() if rel == Path("Dryless.exe"))
        add("Icon", "Dryless.ico", ICON)
        for key, folder in (("Menu", "ProgramMenuFolder"), ("Desktop", "DesktopFolder")):
            add("Shortcut", key, folder, msi_name(NAME, "L", 1), "CAppFolder",
                "[#" + launcher + "]", None, NAME, None, None, None, 1, "AppFolder", None, None, None, None)
            add("MsiShortcutProperty", "Id" + key, key, "System.AppUserModel.ID",
                "dryless.preview" if NAME == "Dryless Preview" else "dryless.desktop")
        add("Media", 1, len(files), None, "#Dryless.cab", None, None)
        add("_Streams", "Dryless.cab", cab)
    return properties


def verify(path, work, files, expected):
    with Database(path) as db:
        if dict(db.rows("SELECT * FROM `Property`")) != expected:
            raise RuntimeError("Stored product identity does not match")
        if set(db.rows("SELECT * FROM `Upgrade`")) != {
            (UPGRADE_CODE, "", MSI_VERSION, "", "512", "", "OLDERDRYLESS"),
            (UPGRADE_CODE, MSI_VERSION, "", "", "2", "", "NEWERDRYLESS"),
        }:
            raise RuntimeError("Missing upgrade safeguards")
        actions = set(db.rows("SELECT * FROM `InstallExecuteSequence`"))
        allowed = {(name, "", str(seq)) for name, seq in PREPARE + EXECUTE}
        if not PREVIEW:
            allowed.add((LOGIN_ACTION[0], LOGIN_CONDITION, "1450"))
        if actions != allowed:
            raise RuntimeError("Unexpected installation actions")
        custom = db.rows("SELECT * FROM `CustomAction`")
        if custom != ([] if PREVIEW else [tuple(map(str, LOGIN_ACTION))]):
            raise RuntimeError("Unexpected custom action")
        checks = {row[0] for row in db.rows("SELECT * FROM `LaunchCondition`")}
        if checks != {"Installed OR NOT ALLUSERS", "Installed OR NOT NEWERDRYLESS"}:
            raise RuntimeError("Missing install restrictions")
        if any(row[1] != "1" for row in db.rows("SELECT * FROM `Registry`")):
            raise RuntimeError("Unexpected registry scope")
        launcher = next(token for token, row in files.items() if row[0] == Path("Dryless.exe"))
        shortcuts = db.rows("SELECT * FROM `Shortcut`")
        if (len(shortcuts) != 2 or {row[1] for row in shortcuts} != {"DesktopFolder", "ProgramMenuFolder"}
                or any(row[4] != "[#" + launcher + "]" or row[2].split("|")[-1] != NAME for row in shortcuts)):
            raise RuntimeError("Missing or invalid launch links")
        cleanup = db.rows("SELECT * FROM `RemoveFile`")
        login = [row for row in cleanup if row[0] == "LoginShortcut"]
        expected_login = [] if PREVIEW else [("LoginShortcut", "CAppFolder", LOGIN_FILE,
                                              "LoginCleanupFolder", "2")]
        if login != expected_login:
            raise RuntimeError("Invalid login shortcut cleanup")
        for key, _, filename, directory, mode in cleanup:
            if key == "LoginShortcut":
                continue
            if filename or mode != "2" or directory in ("StartupFolder", "LoginCleanupFolder"):
                raise RuntimeError("Unsafe cleanup action")
        dirs = {code: (parent, name.split("|")[-1]) for code, parent, name in db.rows("SELECT * FROM `Directory`")}
        if dirs["AppFolder"] != ("Programs", NAME) or dirs["Programs"] != ("LocalAppDataFolder", "Programs"):
            raise RuntimeError("Unexpected destination")
        components = dict(db.rows("SELECT `Component`, `Directory_` FROM `Component`"))
        rows = db.rows("SELECT * FROM `File`")
        if len(rows) != len(files):
            raise RuntimeError("Wrong number of files")
        for token, comp, name, nbytes, _, _, _, seq in rows:
            code = components[comp]
            rel = Path(name.split("|")[-1])
            while code != "AppFolder":
                code, name = dirs[code]
                rel = Path(name) / rel
            if rel != files[token][0] or int(nbytes) != files[token][2] or token != f"F{int(seq):05}":
                raise RuntimeError(f"Bad file mapping for {token}")
        db.extract_cab(work / "check.cab")
    check_dir = work / "expanded"
    check_dir.mkdir()
    run_tool("expand.exe", ["check.cab", "-F:*", "expanded"], work)
    if {f.name.casefold() for f in check_dir.iterdir()} != {key.casefold() for key in files}:
        raise RuntimeError("Unexpected files inside MSI cabinet")
    for token, (rel, sha, size) in files.items():
        if digest(check_dir / token) != sha or digest(PORTABLE / rel) != sha:
            raise RuntimeError(f"SHA-256 verification failed: {rel}")


def main():
    files = inventory()
    print(f"Packaging {NAME} {VERSION}, {len(files)} files", flush=True)
    OUTPUT.mkdir(exist_ok=True, parents=True)
    target = OUTPUT / (BUILD_NAME + ".msi")
    with tempfile.TemporaryDirectory(prefix="work-", dir=OUTPUT) as folder:
        work = Path(folder)
        cab = cabinet(files, work)
        temp = work / target.name
        props = create_package(temp, cab, files)
        verify(temp, work, files, props)
        temp.replace(target)
    report = {"version": VERSION, "product": NAME, "msi_version": MSI_VERSION,
              "product_code": props["ProductCode"], "upgrade_code": UPGRADE_CODE,
              "files_verified": len(files), "bytes": target.stat().st_size,
              "sha256": digest(target), "installation_tested": False}
    target.with_suffix(".json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(target, json.dumps(report, indent=2), sep="\n")


if __name__ == "__main__":
    main()
