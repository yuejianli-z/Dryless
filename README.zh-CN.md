# Dryless v0.3.0

[English](README.md) · 简体中文

**多一点轻眨，少一点疲乏。**

Dryless 使用电脑摄像头记录眨眼节律。专注工作时，如果你有一段时间没眨眼，它会提醒你轻眨一下。在电脑前连续工作 20 分钟后，它还会提醒你起身活动。你可以随时回看眨眼频率的变化，也可以把记录导出为 CSV。

**隐私保护**　摄像头画面只在本机内存中分析。Dryless 不保存或上传照片、视频或面部模板。设置和每分钟的眨眼数据保存在本机，无需注册账号。

## 下载与运行

Windows 和 macOS 的 **v0.3.0** 目前可[从源码构建](#从源码构建)。最新发布的版本仍为 **v0.2.0**。

- **Windows 10 或 11（x64）**　从 [GitHub Releases](https://github.com/yuejianli-z/Dryless/releases/latest) 下载 `Dryless-0.2.0-windows.exe`。如果 Dryless 正在运行，先从系统托盘退出，再运行下载的文件。
- **macOS 14 或更高版本（Apple 芯片）**　在 Mac 上下载或克隆本仓库，在访达中打开 [`macos/release/Dryless.app`](macos/release/Dryless.app)。请保留完整的应用包。仓库内的应用版本为 **v0.2.0**。

## 检查更新

使用 v0.2.0 的用户需要在 v0.3.0 发布后手动安装一次。从 v0.3.0 起，正式版默认每 24 小时至多自动检查一次 GitHub。打开**设置 → 软件更新**（Windows 位于**通用**页），可以关闭自动检查、手动检查或跳过某个版本。

只有 GitHub 列出与当前平台匹配的安装包时，Dryless 才会提示更新。你可以点击提示打开发布页，自行选择是否下载。

## 开始使用

1. 进入**监测**，点击摄像头按钮。如果系统提示，请允许访问摄像头。正对摄像头，自然睁眼，等待校准完成。
2. 查看持续睁眼时间和当前眨眼频率。最近 60 秒内，双眼的有效识别时间达到 30 秒后，才会显示实时频率。图表留空表示数据不足，显示 0 表示这段时间内有效识别了双眼，但没有检测到眨眼。
3. 在**设置**中调整首次提醒时间和后续间隔。默认连续 8 秒未眨眼时首次提醒，此后每隔 5 秒加强一档。第三档会重复，直到检测到眨眼或监测状态重置。你可以选择 Polite、Sharp、Ding 或 Blip，试听三档音效。
4. 在**统计**中选择日期范围，按小时、日、周或月查看记录。平均频率为总眨眼次数除以有效记录分钟数。夏令时回拨时，小时图用 UTC 偏移区分重复的时段。等所选范围加载完成后，点击**导出 CSV** 保存记录。

当摄像头连续 20 分钟检测到你在电脑前时，Dryless 会优先显示微休息提示。这段时间内，眨眼检测和记录会继续进行。

### 控制摄像头与提醒

| 操作 | 效果 |
| --- | --- |
| 隐藏预览 | 摄像头继续运行，照常记录眨眼。 |
| 关闭声音 | 保留屏幕提醒。 |
| 暂停提醒 | 暂停声音和屏幕提醒，照常记录眨眼。 |
| 关闭摄像头 | 释放摄像头，结束本次监测。 |

通过 Windows 系统托盘或 macOS 菜单栏，可以重新打开窗口、控制摄像头和提醒，或退出 Dryless。下次启动时，应用会记住你选择的摄像头开关状态。两个平台都支持简体中文和英文。

### Windows 操作提示

- **监测**页可查看最近 15、30 或 60 分钟的眨眼节律，也可以让应用自动选择时间范围。每格代表 1 分钟。选中图表后，按左右方向键可逐分钟查看。
- 闭眼或看不清双眼时，眨眼提醒立即暂停。闭眼休息和失去追踪的时间不计入眨眼频率。休息后睁眼从头计时，不多记一次眨眼。
- 看向屏幕边缘时，如果显示“侧视监测中”，表示仍能识别眨眼。如果显示“在场，未见正脸”，则只继续累计微休息的在场时间。
- **统计**页的气泡位置越高，眨眼频率越高。气泡面积越大，有效记录时间越长。点击气泡可展开查看更短的时段。空心点表示缺少记录，灰色虚线表示所选时段的平均频率。
- 在**设置 → 通用**中，可检查更新，选择跟随系统、浅色或暖灰外观。侧视时容易漏记眨眼，建议先用**高级检测**中的自动判断。如果轻微眯眼也被计为眨眼，可改用最短闭眼时长或要求连续 1–10 个采样帧都检测到闭眼。

## 界面预览

监测页预览使用[已获授权的公开人像](#文档图片授权)，不含私人摄像头画面。

### Windows

#### 监测

<img src="docs/images/windows/monitor-zh.png" alt="Dryless Windows 监测页面" width="100%">

#### 统计

<img src="docs/images/windows/stats-zh.png" alt="Dryless Windows 统计页面" width="100%">

#### 设置

<img src="docs/images/windows/settings-zh.png" alt="Dryless Windows 设置页面" width="100%">

### macOS

#### 监测

<img src="docs/images/macos/monitor-zh.png" alt="Dryless macOS 监测页面" width="100%">

#### 统计

<img src="docs/images/macos/stats-zh.png" alt="Dryless macOS 统计页面" width="100%">

#### 设置

<img src="docs/images/macos/settings-zh.png" alt="Dryless macOS 设置页面" width="100%">

## 从源码构建

### Windows

[Windows 应用](main.py) 使用 Python、PyQt6 和 MediaPipe。准备好 Python 3.14 x64 后，在仓库根目录执行以下命令。

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-windows.lock
.venv\Scripts\python -m unittest discover -s tests -v
.venv\Scripts\python main.py
.venv\Scripts\python build.py
.venv\Scripts\python -B tools/installer/build_msi.py
```

构建完成后，`dist/<版本号>/` 中会生成单文件版 `Dryless.exe` 和便携版目录 `Dryless-portable`。使用便携版时，请保留整个目录。
[安装包构建脚本](tools/installer/INSTALLER.md)将 MSI 输出到 `qa-output/installer/`。

### macOS

[Mac 应用](macos/README.md) 使用 SwiftUI、AVFoundation 和 MediaPipe，面部跟踪不可用时可回退到 Vision。请使用配备 Apple 芯片、运行 macOS 14 或更高版本的 Mac，安装兼容的 Apple Swift 工具链后，在仓库根目录执行以下命令。

```bash
cd macos
swift build --product DrylessMac
swift run DrylessCoreChecks
./script/build_and_run.sh
```

开发版应用位于 `macos/dist/Dryless.app`。如需在独立目录打包 v0.3.0，请参阅 [macOS 构建与打包说明](macos/README.md#build-and-test)。

## 文档图片授权

README 监测页预览使用 **“Woman looking at the camera”**，作者 [Marek Pospisil](https://unsplash.com/photos/woman-looking-at-the-camera--wTtFwEfvZo)，授权为 [Unsplash License](https://unsplash.com/license)。原图和使用边界记录在 [docs/readme-assets/README.md](docs/readme-assets/README.md)。

## 许可证与声明

Dryless 自有源码采用 [MIT License](LICENSE)。第三方组件遵循各自许可证。打包后的 Windows PyQt6 应用包含 GPLv3 组件，重新分发前请阅读 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) 与包内声明。

## 贡献

跨平台应保持产品逻辑一致，不强行复制像素布局。不要把摄像头捕获、个人数据、生成的历史记录或 README 图片放入任一运行时目标。修改共享逻辑前请先阅读 [docs/FEATURE_PARITY.md](docs/FEATURE_PARITY.md)。
