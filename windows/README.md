# Dryless · Windows 开发指南 / Windows development guide

只想安装使用？请到[最新正式版](https://github.com/yuejianli-z/Dryless/releases/latest)下载 Windows x64 的 MSI 安装程序或免安装 EXE。两者都无需另装 Python。

For everyday use, choose the Windows x64 MSI installer or portable EXE from the [latest release](https://github.com/yuejianli-z/Dryless/releases/latest). Neither requires a separate Python installation.

## 开发环境 / Setup

请使用 Windows 10 或 11 和 64 位 Python 3.14。在仓库根目录打开 PowerShell，创建虚拟环境、安装依赖并运行单元测试。后续命令都在 `windows/` 目录下执行。

Use Windows 10 or 11 with 64-bit Python 3.14. Open PowerShell at the repository root to create a virtual environment, install dependencies and run the unit tests. Stay in `windows/` for the remaining commands.

```powershell
Set-Location windows
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-windows.lock
.\.venv\Scripts\python -m unittest discover -s tests -v
```

## 运行与界面测试 / Run and test the UI

启动应用会使用你的日常配置。若只想检查界面，直接运行第二条命令。它使用[授权示例人像](../docs/readme-assets/README.md)和模拟历史，不打开摄像头或读取个人记录。报告保存在 `qa-output/visual/`。

The interactive app uses your regular profile. For an isolated UI check, run only the second command. It uses the [credited portrait](../docs/readme-assets/README.md) and synthetic history without opening the camera or reading your records. Reports go to `qa-output/visual/`.

```powershell
.\.venv\Scripts\python main.py
.\.venv\Scripts\python tools/qa_visual_windows.py
```

## 打包与验证 / Build and verify

保留仓库根目录中的 `LICENSE` 和 `THIRD_PARTY_NOTICES.md`。先构建可执行文件和便携目录，再生成 MSI。

Keep `LICENSE` and `THIRD_PARTY_NOTICES.md` at the repository root. Build the executable and portable directory before creating the MSI.

```powershell
.\.venv\Scripts\python build.py
.\.venv\Scripts\python -B tools/installer/build_msi.py
```

`dist/<版本号>/` 包含单文件版 `Dryless.exe`、完整的 `Dryless-portable/` 目录和 `build-info.json`。在该输出目录运行 `.\Dryless.exe --self-test report.json` 可在不使用摄像头的情况下自检。[MSI 安装包及校验报告](tools/installer/INSTALLER.md)输出到 `qa-output/installer/`。

The build produces a standalone `Dryless.exe`, a complete `Dryless-portable/` directory and `build-info.json` under `dist/<version>/`. In that output directory, run `.\Dryless.exe --self-test report.json` to check the standalone build without a camera. The [installer builder](tools/installer/INSTALLER.md) creates the MSI and its verification report in `qa-output/installer/`.

回归测试可参考[双端功能说明](../docs/FEATURE_PARITY.md)和 [Windows 构建流程](../.github/workflows/windows-build.yml)。请勿将个人数据、构建产物或测试报告提交到 Git。

See [shared behavior](../docs/FEATURE_PARITY.md) and the [Windows build workflow](../.github/workflows/windows-build.yml) for regression checks. Keep local data, build outputs and test reports out of Git.
