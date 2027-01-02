# 安全与隐私 · Security and privacy

## 简体中文

### 摄像头与本机记录

Dryless 在本机内存中分析摄像头画面，不保存或上传照片和视频。隐藏预览后，监测仍会继续。要释放摄像头，请关闭摄像头。

设置和每分钟的眨眼统计默认保存在本机。

- Windows 使用 `~/.dryless-redesign/`，首次使用时可从旧目录 `~/.blink_reminder/` 导入数据。
- macOS 使用 `~/Library/Application Support/Dryless/`，更新偏好保存在系统偏好设置中。

历史记录默认永久保留。你可以改为只保留含今天在内的 30 天或 90 天，也可以停止保存新记录。停存后实时监测仍然可用。清空历史或缩短保留期前，应用会请你确认。已经导出的 CSV 文件不受影响。

### 联网与更新

从 0.3.0 起，正式版可通过 [GitHub 的最新正式版接口](https://api.github.com/repos/yuejianli-z/Dryless/releases/latest) 检查更新。GitHub 会收到请求和来源 IP 地址。Dryless 不会随请求发送摄像头画面、眨眼记录或个人设置。

在 0.3.1 中，启用自动检查后，正式版每 24 小时最多自动检查一次，窗口隐藏时也适用。你可以在设置中关闭自动检查，或开启离线模式以停用所有更新检查和外部链接。

提示更新前，Dryless 会核对正式版标签、项目地址和适用于当前平台的安装包信息。只有点击后才会打开发布页。检查过程不会下载安装包、验证安装包签名或运行安装程序。

### 安装包与签名

Windows 版本可能未签名，SmartScreen 或防病毒软件可能显示警告。Mac 版使用临时签名，未经 Apple 公证。Gatekeeper 曾在 0.3.0 的测试中阻止应用打开。核对 SHA-256 可以检查文件是否与校验表一致，无法单独证明开发者的身份。

### 报告安全问题

如果发现安全或隐私问题，请先私下联系维护者。若仓库已启用 GitHub 私密漏洞报告，请通过该功能提交。也可以使用仓库列出的维护者联系方式。请勿在公开 Issue 中附上私人画面、历史记录或其他敏感信息。

## English

### Camera and local records

Dryless processes camera frames in memory on your device. It never saves or uploads photos or video. Hiding the preview keeps monitoring active. Turn the camera off to release it.

Dryless stores settings and minute-by-minute blink statistics locally by default.

- Windows uses `~/.dryless-redesign/` and can import data from the older `~/.blink_reminder/` folder on first use.
- macOS uses `~/Library/Application Support/Dryless/` and stores update preferences in system preferences.

History is kept indefinitely by default. You can keep the last 30 or 90 calendar days, including today, or stop saving new records. Live monitoring still works when saving is off. Dryless asks for confirmation before clearing history or shortening the retention period. Exported CSV files are unaffected.

### Network access and updates

Since 0.3.0, stable builds can check for updates through [GitHub’s latest release endpoint](https://api.github.com/repos/yuejianli-z/Dryless/releases/latest). GitHub receives the request and your source IP address. Dryless sends no camera frames, blink history or settings with the request.

In 0.3.1, stable builds check automatically at most once every 24 hours when enabled, even when the window is hidden. Turn off automatic checks in Settings or enable offline mode to disable all update checks and external links.

Before prompting, Dryless checks the stable release tag, project URL and package information for your platform. The release page opens only when you click. The update check does not download an installer, verify its signature or run it.

### Packages and signatures

Windows builds may be unsigned and trigger SmartScreen or antivirus warnings. The Mac app has an ad hoc signature and has not been notarized by Apple. Gatekeeper blocked the 0.3.0 build in testing. A matching SHA-256 checksum confirms that a file matches the checksum list. It cannot establish the developer’s identity on its own.

### Reporting security issues

Please contact the maintainer privately first. Use GitHub’s private vulnerability reporting feature if the repository has it enabled, or use the maintainer contact channel listed in the repository. Keep private images, history and other sensitive information out of public issues.
