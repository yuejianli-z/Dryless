# Windows 安装包

在 Windows x64 上使用 Python 3.14。在仓库的 `windows/` 目录中安装 `requirements-windows.lock` 里的依赖，运行 `python build.py` 生成便携目录，再在同一目录执行下面的命令。

```powershell
python -B tools/installer/build_msi.py
```

脚本使用系统的 Windows Installer 数据库组件、`makecab.exe` 和 `expand.exe`。无需另装打包软件。输入为 `dist/<版本>/Dryless-portable/` 和同级 `build-info.json`，输出为 `qa-output/installer/Dryless-<版本>-Windows-x64.msi` 及同名 JSON 校验报告。构建期间请勿同时重建便携目录。

## 安装、更新与卸载

- 双击 MSI 后使用系统基本进度界面，按当前用户安装。桌面和开始菜单均创建快捷方式。安装结束不会自动打开摄像头或启动应用。
- 预览版安装到 `%LOCALAPPDATA%\Programs\Dryless Preview`，正式版安装到 `%LOCALAPPDATA%\Programs\Dryless`。产品、升级通道、快捷方式和应用标识分开。便携版不会被移除。
- 更新或卸载前，从托盘退出对应版本。运行同通道的新版 MSI 可覆盖旧版，已装更高版本时会阻止降级。该机制不检查网络更新。
- 登录自启默认关闭，仅在用户确认后写入当前用户的启动目录。升级保留已启用的启动项，卸载正式版时仅清理安装版的专用启动快捷方式。便携版的启动项由应用设置控制。
- 从 Windows 设置中的“应用 → 已安装的应用”选择对应产品卸载。安装包按清单移除文件和快捷方式，只清理空目录。预览配置和历史在 `~/.dryless-preview`，正式版在 `~/.dryless-redesign`，两者均保留。
- MSI 版本号只能用三个数字。正式版遵循 `主版本.次版本.修订号`，预览版第三段取 `修订号 × 1000 + 预览序号`。例如 `0.3.0-preview.6` 在系统安装列表中显示为 `Dryless Preview 0.3.6`。见 [Windows Installer 的 ProductVersion 规则](https://learn.microsoft.com/en-us/windows/win32/msi/productversion) 和 [Upgrade 表](https://learn.microsoft.com/en-us/windows/win32/msi/upgrade-table)。

## 验证范围

构建会重新打开 MSI 数据库，检查版本、安装目录、升级条件、快捷方式和清理范围，导出并解压内嵌 CAB，逐文件比对便携目录与安装包中内容的 SHA-256。构建不会启动安装器，也不会写入真实注册表。本地包未签名。

发布前在独立 Windows 测试用户下验证实际安装、启动、同渠道升级、拒绝降级、卸载以及保留偏好和历史。把无关测试文件放到程序目录内，确认卸载不会清除该文件。
