# Dryless

[English](README.md) · 简体中文

**多一点轻眨，少一点疲乏。**

Dryless 使用电脑摄像头记录眨眼节律。专注工作时，如果你有一段时间没眨眼，它会提醒你轻眨一下。在电脑前连续工作 20 分钟后，它还会提醒你起身活动。你可以随时回看眨眼频率的变化，也可以把记录导出为 CSV。

**隐私保护**　摄像头画面只在本机内存中分析。Dryless 不保存或上传照片、视频或面部模板。设置和每分钟的眨眼数据保存在本机，无需注册账号。

## 下载与安装

打开[最新正式版](https://github.com/yuejianli-z/Dryless/releases/latest)，Windows 用户推荐下载 **MSI**，搭载 Apple 芯片的 Mac 用户下载 **DMG**。两端都无需另装 Python。页面底部的源码压缩包供开发者使用。

| 系统 | 文件名后缀 | 使用方式 |
| --- | --- | --- |
| Windows 10 或 11，x64 | `Windows-x64.msi` | 从托盘退出 Dryless 后，运行安装包安装或升级。 |
| Windows 10 或 11，x64 | `Windows-x64.exe` | 免安装，直接运行。 |
| macOS 14 及以上，Apple 芯片 | `macOS-arm64.dmg` | 先退出 Dryless，打开磁盘映像，把应用拖入「应用程序」。 |

**安装前请注意**　Windows 安装包和免安装版均未签名。Mac 应用仅有临时签名，未经 Apple 公证，首次打开时可能被 Gatekeeper 拦截。如果需要通过系统默认安全检查，请等待完成签名和公证的版本。

可以在**设置**中手动检查更新或开启自动检查。只有正式版提供适用于当前平台的安装包时，Dryless 才会提示更新。下载和安装由你决定。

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

### 启动与隐私

- **登录时启动**默认关闭。你可以在设置中选择登录时是否在后台启动，以及关闭窗口后是否继续运行。从 Windows 系统托盘或 macOS 菜单栏可以重新打开窗口。
- 启动时，摄像头可以保持关闭、自动开启或记住上次的选择。你还可以设置锁屏时是否释放摄像头，以及返回后是否恢复监测。
- **离线模式**会停用更新检查和外部链接。眨眼监测和本机历史查询照常可用。
- 关闭历史保存后，不再写入新记录。已有记录可以永久保留，或保留最近 90 天、30 天。缩短保留期或清空历史前，如需备份，请先导出 CSV。

### 怎么看眨眼节律

每格代表一个完整分钟，点一下就能查看频率。空框表示没有记录或有效追踪不足 30 秒。**0** 表示有效时间足够，但没有记录到眨眼。窗口均值按合格分钟的眨眼总数除以有效总时长计算。切换时间范围时，同一频率的颜色保持一致。超过每分钟 20 次后，颜色保持不变，数字仍显示实际频率。

### Windows 操作提示

- **监测**页可查看最近 15、30 或 60 分钟的眨眼节律，也可以让应用自动选择时间范围。每格代表 1 分钟。选中图表后，按左右方向键可逐分钟查看。
- 闭眼或看不清双眼时，眨眼提醒立即暂停。闭眼休息和失去追踪的时间不计入眨眼频率。休息后睁眼从头计时，不多记一次眨眼。
- 看向屏幕边缘时，如果显示“侧视监测中”，表示仍能识别眨眼。如果显示“在场，未见正脸”，则只继续累计微休息的在场时间。
- **统计**页的气泡位置越高，眨眼频率越高。气泡面积越大，有效记录时间越长。点击气泡可展开查看更短的时段。空心点表示缺少记录，灰色虚线表示所选时段的平均频率。
- 在**设置 → 通用**中，可检查更新，选择跟随系统、浅色或暖灰外观。侧视时容易漏记眨眼，建议先用**高级检测**中的自动判断。如果轻微眯眼也被计为眨眼，可改用最短闭眼时长或要求连续 1–10 个采样帧都检测到闭眼。

## 界面预览

两端按监测、统计、设置的顺序展示，数据为示例。Windows 监测页预览使用[已获授权的公开人像](#文档图片授权)，不含私人摄像头画面。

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

Windows 监测页预览使用 **“Woman looking at the camera”**，作者 [Marek Pospisil](https://unsplash.com/photos/woman-looking-at-the-camera--wTtFwEfvZo)，授权为 [Unsplash License](https://unsplash.com/license)。原图和使用边界记录在 [docs/readme-assets/README.md](docs/readme-assets/README.md)。

## 许可证与声明

Dryless 自有源码采用 [MIT License](LICENSE)。第三方组件遵循各自许可证。打包后的 Windows PyQt6 应用包含 GPLv3 组件，重新分发前请阅读 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) 与包内声明。
