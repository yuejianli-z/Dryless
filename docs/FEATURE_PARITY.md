# Dryless 0.3.0 shared behavior targets

This file defines the product behavior shared by the Windows and macOS apps.
Each platform may use its native window, navigation, typography, and control
patterns; the user-visible behavior below must remain equivalent.

## Privacy and storage

- Camera frames are processed locally in memory and are never uploaded or saved.
- Only settings and numeric minute-level blink history are stored locally.
- No API key, account, cloud service, or facial template is required.

## Camera, preview, alerts, and sound

These controls are independent:

| Control | Camera | Detection and history | Visual reminders | Sound |
| --- | --- | --- | --- | --- |
| Hide preview | running | running | unchanged | unchanged |
| Pause reminders | running | running | paused | paused |
| Stop camera | released | stopped | stopped | stopped |
| Mute | running | running | running | muted |

The app remembers the user's explicit camera choice. Stopping the camera clears
the preview and resets the active session. Sleep, lock, camera loss, permission
denial, and device errors must not be presented as normal monitoring.

Windows uses its notification-area tray and macOS uses its menu bar for opening
the app, camera control, pausing, sound, and quitting. Camera state is shared
between the main window and the system menu.

## Blink measurement

- A qualifying bilateral closure followed by reopening counts once. Automatic
  detection, a minimum dwell time, and 1–10 consecutive closed samples are
  alternatives. Failed frames interrupt the sample count. Never interpolate
  additional samples or include the reopening sample.
- Calibrate the two eyes separately. In Auto, a rapid change of gaze can
  interrupt calibration. Compare a recent bilateral dip to two consistent
  reopened readings from the new angle within 250 ms. Drop the candidate
  on tracking loss, a change of settings or expiry. This second check must
  never override a manual frame or duration requirement.
- Invalid eye detection and missing-face time do not count as valid observation.
- The live rate is a rolling 60-second rate:
  `blinks in valid intervals × 60 / valid eye-detection seconds`.
- A rate is shown only after at least 30 valid seconds in the window.
- Completed one-minute rhythm cells use the same denominator rule. A measured
  zero remains zero; missing data remains missing.
- History averages are weighted by recorded duration rather than averaging
  already-averaged display values.

## Reminders and sounds

- Count an open interval only between neighboring, valid, open-eye samples
  at most 250 ms apart. Use monotonic time. Silence the blink cue on closure
  or tracking loss. Preserve elapsed time and the escalation
  stage across short gaps without adding the missing interval.
- Reset on a confirmed blink, 800 ms of observed bilateral closure, 750 ms
  without a valid eye observation, pause/resume or a microbreak boundary.
  The first valid open sample starts a fresh interval after a reset.
  Blink counts and the live rate use separate observations. A missing sample
  alone never counts as a blink. The timing limits are application heuristics.
- When a reading is too ambiguous to establish that the eyes are open,
  hold the timer even if the blink did not qualify. Alternating closed and
  missing readings expire old progress after 1.55 seconds without a reliable
  open sample. After a short tracking loss, use the previous open levels
  to avoid recalibrating on closed eyes. Forget those levels after a
  continuous absence of 30 seconds.

- Blink reminders have exactly three stages: first, second, and stronger.
- Defaults are 8 seconds before stage one and 5 seconds between later stages.
  Stage three repeats at the interval until a blink or state change resets it.
- Four bundled themes are available: Polite, Sharp, Ding, and Blip. Selecting a
  theme previews stage one; **Preview all 3** plays all three stages in order.
- A single cancellable audio channel prevents overlapping reminders.
- Continuous detected presence triggers one microbreak prompt after 20 minutes.
  It has one fixed sound, temporarily takes priority over blink reminders, and
  does not interrupt blink measurement or numeric history.

## Monitor, statistics, and settings

- Monitor shows current camera/detection state, rolling rate, observed open-eye
  time, microbreak progress, recent minute rhythm, and short eye-care tips.
- Stats provides date ranges, hour/day/week/month aggregation, total blinks,
  recorded minutes, recorded days, weighted average rate, and CSV export.
- Settings controls reminder timing, the four sound themes, preview, resolution,
  advanced detection parameters, and English/Simplified Chinese language.
- Language changes text only; it must not shift the stable control layout.
- Automatic hover tooltips are not used for information already visible in the UI.

## Cross-platform acceptance

Both apps must preserve the same three reminder stages, 20-minute microbreak,
valid-time rate formula, local history semantics, sound families, camera/privacy
boundary, and bilingual terminology. Camera accuracy and platform packaging must
be verified on the corresponding operating system and hardware.

---

# Dryless 0.3.0 双平台功能目标

Windows 与 macOS 保持相同的产品逻辑，同时各自采用符合系统习惯的窗口、导航、
字体和控件。两端共同遵循以下规则：摄像头画面只在本机内存中分析，不上传也不
保存；本地只保留设置和按分钟记录的数值历史。

- 隐藏预览、暂停提醒、静音和关闭摄像头是四个独立操作。
- 双眼闭合达到条件再睁开计一次。支持自动判断、最短时长或连续闭眼 1–10 个有效采样帧。丢帧中断连续闭眼帧数，无效识别时间不进入频率分母。
- 左右眼分别校准。快速转头时，自动模式会用 250 毫秒内新角度连续两次稳定的睁眼读数复核刚才的双眼收拢动作。丢失追踪、更改设置或超时就放弃复核。手动帧数与时长模式仍须满足用户设定的条件。
- 提醒只累计相邻两次均有效睁眼且相隔不超过 250 毫秒的时间。闭眼或丢失追踪立即停止眨眼提示，短暂丢帧期间停表，恢复后不补时、不重复播放同一档。
- 确认眨眼、持续闭眼 800 毫秒、连续 750 毫秒没有有效眼部读数、切换暂停或进入及退出微休息时，重新计时。恢复后从首个有效睁眼样本开始。缺帧不会自动补记眨眼。
- 无法确认睁眼时暂停计时。闭眼与缺帧交替出现时，连续 1.55 秒没有可信的睁眼信号就清除旧计时。短暂丢失追踪后用上次的睁眼读数防止把闭眼学成睁眼，连续离开 30 秒后清除该参考。
- 实时频率按最近 60 秒内“有效区间眨眼数 × 60 ÷ 有效眼部识别秒数”计算，
  有效识别不足 30 秒时不显示频率。
- 固定分钟节律使用相同分母规则；真实零值与缺测严格区分。
- 眨眼提醒只有首次、再次、加强三档；默认 8 秒首次、5 秒递进，加强档持续重复。
- 内置 Polite、Sharp、Ding、Blip 四套三档声音；切换音色试听首档，试听三档按
  顺序播放全部三级。
- 连续识别到用户在场 20 分钟后触发一次微休息；微休息优先于眨眼提醒，但检测
  与数值记录继续。
- 监测、统计、设置三大模块，以及 CSV、本地历史、中英文切换和系统托盘或菜单栏
  快捷控制，在两端保持功能对应。
- 自动悬停黑框不承载界面中已经明确显示的信息。
