# Dryless

简体中文 · [English](README.en.md)

**专注看屏幕时，提醒你眨眼和短暂休息。**

Dryless 使用电脑摄像头在本机识别眨眼。持续睁眼达到设定时间时，它会提醒你轻眨一下。在电脑前连续工作 20 分钟，还会收到微休息提醒。你可以查看眨眼节律，也可以把记录导出为 CSV。

## 下载安装

按你的系统选择一个文件即可。无需安装 Python，也不用下载源码 ZIP。

| 系统 | 下载 0.3.0 | 安装或升级 |
| --- | --- | --- |
| Windows 10 / 11，x64 | **[Windows 安装版（MSI）](https://github.com/yuejianli-z/Dryless/releases/download/v0.3.0/Dryless-0.3.0-Windows-x64.msi)** | 先从系统托盘退出 Dryless，再双击安装程序。 |
| macOS 14 及以上，Apple 芯片 | **[Mac 安装版（DMG）](https://github.com/yuejianli-z/Dryless/releases/download/v0.3.0/Dryless-0.3.0-macOS-arm64.dmg)** | 退出 Dryless，打开磁盘映像，将应用拖入「应用程序」。 |
| Windows 10 / 11，x64 | [Windows 免安装版（EXE）](https://github.com/yuejianli-z/Dryless/releases/download/v0.3.0/Dryless-0.3.0-Windows-x64.exe) | 下载后直接运行。 |

[最新正式版与更新说明](https://github.com/yuejianli-z/Dryless/releases/latest) · [0.3.0 文件校验（SHA-256）](https://github.com/yuejianli-z/Dryless/releases/download/v0.3.0/SHA256SUMS.txt)

**安装提示**　Windows 文件未签名，系统可能显示警告。Mac 应用仅有临时签名，未经 Apple 公证，在测试中被 Gatekeeper 拦截。

**检查更新**　从 0.2.0 升级需要手动下载一次。此后可在设置中检查更新、关闭自动检查或跳过版本。只有新正式版提供适用于当前平台的安装包时，Dryless 才会提示更新。

**隐私**　无需账号。摄像头画面只在本机内存中分析，不保存或上传照片、视频或面部模板。设置和每分钟的眨眼数据保存在本机。检查更新时应用会向 GitHub 查询版本信息，详见[安全与隐私](.github/SECURITY.md)。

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

两端按监测、统计、设置的顺序展示，数据为示例。监测页预览使用[已获授权的公开人像](#文档图片授权)，不含私人摄像头画面。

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

## 源码与开发

`main` 分支包含两个平台的完整源码。点击目录可查看各自的构建和测试方法。

| 目录 | 内容 |
| --- | --- |
| [windows/](windows/README.md) | Python、PyQt6、本地模型、测试和 Windows 打包工具 |
| [macos/](macos/README.md) | SwiftUI、本地模型、原生测试和 DMG 打包工具 |
| [docs/](docs/FEATURE_PARITY.md) | 双端共用的功能规则、测试场景和界面截图 |

另见[贡献指南](.github/CONTRIBUTING.md)和[安全说明](.github/SECURITY.md)。

## 文档图片授权

监测页预览使用 **“Woman looking at the camera”**，作者 [Marek Pospisil](https://unsplash.com/photos/woman-looking-at-the-camera--wTtFwEfvZo)，授权为 [Unsplash License](https://unsplash.com/license)。原图和使用边界记录在 [docs/readme-assets/README.md](docs/readme-assets/README.md)。

## 许可证与声明

Dryless 自有源码采用 [MIT License](LICENSE)。第三方组件遵循各自许可证。打包后的 Windows PyQt6 应用包含 GPLv3 组件，重新分发前请阅读 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) 与包内声明。
