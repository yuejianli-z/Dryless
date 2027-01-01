# Windows 安装包 / Windows installer

请按 [Windows 开发指南](../../README.md)准备 64 位 Python 3.14 虚拟环境并安装依赖。在仓库的 `windows/` 目录中依次构建便携目录和 MSI。

```powershell
.\.venv\Scripts\python build.py
.\.venv\Scripts\python -B tools/installer/build_msi.py
```

脚本使用系统的 Windows Installer 数据库组件、`makecab.exe` 和 `expand.exe`。无需另装打包软件。输入为 `dist/<版本>/Dryless-portable/` 和同级 `build-info.json`，输出为 `qa-output/installer/Dryless-<版本>-Windows-x64.msi` 及同名 JSON 校验报告。构建期间请勿同时重建便携目录。

## 安装、更新与卸载

- 双击 MSI 后使用系统基本进度界面，按当前用户安装。桌面和开始菜单均创建快捷方式。安装结束不会自动打开摄像头或启动应用。
- 预览版安装到 `%LOCALAPPDATA%\Programs\Dryless Preview`，正式版安装到 `%LOCALAPPDATA%\Programs\Dryless`。产品、升级通道、快捷方式和应用标识分开。便携版不会被移除。
- 更新或卸载前，从托盘退出对应版本。运行同通道的新版 MSI 可覆盖旧版，已装更高版本时会阻止降级。该机制不检查网络更新。
- 在 Windows 设置的“应用”中选择对应产品卸载。Windows 11 进入“已安装的应用”，Windows 10 进入“应用和功能”。安装包按清单移除文件和快捷方式，只清理空目录。预览配置和历史在 `~/.dryless-preview`，正式版在 `~/.dryless-redesign`，两者均保留。
- MSI 版本号只能用三个数字。正式版遵循 `主版本.次版本.修订号`，预览版第三段取 `修订号 × 1000 + 预览序号`。例如 `0.3.0-preview.6` 在系统安装列表中显示为 `Dryless Preview 0.3.6`。见 [Windows Installer 的 ProductVersion 规则](https://learn.microsoft.com/en-us/windows/win32/msi/productversion) 和 [Upgrade 表](https://learn.microsoft.com/en-us/windows/win32/msi/upgrade-table)。

## 验证范围

构建会重新打开 MSI 数据库，检查版本、安装目录、升级条件、快捷方式和清理范围，导出并解压内嵌 CAB，逐文件比对便携目录与安装包中内容的 SHA-256。构建不会启动安装器，也不会写入真实注册表。本地包未签名。

发布前在独立 Windows 测试用户下验证实际安装、启动、同渠道升级、拒绝降级、卸载以及保留偏好和历史。把无关测试文件放到程序目录内，确认卸载不会清除该文件。

## Build the MSI

Set up the 64-bit Python 3.14 environment using the [Windows development guide](../../README.md). In `windows/`, run the two PowerShell commands above. The builder uses Windows Installer, `makecab.exe` and `expand.exe`. Keep `dist/<version>/Dryless-portable/` and the adjacent `build-info.json` unchanged during packaging. The MSI and its JSON verification report go to `qa-output/installer/`.

## Install, update and uninstall

- The MSI installs for the current user and creates desktop and Start menu shortcuts. It does not launch the app or camera.
- Stable and preview builds install under `%LOCALAPPDATA%\Programs\Dryless` and `%LOCALAPPDATA%\Programs\Dryless Preview` respectively. They have separate upgrade channels. Portable copies are left alone.
- Quit Dryless from the tray before updating or uninstalling. Run a newer MSI from the same channel to upgrade. Each channel blocks downgrades. The installer does not check for updates online.
- In **Settings → Apps**, choose **Installed apps** on Windows 11 or **Apps & features** on Windows 10. Uninstalling removes the installed files, shortcuts and empty directories. Settings and history remain in `~/.dryless-redesign` for stable builds or `~/.dryless-preview` for previews.
- Windows Installer compares three numeric version fields. Preview builds use `patch × 1000 + preview number` for the third field. For example, `0.3.0-preview.6` appears as `Dryless Preview 0.3.6`.

## Verification

The builder checks MSI metadata, upgrade conditions, shortcuts and cleanup rules, then extracts the embedded cabinet and compares each file’s SHA-256 against the portable build. It does not install the package or write to the registry. The MSI is unsigned.

Before release, use a separate Windows test account to verify installation, launch, upgrades, downgrade prevention and removal. Check that preferences, history and an unrelated test file in the installation folder survive uninstallation.
