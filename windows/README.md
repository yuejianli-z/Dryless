# Dryless · Windows 开发指南 / Windows development guide

[开发环境 / Setup](#setup) · [离线测试 / Offline checks](#checks) · [启动与隐私 / Startup and privacy](#privacy) · [打包 / Packaging](#packaging)

只想安装？请从 [GitHub 正式版](https://github.com/yuejianli-z/Dryless/releases/latest) 下载 Windows x64 的 MSI 安装程序或免安装 EXE。两者都不需要单独安装 Python。

For everyday use, download the Windows x64 MSI installer or portable EXE from the [latest release](https://github.com/yuejianli-z/Dryless/releases/latest). Neither requires a separate Python installation.

<a id="setup"></a>

## 开发环境 / Setup

请使用 Windows 10 或 11 和 64 位 Python 3.14。在仓库根目录打开 PowerShell，依次创建虚拟环境、安装固定版本的依赖并运行单元测试。后续命令都在 `windows/` 目录执行。

Use Windows 10 or 11 with 64-bit Python 3.14. Open PowerShell at the repository root to create a virtual environment, install the pinned dependencies and run the unit tests. Stay in `windows/` for all subsequent commands.

```powershell
Set-Location windows
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-windows.lock
.\.venv\Scripts\python -m unittest discover -s tests -v
```

启动交互应用会使用日常配置。如需隔离测试，请跳到下一节。

The interactive app uses your regular profile. For isolated testing, skip to the next section.

```powershell
.\.venv\Scripts\python main.py
```

<a id="checks"></a>

## 离线测试 / Offline checks

```powershell
.\.venv\Scripts\python tools/qa_visual_windows.py
.\.venv\Scripts\python tools/qa_privacy.py
```

界面测试只用[授权示例人像](../docs/readme-assets/README.md)，不打开摄像头或读取个人历史。报告保存在 `qa-output/visual/`。隐私测试使用独立配置、模拟登录和本地 HTTP 测试服务，检查应用自身的请求。测试范围不包括原生库流量或 Windows 系统网络审计。

The UI check uses the [credited portrait](../docs/readme-assets/README.md) without opening the camera or reading personal history. Reports go to `qa-output/visual/`. The privacy check uses an isolated profile, simulated sign-in and a local HTTP test double. It covers the app’s own requests. It does not audit native libraries or Windows network traffic.

<a id="privacy"></a>

## 启动与隐私 / Startup and privacy

在设置中可以分别调整下列选项。

- **登录启动**默认关闭。正式应用在前台首次成功识别后询问一次。MSI 和免安装版共用登录启动选择。开关读取当前用户的 Dryless 启动快捷方式，任务管理器或组策略仍可阻止启动。移动免安装版后，请在新位置重新开启登录启动。
- **后台运行**默认在登录时进入托盘，手动启动时显示主窗口。关窗后通常继续监测，可在设置中关闭此行为。要完全退出，请使用托盘菜单。
- **摄像头**可记住上次选择、保持关闭或自动开启。新配置首次启动时关闭摄像头。锁屏默认释放摄像头，休眠或切换用户时始终暂停采集。只有先前正在运行的监测才可能恢复。
- **本机历史**默认永久保留，也可保留含今天在内的 30 或 90 天。停存后实时监测和提醒照常运行，已有记录仍按保留期处理。缩短保留期和清空历史都需要确认，范围包括当前配置下的迁移备份。已导出的 CSV 和其他配置不受影响。
- **离线模式**阻止 GitHub 更新检查和外部链接，保留每日检查偏好。已经发出的请求无法撤回。

In **Settings → Startup & privacy**, configure each option independently.

- **Start at login** is off by default. The packaged app asks once after successful foreground detection. The MSI and portable EXE share this choice. The switch reads the current user’s Dryless Startup shortcut. Task Manager or group policy can still block it. After moving a portable copy, enable login launch again from the new location.
- **Background behavior** defaults to the tray at login and a visible window on manual launch. Closing the window normally keeps monitoring active unless you turn that off. Use the tray menu to quit.
- **Camera startup** can remember the last state, stay off or start automatically. A new profile starts with the camera off. Locking releases it by default. Sleep and user switches always suspend capture. Only previously active monitoring can resume.
- **History** is kept indefinitely by default. The 30- and 90-day options include today. Turning saving off leaves live monitoring and reminders active. Existing records follow the selected retention period. Shortening retention or clearing history requires confirmation and includes migration backups for this profile. Other profiles and exported CSVs are unaffected.
- **Offline mode** blocks GitHub update checks and external links while preserving your daily check preference. It cannot recall a request already sent.

<a id="packaging"></a>

## 打包与验证 / Packaging and verification

保留仓库根目录的许可文件。先构建免安装程序和便携目录，再生成 MSI。以下自检不调用摄像头。

Keep the license files at the repository root. Build the standalone executable and portable directory before creating the MSI. The self-test runs without a camera.

```powershell
.\.venv\Scripts\python build.py
.\.venv\Scripts\python -B tools/installer/build_msi.py
$version = .\.venv\Scripts\python -c "print(__import__('version').VERSION)"
& ".\dist\$version\Dryless.exe" --self-test report.json
```

- `dist/<version>/` 包含 `Dryless.exe`、完整的 `Dryless-portable/` 和 `build-info.json`。
- `qa-output/installer/` 包含 MSI 和校验报告。详见[安装包说明](tools/installer/INSTALLER.md)。
- 参阅[双端行为约定](../docs/FEATURE_PARITY.md)和 [Windows 构建流程](../.github/workflows/windows-build.yml)。不要将个人数据、构建产物或测试报告提交到 Git。

The `dist/<version>/` directory contains `Dryless.exe`, the complete `Dryless-portable/` folder and `build-info.json`. The [installer builder](tools/installer/INSTALLER.md) writes the MSI and its verification report to `qa-output/installer/`. See the [shared behavior checks](../docs/FEATURE_PARITY.md) and [Windows workflow](../.github/workflows/windows-build.yml). Keep personal data, generated packages and test reports out of Git.
