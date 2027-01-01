# Dryless 0.3.0 · macOS 开发指南

简体中文 · [English](#dryless-for-macos-030)

适用于搭载 Apple 芯片、运行 macOS 14 及以上版本的 Mac。日常使用请从 [GitHub 正式版](https://github.com/yuejianli-z/Dryless/releases) 下载 DMG。先退出 Dryless，打开磁盘映像后将应用拖入「应用程序」。设置和历史保存在应用包外，使用时无需另装 Python。

## 监测与提醒

Dryless 使用 SwiftUI 和 AVFoundation，主窗口与菜单栏共用摄像头、暂停和声音开关。支持简体中文和英文，外观可跟随系统或选择浅色、暖灰，新配置默认暖灰。

- **摄像头**只在本机内存中处理画面。隐藏预览后仍会监测，暂停提醒时继续记录眨眼，静音只关闭自动音效。关闭摄像头会结束监测并记住操作。
- **眨眼检测**通过 MediaPipe Face Landmarker 定位人脸和双眼。姿态、轮廓和局部对比度用于筛选两张 32×32 的 BGR 眼区图。Accelerate 使用 Intel open-closed-eye-0001 的原始权重和 `(pixel − 127) / 255` 归一化输入，结合左右眼各自的基线、评分和眼睑运动判断眨眼。
- **诊断**要求摄像头运行且预览可见。在监测页点击诊断按钮或按 ⇧⌘D、Control-Shift-D，可查看判定、质量、评分、采样频率和关键点刷新频率。隐藏预览会暂时隐藏面板，关闭摄像头会取消选择。高级设置可选每 1–5 帧检测一次，默认 2 帧。运动可触发额外采样。稳定睁眼时可在不足 120 毫秒内复用位置，每次都重新评分。闭眼帧按已分析的样本计。
- **在场与失追**分开判断。隐藏且持续无人的画面采用运动检查和定期完整检测。连续 400 毫秒未见人脸后，Selfie Segmenter Landscape 需要两次一致结果才确认在场。只确认在场时仅累计微休息时间。失追后立即暂停自动音效，750 毫秒后重置提醒计时。
- **计数与计时**在重新睁眼时确认眨眼。双眼高睁眼分数可以帮助校准较窄的眼裂。分数不确定时，校准所需的双眼收拢与恢复不计作眨眼。自动模式可在 250 毫秒内用新角度的两次稳定读数复核。手动模式可指定最短时长或连续 1–10 个闭眼样本，缺样会中断连续计数。部分闭合后短暂遮挡时，提醒会暂停到明确睁眼或恢复满 200 毫秒。
- **闭眼休息**只在确认睁眼后双眼持续深闭 2 秒时显示。提醒计时只累计间隔不超过 250 毫秒的可靠睁眼样本。闭眼时暂停自动音效，满 800 毫秒后剔除整段闭眼时长。
- **提醒**默认 8 秒首次触发，此后每 5 秒升级一档，最强档重复。Polite、Sharp、Ding、Blip 各有三档音效。在场满 20 分钟后，优先显示最长 30 秒的微休息提示。只有确认睁眼时才播放一次提示音。
- **统计**显示最近 60 秒的频率。实时频率和分钟图均要求至少 30 秒有效追踪。有效追踪期间没有眨眼记为零，数据不足则留空。报告按有效追踪时长加权，支持日期范围、按小时或日、周、月分组、展开明细、读取旧记录和导出 CSV。

应用通过 C 接口使用 MediaPipe Tasks 0.10.33。人脸追踪初始化失败时，Vision 提供备用几何与上身检测。眼部模型不可用时仅根据几何信息判断，分割缺失或不确定时不确认在场。请查看[模型及许可](Sources/DrylessMac/Resources/README.md)。应用包内 `Contents/Resources/ProjectNotices` 包含项目许可与第三方清单，其中 Windows 专用资源的路径以 `windows/` 为根目录。

## 构建与测试

使用 Apple Swift 工具链，从仓库根目录开始。后续命令均在 `macos/` 下执行。

```bash
cd macos
swift build --product DrylessMac
swift run DrylessCoreChecks
bash script/check_audio.sh
bash script/check_audio.sh --bulk
```

核心检查使用合成观测、时间戳、版本信息和临时存储，覆盖视线变化、计时、声音、实时和分钟频率、加权历史、迁移与设置。音频测试使用两套隔离配置，以 20 Hz 回放 1,321 个样本，分别开启和关闭音效，播放器音量均为零。两组都应在内存和磁盘中保留 7 次眨眼。`--bulk` 预载 86,400 条记录。结果只反映调度和存储行为，无法验证真人准确率或实际听感。

音频准备与播放在主执行器外进行。取消提示会使待播放请求失效。历史写入、报告读取和 CSV 导出共用串行后台队列，正常退出时等待写入完成。小时图按本地午夜划分日期，保留夏令时回拨时重复出现的两个小时。

## 预览版与正式版

普通 SwiftPM 构建没有内嵌 Tasks 动态库。完整相机流程请用打包后的应用。脚本默认从 PyPI 下载固定版本的 wheel，并只提取 arm64 动态库。离线打包前，请将环境变量 `DRYLESS_MEDIAPIPE_WHEEL` 设为本地 `mediapipe-0.10.33-py3-none-macosx_11_0_arm64.whl` 的完整路径。脚本在签名前校验 wheel、动态库、模型与许可文件。C 接口声明和 ONNX 数据偏移依赖指定版本。

预览版有独立的应用标识，设置与历史保存在 `~/Library/Application Support/Dryless Preview`。将 `DRYLESS_DATA_DIR` 留空或指向空的测试目录。标准版默认使用 `~/Library/Application Support/Dryless`，开发脚本 `script/build_and_run.sh` 会打开标准应用。

```bash
out="$(mktemp -d)"
DRYLESS_PREVIEW=1 DRYLESS_OUTPUT_DIR="$out" bash script/package_release.sh 0.3.0
app="$out/Dryless Preview.app"
"$app/Contents/MacOS/DrylessMac" --model-check ../docs/readme-assets/shared/readme-demo-person-16x9-crop.jpg
bash script/archive_app.sh "$app" "$out/Preview.dmg"
```

正式版须使用新的输出目录并取消预览开关。确认发布提交后再创建分发镜像。

```bash
unset DRYLESS_PREVIEW
out="$(mktemp -d)"
DRYLESS_OUTPUT_DIR="$out" bash script/package_release.sh 0.3.0
app="$out/Dryless.app"
bash script/archive_app.sh "$app" "$out/Dryless-0.3.0-macOS-arm64.dmg"
```

脚本生成临时签名并校验应用。归档时只读挂载镜像并检查「应用程序」快捷方式，两步都拒绝覆盖现有输出。0.3.0 未经 Apple 公证，Gatekeeper 在测试中阻止了打开。分发前应单独核查 Developer ID 签名、公证和系统放行情况。应用包和镜像不要提交到 Git。

发布前还需在真机上核实正视、侧视、视线移动、遮挡、眼镜、失追、分辨率切换、休眠与锁屏，并检查菜单栏、全部提示音和完整的微休息周期。

## 离线评估

上面的模型检查使用[示例人像](../docs/readme-assets/README.md)、强制人脸缺失、黑帧和合成时间戳。照片路径后可追加目录参数，提供 256 份归一化眼区图对应的 Float32 文件 `synthetic.bin` 和 `reference.bin`。该检查不测量眨眼准确率。

可选 Eyeblink8 评估需要已获授权的本地数据集、Python、NumPy 和 OpenCV。将 `DATASET` 指向数据目录，沿用上方的 `app` 和 `out`。若没有使用相同片段与设置的 Windows 报告，请省略 `--windows "$WINDOWS_REPORT"`。输出文件名不能已存在。

```bash
python3 script/eyeblink8.py "$DATASET" --app "$app" --output "$out/mac.json" --windows "$WINDOWS_REPORT"
```

驱动沿用 Windows 提交 `e248085` 的 AVI 解码和标注规则，通过本地管道传入像素和时间戳，不打开相机或日常配置。从事件开始至结束后 150 毫秒，每个标注 ID 最多匹配一次。

## 更新检查与演示

正式版在应用窗口活跃时每 24 小时最多自动查询一次[最新正式版](https://api.github.com/repos/yuejianli-z/Dryless/releases/latest)。设置中可以关闭自动检查或手动检查。预览版只支持手动检查。只有正式标签、项目和下载地址匹配，且对应的 `Dryless-X.Y.Z-macOS-arm64.dmg` 已上传且非空，才提示更新。检查不发送画面或历史。由用户选择是否打开发布页，应用不会自行下载或安装更新。

制作文档截图时，用预览版主程序指定 `--readme-demo`、`--readme-demo-language zh` 或 `en`，再用 `--readme-demo-image` 指向[示例人像](../docs/readme-assets/README.md)。环境变量 `DRYLESS_DEMO_PAGE` 可选 `monitor`、`stats` 或 `settings`。演示使用临时历史和固定标记，关闭真实采集与更新检查。示例照片保存在应用包外。

[监测](../docs/images/macos/monitor-zh.png) · [统计](../docs/images/macos/stats-zh.png) · [设置](../docs/images/macos/settings-zh.png)

---

# Dryless for macOS 0.3.0

Dryless uses SwiftUI and AVFoundation on Apple silicon with macOS 14 or later. The window and menu bar share the camera, pause and sound controls. Choose English or Simplified Chinese and follow the system appearance or choose light or warm gray. New profiles start in warm gray.

## Monitoring

- Camera input stays in memory. Hiding the preview keeps detection running. Pausing reminders keeps the numeric history running. Muting silences automatic cues. Stopping the camera ends tracking and remembers the user's choice.
- MediaPipe Face Landmarker locates the face and both eyes. Pose, contour geometry and local contrast gate two registered 32×32 BGR eye crops. Accelerate evaluates Intel open-closed-eye-0001 with the original weights and (pixel − 127) / 255 normalization. The detector combines each score with eyelid motion and a separate baseline for each eye.
- The advanced detection interval is 1–5 frames (default 2). Motion can trigger extra samples. A clear, steady open view may reuse locations for less than 120 ms. Every such sample gets new scores. The diagnostics button and ⇧⌘D show immediate decisions, quality, scores and separate rates for sampling and landmark refresh. Control-Shift-D also works on Monitor. Diagnostics require a running camera and a visible preview. Hiding the preview hides the panel until the preview returns. Stopping the camera clears the selection. Settings shows the measured interval. A closed-eye frame means an analyzed sample.
- Hidden, repeatedly empty scenes use a motion check and periodic full probes. After 400 ms without a face, Selfie Segmenter Landscape checks presence. Two consistent votes are required. Presence alone advances only the microbreak clock. Loss of tracking immediately suspends automatic audio and resets the reminder clock after 750 ms.
- Each eye has its own baseline. A narrow opening can calibrate from strong bilateral open scores. Uncertain scores require a bilateral dip and recovery, which do not count as a blink. A blink counts on reopening. Auto can recheck two stable observations at a new angle within 250 ms. Manual gates require a minimum duration or 1–10 consecutive closed samples. A missing sample breaks the run. After a partial closure and brief occlusion, the reminder stays paused until the eyes reopen clearly or recover for 200 ms.
- The reminder clock advances only between open observations at most 250 ms apart. Closure or lost tracking stops automatic audio. At 800 ms the whole closure is discarded. The closed-eyes label requires two continuous seconds of deep bilateral closure after confirmed opening.
- Three reminder stages default to 8 seconds, then 5-second intervals. The strongest stage repeats. Polite, Sharp, Ding and Blip each have three sounds. After 20 minutes of presence the break prompt takes priority for up to 30 seconds. Its single sound requires confirmed open eyes.
- Live rates cover the last 60 seconds. The rate and minute chart require 30 valid seconds. A recorded zero remains distinct from missing data. Reports weight rates by tracked time. Stats supports date ranges, hour/day/week/month grouping, drill-down, legacy history and CSV export.

The packaged app uses MediaPipe Tasks 0.10.33 through a native C bridge. It works offline without Python. If face tracking cannot initialize, Vision provides a fallback with different geometry and upper-body detection. An unavailable eye model leaves geometry-only decisions. Missing or uncertain segmentation stays unconfirmed. The three pinned model files and accompanying notices live in [Resources](Sources/DrylessMac/Resources/README.md).

The app includes the project license and repository-wide third-party inventory under `Contents/Resources/ProjectNotices`. The inventory also lists dependencies used only by the Windows build.

Before distribution, verify front and side gaze, a moving gaze, occlusion, glasses, tracking loss, camera switching between resolutions, sleep and lock on real hardware. Verify the menu bar, all sounds and a full break cycle as well.

## Build and test

Use the Apple Swift toolchain on macOS. From the repository root run

```bash
cd macos
swift build --product DrylessMac
swift run DrylessCoreChecks
```

Core checks use synthetic observations, timestamps, release metadata and temporary stores. They cover gaze transitions, timing gates, sound decisions, rolling and fixed-minute denominators, weighted history, migration and settings.

Run `bash script/check_audio.sh` to replay 1,321 observations at 20 Hz with reminders enabled and disabled in separate temporary profiles. The test sets each player’s volume to zero. Both runs must retain seven blinks in memory and on disk. Add `--bulk` to preload 86,400 history rows. The test exercises scheduling and persistence, not human blink accuracy or audible output.

Audio preparation and playback run outside the main actor. Cancelling a cue invalidates pending playback. History writes, report reads and CSV exports share a serial background queue. Normal shutdown drains pending writes. Hourly charts follow local midnight boundaries, including both occurrences of a repeated hour.

For the full camera pipeline use a packaged app. A plain SwiftPM build has no embedded Tasks library. Packaging extracts just the arm64 library from the pinned distribution. Set `DRYLESS_MEDIAPIPE_WHEEL` to a local copy of `mediapipe-0.10.33-py3-none-macosx_11_0_arm64.whl` to package offline. Otherwise the packaging step downloads it from PyPI. The script checks the wheel, library, model and license digests before signing. The C declarations and ONNX offsets are version-specific.

For a separate preview, run the following from `macos/`.

```bash
out="$(mktemp -d)"
DRYLESS_PREVIEW=1 DRYLESS_OUTPUT_DIR="$out" bash script/package_release.sh 0.3.0
app="$out/Dryless Preview.app"
"$app/Contents/MacOS/DrylessMac" --model-check ../docs/readme-assets/shared/readme-demo-person-16x9-crop.jpg
bash script/archive_app.sh "$app" "$out/Preview.dmg"
```

The preview has its own bundle identifier and stores settings and history in `~/Library/Application Support/Dryless Preview`. Leave `DRYLESS_DATA_DIR` unset or point it to an empty test directory. The standard app uses `~/Library/Application Support/Dryless`. The development helper `script/build_and_run.sh` stages and opens a standard local build.

For a standard build, use a new output directory and omit `DRYLESS_PREVIEW`. The script ad-hoc signs and verifies the bundle for the host architecture. It refuses to replace an existing app. To create a distribution image after the release commit has been confirmed, run `bash script/archive_app.sh "$out/Dryless.app" "$out/Dryless-0.3.0-macOS-arm64.dmg"` with the signed app. The script verifies the mounted read-only image and the Applications shortcut. It refuses to overwrite an existing image. Install by dragging Dryless into Applications after quitting any running copy. Settings and history live outside the bundle. Verify Developer ID signing, notarization and Gatekeeper separately before public distribution.

Use [GitHub Releases](https://github.com/yuejianli-z/Dryless/releases) for published disk images. Keep generated apps and disk images outside version control. The shared license files live at the repository root. Paths to Windows resources in the notices are relative to `windows/`.

## Offline evaluation

The model check accepts an optional second directory with matching Float32 `synthetic.bin` and `reference.bin` files for 256 normalized crops. It uses a portrait, a forced missing-face observation, black frames and synthetic timestamps. These checks do not measure blink accuracy.

Developers with an authorized local Eyeblink8 dataset can run the following optional benchmark with Python, NumPy and OpenCV. The driver uses the same AVI decoding and annotation rules as Windows commit `e248085`. It sends pixels and timestamps over a local pipe to the packaged detector. The camera and profile remain unopened. Each ID matches once between its start and 150 ms after its end. The optional Windows report must use the same clips and settings. Output must be a new file.

```bash
python3 script/eyeblink8.py "$DATASET" --app "$app" --output "$out/mac.json" --windows "$WINDOWS_REPORT"
```

## Version checks and demo

Standard versioned builds can check the [official latest release](https://api.github.com/repos/yuejianli-z/Dryless/releases/latest) at most once per 24 hours automatically while the app window is active. Settings lets you opt out or check manually. Previews check only on request. The check requires a stable version tag, a matching project link and a nonempty, uploaded `Dryless-X.Y.Z-macOS-arm64.dmg` with the corresponding GitHub download URL before offering an update. It sends no camera input or history. Opening the release page is a user action. Dryless never downloads or installs an update.

For documentation, launch the preview executable with `--readme-demo`, `--readme-demo-language zh` or `en`, and `--readme-demo-image` followed by the path to the [credited portrait](../docs/readme-assets/README.md). Set `DRYLESS_DEMO_PAGE` to `monitor`, `stats` or `settings`. This mode uses a temporary history and a fixed overlay, disables camera acquisition and update checks, and keeps the portrait outside the app.

| Language | Monitor | Stats | Settings |
| --- | --- | --- | --- |
| 简体中文 | [监测](../docs/images/macos/monitor-zh.png) | [统计](../docs/images/macos/stats-zh.png) | [设置](../docs/images/macos/settings-zh.png) |
| English | [Monitor](../docs/images/macos/monitor-en.png) | [Stats](../docs/images/macos/stats-en.png) | [Settings](../docs/images/macos/settings-en.png) |
