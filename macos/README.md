# Dryless · macOS 开发指南 / macOS development guide

[构建 / Build](#build) · [打包 / Package](#package) · [离线验证 / Checks](#checks) · [文档截图 / Screenshots](#screenshots) · [启动与隐私 / Privacy](#privacy) · [监测 / Monitoring](#monitoring)

适用于搭载 Apple 芯片、运行 macOS 14 或以上版本的 Mac。日常使用请从 [GitHub 正式版](https://github.com/yuejianli-z/Dryless/releases/latest) 下载 DMG，退出正在运行的 Dryless 后，将应用拖入「应用程序」。设置和历史保存在应用包外。

Requires Apple silicon and macOS 14 or later. For everyday use, download the DMG from [GitHub Releases](https://github.com/yuejianli-z/Dryless/releases/latest). Quit any running copy and drag Dryless into Applications. Settings and history live outside the app bundle.

<a id="build"></a>

## 构建与回归测试 / Build and regression tests

使用 Apple Swift 工具链，从仓库根目录开始。后面的命令都在 `macos/` 目录运行。

Use Apple’s Swift toolchain. Start at the repository root and run subsequent commands from `macos/`.

```bash
cd macos
swift build --product DrylessMac
swift run DrylessCoreChecks
bash script/check_audio.sh
bash script/check_audio.sh --bulk
bash script/check_preview.sh
```

- 核心检查用合成数据、模拟时间和临时存储验证视线变化、计时、提醒、有效时长、加权历史、迁移、相机中断、离线策略和保留期。
- 音频测试以 20 Hz 回放 1,321 次观测，分别关闭和开启音效，播放器音量为零。两组都应在内存和磁盘中保留 7 次眨眼。`--bulk` 预载 86,400 条历史。另检查停存和清空的分钟在恢复保存后不会回显。该测试不评估听感或真人准确率。
- 预览检查使用临时配置、合成数据和模拟更新服务。标准应用和 `script/build_and_run.sh` 会用日常配置。

Core checks use synthetic input, timestamps and temporary stores to test gaze changes, timing, reminders, tracked time, weighted history, migration, camera interruptions, offline behavior and retention. The audio test replays 1,321 observations at 20 Hz with cues off and on in separate profiles. Player volume stays at zero. Both runs must retain seven blinks in memory and on disk. `--bulk` preloads 86,400 history rows. Checks also cover cleared or unsaved minutes resurfacing after saving resumes. These tests do not assess audible output or human accuracy. Preview checks use temporary profiles and a mock update service. The standard app and `script/build_and_run.sh` use the regular profile.

<a id="package"></a>

## 打包 / Packaging

普通 SwiftPM 构建不含 MediaPipe Tasks 动态库。完整检测流程需要打包。标准构建默认从 PyPI 下载指定的 wheel。离线打包时，请把环境变量 `DRYLESS_MEDIAPIPE_WHEEL` 设置为本机 `mediapipe-0.10.33-py3-none-macosx_11_0_arm64.whl` 的完整路径。脚本只提取 arm64 动态库，并在签名前校验 wheel、动态库、模型和许可文件。C 接口声明和 ONNX 数据偏移依赖指定版本。运行应用无需 Python。

A plain SwiftPM build omits the MediaPipe Tasks library. Package the app for the full camera pipeline. Standard packaging downloads the pinned wheel from PyPI unless you export `DRYLESS_MEDIAPIPE_WHEEL` with the absolute path to the local wheel named above. The script extracts only the arm64 library and verifies the wheel, library, model and license digests before signing. C declarations and ONNX offsets are version-specific. The app runs without Python.

### 标准版 / Standard build

```bash
unset DRYLESS_PREVIEW
out="$(mktemp -d)"
DRYLESS_OUTPUT_DIR="$out" bash script/package_release.sh 0.3.1
app="$out/Dryless.app"
bash script/archive_app.sh "$app" "$out/Dryless-0.3.1-macOS-arm64.dmg"
```

归档脚本只读挂载 DMG，核对签名、arm64 架构和「应用程序」快捷方式。两个脚本都拒绝覆盖已有输出。默认签名为临时签名，未经 Apple 公证，Gatekeeper 可能阻止打开。Developer ID、公证和系统放行须分别核实。请通过 [GitHub Releases](https://github.com/yuejianli-z/Dryless/releases) 分发确认过的版本，勿提交应用包或镜像。

The archive script mounts the DMG read-only and verifies signatures, arm64 binaries and the Applications shortcut. Both scripts refuse to replace existing outputs. The default ad hoc signature does not include Apple notarization. Gatekeeper may block the app. Verify Developer ID signing, notarization and Gatekeeper separately. Distribute confirmed builds via [GitHub Releases](https://github.com/yuejianli-z/Dryless/releases) and keep generated apps and images out of Git.

### 禁用摄像头的预览版 / Camera-free preview

必须先设置本地 wheel 路径。使用独立的应用标识和临时合成记录。此构建排除了相机采集、权限申请和登录项注册，忽略 `DRYLESS_DATA_DIR`，正常退出时清理示例文件。

Set the local wheel path first. This build uses a dedicated bundle identifier and a temporary synthetic profile. It excludes capture, permission requests and login registration, ignores `DRYLESS_DATA_DIR` and removes sample files on normal exit.

```bash
preview_dir="$(mktemp -d)"
DRYLESS_PREVIEW=1 DRYLESS_OUTPUT_DIR="$preview_dir" bash script/package_release.sh 0.3.1
preview="$(find "$preview_dir" -maxdepth 1 -type d -name 'Dryless Preview*.app' -print -quit)"
"$preview/Contents/MacOS/DrylessMac" --verify-camera-free
bash script/archive_app.sh "$preview" "$preview_dir/Dryless-0.3.1-Preview-macOS-arm64.dmg"
```

自检会打开、关闭并重开 SwiftUI 窗口，在进程内模拟休眠与唤醒。也可手动打开预览应用试用。

The check opens, closes and reopens the SwiftUI window and simulates sleep and wake inside the process. Open the preview app directly for interactive tests.

<a id="checks"></a>

## 离线评估 / Offline evaluation

在上面的标准构建完成后，沿用 `app` 和 `out` 变量。模型检查使用[示例人像](../docs/readme-assets/README.md)、强制人脸缺失、黑帧和合成时间戳。可在照片路径后追加一个目录，内含 256 份归一化眼区样本的 Float32 文件 `synthetic.bin` 和 `reference.bin`。这些检查不衡量真人眨眼准确率。

Use `app` and `out` from the standard build above. The model check uses the [credited portrait](../docs/readme-assets/README.md), forced face loss, black frames and synthetic timestamps. An optional second directory argument supplies matching Float32 `synthetic.bin` and `reference.bin` files for 256 normalized crops. These checks do not measure human blink accuracy.

```bash
portrait="$PWD/../docs/readme-assets/shared/readme-demo-person-16x9-crop.jpg"
"$app/Contents/MacOS/DrylessMac" --model-check "$portrait"
```

可选的 Eyeblink8 测试需要合法取得的本地数据集、Python、NumPy 和 OpenCV。将 `DATASET` 指向数据目录。只有使用相同片段和设置的 Windows 报告才可比较，没有报告时省略 `--windows "$WINDOWS_REPORT"`。请使用新的输出文件。

The optional Eyeblink8 benchmark requires an authorized local dataset, Python, NumPy and OpenCV. Point `DATASET` to the dataset folder. Omit `--windows "$WINDOWS_REPORT"` unless the Windows report uses the same clips and settings. Choose a new output file.

```bash
python3 script/eyeblink8.py "$DATASET" --app "$app" --output "$out/mac.json" --windows "$WINDOWS_REPORT"
```

驱动通过本地管道传入像素和时间戳，不打开摄像头或日常配置。AVI 解码与标注遵循 Windows 提交 `e248085` 的规则。每个标注 ID 从起始到结束后 150 毫秒最多匹配一次。

The driver sends pixels and timestamps through a local pipe without opening the camera or regular profile. It follows the AVI decoding and annotation rules in Windows commit `e248085`. Each ID matches once from its start through 150 ms after its end.

<a id="screenshots"></a>

## 文档截图 / Documentation screenshots

使用标准应用的演示入口。禁用摄像头的预览构建不解析这些参数。通过 `DRYLESS_DEMO_PAGE` 选择 `monitor`、`stats` 或 `settings`，语言选择 `zh` 或 `en`。演示使用临时历史和固定标记，关闭真实采集与更新检查。照片保存在应用包外。

Use the standard app’s demo entry point. The camera-free preview build does not parse these flags. Choose `monitor`, `stats` or `settings` and language `zh` or `en`. Demo mode uses temporary history and a fixed overlay, with camera acquisition and updates disabled. Keep the portrait outside the app.

```bash
DRYLESS_DEMO_PAGE=monitor "$app/Contents/MacOS/DrylessMac" --readme-demo \
  --readme-demo-language zh \
  --readme-demo-image "$PWD/../docs/readme-assets/shared/readme-demo-person-16x9-crop.jpg"
```

| 语言 / Language | 监测 / Monitor | 统计 / Stats | 设置 / Settings |
| --- | --- | --- | --- |
| 简体中文 | [监测](../docs/images/macos/monitor-zh.png) | [统计](../docs/images/macos/stats-zh.png) | [设置](../docs/images/macos/settings-zh.png) |
| English | [Monitor](../docs/images/macos/monitor-en.png) | [Stats](../docs/images/macos/stats-en.png) | [Settings](../docs/images/macos/settings-en.png) |

<a id="privacy"></a>

## 启动与隐私 / Startup and privacy

- **登录与后台。** 登录自启默认关闭。正常使用时首次成功追踪双眼后，应用在前台询问一次。系统状态由 [SMAppService](https://developer.apple.com/documentation/servicemanagement/smappservice) 提供。若需要批准，请到系统设置的登录项处理。手动启动显示窗口，登录启动默认留在菜单栏。可分别调整后台启动与关窗后继续运行。选择「退出 Dryless」结束进程。
- **摄像头。** 默认记住上次选择，新配置首次启动时关闭。切回「记住上次」会沿用当时的状态，之后跟随手动开关。还可以选择始终关闭或自动开启。首次授权须手动开启摄像头。自动启动和恢复不会请求权限。锁屏默认释放摄像头，休眠与切换用户始终暂停采集。启用恢复后，只有中断前正在监测且所有中断都已解除时才会继续。
- **历史。** 默认永久保存。也可保留含今天在内的 30 或 90 个本地自然日。停存后监测与提醒继续，重新启用后从下个完整分钟开始保存。缩短保留期或清空历史前须确认，范围包含迁移备份。清空历史保留设置和已导出的 CSV。
- **离线和更新。** 离线模式默认关闭。启用后会取消应用的更新检查并禁用外链。预览和演示同样禁用自动与手动检查。正式版允许在设置中手动检查或关闭自动检查。自动检查每 24 小时最多一次，菜单栏运行时也适用。[官方最新发布](https://api.github.com/repos/yuejianli-z/Dryless/releases/latest) 必须有正式标签、匹配的项目和下载地址、已上传且非空的 `Dryless-X.Y.Z-macOS-arm64.dmg`，才会提示更新。检查不发送画面和历史。打开发布页由用户决定，应用不代为下载安装。第三方库和系统的网络行为未单独审计。

- **Login and background.** Launch at login is off by default. Dryless offers it once in the foreground after successful tracking. It reads [SMAppService](https://developer.apple.com/documentation/servicemanagement/smappservice) status. Approve the login item in System Settings if prompted. Manual launch shows a window. Login launch defaults to the menu bar. Adjust background launch and closing behavior independently. Choose **Quit Dryless** to exit.
- **Camera.** Remember Last starts off for a new profile. Switching back to it keeps the current state and follows later manual changes. Always Off and Auto Start override it. Start manually to grant access. Automatic launches and resumes never ask for permission. Locking releases the camera by default. Sleep and user switching always suspend capture. Resume applies only to previously active monitoring once all interruptions end.
- **History.** Saving is on indefinitely by default. The 30- and 90-day options include today in local time. Monitoring and reminders continue while saving is off. Saving resumes at the next full minute. Shortening retention or clearing history requires confirmation and covers migration backups. Clearing leaves settings and exported CSVs intact.
- **Offline mode and updates.** Offline mode defaults to off. It cancels update checks and blocks external links. Previews and demos also disable both manual and automatic checks. Standard builds offer manual checks and an opt-out in Settings. Automatic checks run at most once per 24 hours, including menu-bar use. The [official latest release](https://api.github.com/repos/yuejianli-z/Dryless/releases/latest) must have a stable tag, matching project and download URLs and a nonempty, uploaded `Dryless-X.Y.Z-macOS-arm64.dmg`. Checks send no camera input or history. The user chooses whether to open the release page. Dryless never downloads or installs updates. Third-party libraries and OS networking have not been independently audited.

<a id="monitoring"></a>

## 监测与诊断 / Monitoring and diagnostics

应用使用 SwiftUI 和 AVFoundation，支持简体中文、英文及跟随系统、浅色、暖灰三种外观。新配置默认暖灰。窗口与菜单栏共享控制状态。隐藏预览后继续监测，暂停提醒后仍统计眨眼，静音关闭自动音效，关摄像头结束监测。画面只在内存中处理。

- **本地模型。** MediaPipe Tasks 0.10.33 经 C 接口调用 Face Landmarker。姿势、轮廓和局部对比度用于筛选左右眼各 32×32 的 BGR 图像。Accelerate 用原始权重和 `(pixel − 127) / 255` 计算 Intel open-closed-eye-0001 评分，再结合眼睑运动和各眼基线。人脸模型初始化失败时改用 Vision 几何与上身检测。眼部模型不可用时只用几何判定，分割失败或不确定时不确认在场。
- **诊断。** 每 1–5 帧分析一次，默认 2 帧。运动可触发额外采样。稳定睁眼时可在 120 毫秒内复用位置，每次都重新评分。闭眼帧指已分析的样本。设置显示实测间隔。监测页的诊断按钮、⇧⌘D 或 Control-Shift-D 显示判定、质量、分数和采样与关键点刷新速率。须开启摄像头和预览。隐藏预览时面板暂时隐藏，关闭摄像头后清除选择。
- **识别与计时。** 隐藏且持续无人的画面用运动检测和周期性完整检查。连续 400 毫秒未见人脸后，Selfie Segmenter Landscape 需要两次一致结果才确认在场，只推进微休息时钟。失追立即暂停自动音效，750 毫秒后重置提醒计时。仅相隔不超过 250 毫秒的可靠睁眼样本计时。闭眼暂停音效，持续 800 毫秒时剔除整段闭眼时长。确认睁眼后双眼深闭 2 秒才显示闭眼状态。
- **眨眼判定。** 眼裂较窄时可用双眼高睁眼分数校准。分数存疑时先观察双眼收拢和恢复，校准动作不计数。眨眼在重新睁开时计数。自动模式可在 250 毫秒内用新角度的两次稳定读数复核。手动模式要求最短时长或连续 1–10 个闭眼样本，缺样即中断。部分闭合后短暂受遮挡时，提醒保持暂停，直到明确睁眼或恢复满 200 毫秒。
- **提醒。** 默认 8 秒后首次提醒，每隔 5 秒升级一档，最强档重复。Polite、Sharp、Ding、Blip 各有三档。连续在场 20 分钟后优先显示最长 30 秒的微休息提示，仅在确认睁眼时播放一次提示音。
- **统计。** 最近 60 秒内至少有 30 秒有效追踪才显示频率。休息时停止累计有效时长。距 30 秒不超过 `1e-8` 秒的时长按 30 秒计算，29.999 秒仍不足。连续 3 秒无可用视频帧才判定断连，未见人脸和推理间隔本身不会触发。历史按有效时间加权，支持日期范围、时日周月分组、下钻、旧记录和 CSV 导出。

Dryless uses SwiftUI and AVFoundation with Simplified Chinese and English. Choose System, Light or Warm Gray. New profiles default to Warm Gray. Window and menu bar controls stay in sync. Hiding the preview keeps detection running. Pausing reminders keeps counting blinks. Muting silences automatic cues. Stopping the camera ends tracking. Camera input stays in memory.

- **Local models.** A native C bridge runs MediaPipe Tasks 0.10.33 Face Landmarker. Pose, contour geometry and local contrast gate two aligned 32×32 BGR eye crops. Accelerate evaluates Intel open-closed-eye-0001 with original weights and `(pixel − 127) / 255` normalization. Per-eye baselines and eyelid motion complement the scores. Vision provides fallback geometry and upper-body detection if face tracking fails to initialize. Missing eye weights leave geometry-only decisions. Failed or uncertain segmentation leaves presence unconfirmed.
- **Diagnostics.** The interval is 1–5 frames, default 2. Motion may trigger extra samples. Stable open eyes may reuse locations for under 120 ms with new scores each time. A closed frame is an analyzed sample. Settings shows the measured interval. The Monitor diagnostics button, ⇧⌘D or Control-Shift-D shows decisions, quality, scores, sampling and landmark refresh rates. A running camera and visible preview are required. Hiding the preview hides the panel until it returns. Stopping capture clears the selection.
- **Timing.** Hidden, repeatedly empty scenes use motion checks and periodic full probes. After 400 ms without a face, Selfie Segmenter Landscape needs two consistent votes. Presence alone advances only the break clock. Tracking loss stops automatic audio immediately and resets the reminder clock after 750 ms. Only valid open observations at most 250 ms apart advance it. Closure stops audio. At 800 ms the entire closure is excluded. The closed-eyes label requires two seconds of deep bilateral closure after confirmed opening.
- **Blink decisions.** Strong bilateral open scores can calibrate a narrow opening. Uncertain scores require a bilateral dip and recovery for calibration, which adds no blink. Count on reopening. Auto can recheck two stable observations at a new angle within 250 ms. Manual gates use minimum duration or 1–10 consecutive closed samples. A missing sample breaks the run. Brief occlusion after partial closure holds reminders until clear reopening or 200 ms of recovery.
- **Reminders.** The first cue defaults to 8 seconds with 5-second intervals and a repeating strongest stage. Polite, Sharp, Ding and Blip each have three stages. After 20 minutes of presence, the break prompt takes priority for up to 30 seconds. A single sound requires confirmed open eyes.
- **Statistics.** A rolling rate needs 30 valid seconds within the last 60. Rest stops exposure accrual. Durations within `1e-8` seconds of 30 normalize to 30 in both rolling and minute checks. A 29.999-second sample remains ineligible. Three continuous seconds without a usable frame indicate disconnection, independently of face tracking and inference intervals. History supports weighted rates, date ranges, hourly through monthly grouping, drill-down, legacy records and CSV export.

### 图表与性能 / Charts and performance

监测和统计共用单行节律图，自动或手动选择 15、30、60 分钟。切换不影响历史范围、气泡图或 CSV。柱高按最近 60 分钟统一缩放，量程上限至少 30 次/分。柱顶 4 pt 色标、图例、圆环和气泡均按原始频率着色。深浅主题共用 sRGB 色阶节点 `0, 1, 3, 4.5, 6, 7.5, 9, 11, 12, 15, 20`。颜色在 20 封顶，圆环在 40 满圈。真零有数字、色标和圆环起点。缺失为空心，可选中查看。格宽至少 18 pt 且容得下时显示至多一位小数，否则取整。详情保留一位小数。窗口均值为合格分钟的眨眼总次数乘 60 除以总有效秒数。均值和详情中，小于 0.1 的正值显示为 `<0.1`，零显示为 `0.0`。

Monitor and Stats share a single row with automatic or manual 15-, 30- and 60-minute views. Changing it leaves history, bubbles and CSV scope unchanged. Bars scale across the latest 60 minutes with a minimum ceiling of 30 blinks/min. The 4-point tips, legend, ring and bubbles use unrounded rates and the same sRGB stops listed above in both themes. Color caps at 20 and the ring at 40. Zero shows a number, color mark and ring origin. Missing outlines are selectable. Cells at least 18 points wide show up to one decimal if space permits, otherwise rounded integers. Details retain one decimal. The window average is 60 times total blinks divided by valid seconds across qualifying minutes. Averages and details show small positive rates as `<0.1` and zero as `0.0`.

音频准备和播放在主执行器外进行，取消提醒会让待播放请求失效。历史写入、报告读取和 CSV 导出共用串行后台队列，正常退出时完成待写入任务。小时图遵循本地午夜，保留夏令时切换的重复小时。

Audio preparation and playback run off the main actor. Cancellation invalidates pending cues. A serial background queue handles history writes, report reads and CSV exports. Normal shutdown drains pending writes. Hourly charts follow local midnight boundaries and retain both occurrences of a repeated hour.

### 分发前检查 / Distribution checks

真机检查包括正视、侧视、视线移动、遮挡、眼镜、失追、分辨率切换、休眠、锁屏、菜单栏、所有提示音和完整微休息周期。请核对[模型与许可](Sources/DrylessMac/Resources/README.md)和包内 `Contents/Resources/ProjectNotices` 的仓库许可与第三方清单。清单包含 Windows 专用项，相关路径以 `windows/` 为根目录。

Test forward and side gaze, gaze movement, occlusion, glasses, lost tracking, resolution changes, sleep, lock, menu bar controls, all sounds and a full break cycle on hardware. Check the [models and licenses](Sources/DrylessMac/Resources/README.md) and repository notices under `Contents/Resources/ProjectNotices`. The inventory includes Windows-only dependencies with paths relative to `windows/`.
