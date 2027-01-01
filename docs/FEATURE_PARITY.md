# Dryless 0.3.0 双平台功能目标

Windows 与 macOS 保持相同的产品逻辑，同时各自采用符合系统习惯的窗口、导航、
字体和控件。两端共同遵循以下规则：摄像头画面只在本机内存中分析，不上传也不
保存；本地只保留设置和按分钟记录的数值历史。

- 隐藏预览、暂停提醒、静音和关闭摄像头是四个独立操作。
- 优先检测人脸，侧视时眼部读数可靠则显示“侧视监测中”。持续未识别到人脸时才低频检测人形，区分“正在确认在场状态”“在场，未见正脸”和“未检测到人”。仅确认有人在场时，微休息继续计时，这段时间不计入眨眼监测的有效时长。
- 监测界面、提醒和统计共用每次识别的状态。左右眼分别校准。初始开度很低时，等待双眼同步闭合再恢复，校准动作不计眨眼。
- 双眼闭合达到条件再睁开计一次。支持自动判断、最短时长或连续闭眼 1–10 个有效采样帧。丢帧中断连续闭眼帧数，无效识别时间不进入频率分母。
- 刚闭眼即停止提醒。正常眨眼期间状态保持稳定，确认睁开后保留这段有效时间。闭眼持续 800 毫秒就从有效时长中剔除整段闭眼时间。长闭眼后睁眼或闭眼后丢失追踪，清除旧计时，不补记眨眼。
- 只有先确认睁眼，随后连续 2 秒可靠识别到双眼深度闭合，才显示“双眼已闭合”。人脸可见但眼部读数持续不可靠时，显示“等待恢复”。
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
- 连续识别到用户在场 20 分钟后触发一次微休息。微休息优先于眨眼提醒，检测与数值记录继续。微休息音只在确认睁眼时播放，闭眼或失去追踪立即停音，恢复后不补播。
- 监测、统计、设置三大模块，以及 CSV、本地历史、中英文切换和系统托盘或菜单栏
  快捷控制，在两端保持功能对应。
- 数字等宽并固定小数点。睁眼时间显示到十分之一秒，确认眨眼立即归零。微休息倒计时每秒更新一次。持续追踪时，最近 60 秒的频率读数每秒最多更新两次，首次有值或失去有效数据时立即切换。Windows 进度条每秒刷新 20 次，圆环在 200 毫秒内平滑过渡。页面不可见时停动画。界面刷新节奏不改变检测、提醒或统计。
- 自动悬停黑框不承载界面中已经明确显示的信息。

针对 [#3](https://github.com/yuejianli-z/Dryless/issues/3)，请用真机分别验证正视、看向屏幕左右两侧和视线切换中的眨眼。单纯侧视不应计为眨眼。调低闭眼比例阈值后复测，并检查手动设置的连续帧数或最短时长是否仍然生效。Windows 的对照用例见 [侧视测试](../windows/tests/test_issue3_side_gaze.py)。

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

- Check for a face first. Show **Side-view monitoring** when eye readings
  remain reliable at an angle. Run a low-frequency person check only after
  sustained face loss. **Present, no clear face** keeps the microbreak clock
  running without adding valid blink tracking time. Distinguish
  **Checking presence** from **No person detected**.
- Give the timer, history and monitor one shared observation per sample.
  A blink is an event on reopening. An uncertain reading is never proof of
  closure. While calibrating, learn each eye's open level from stable readings.
  For very low readings require a bilateral dip and recovery before arming.
  A calibration gesture never counts as a blink.
- Stop cues immediately on closure. At 800 ms of continuous closure, exclude
  the entire interval from valid tracking time. Reopening starts fresh without
  a blink. Discard pending time on tracking loss. A verified short blink
  retains its tracked time across minute edges and keeps the status steady.
- Show **Eyes closed** only after confirmed open eyes followed by 2 continuous
  seconds of reliable, deep closure of both eyes. If a face remains visible
  but eye readings stay uncertain, show **Waiting to resume**.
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
  If tracking disappears after closure, discard the old timer without
  inventing a blink. The timing limits are application heuristics.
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
  does not interrupt blink measurement or numeric history. Play the sound
  only on confirmed open eyes. Stop it on closure or loss of tracking and
  do not replay it on return.

## Monitor, statistics, and settings

- Monitor shows current camera/detection state, rolling rate, observed open-eye
  time, microbreak progress, recent minute rhythm, and short eye-care tips.
- Keep changing digits aligned. Show open-eye time in tenths of a second,
  reset immediately on a confirmed blink, and update the break countdown
  once a second. Limit changes to the visible 60-second rate to twice a
  second while tracking. Show the first valid rate and clear unavailable
  data immediately. The Windows progress bar runs at 20 frames per second
  and the ring eases to a new value over 200 ms. Stop animations offscreen.
  Display timing must never affect detection, reminders or stored values.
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

For [issue #3](https://github.com/yuejianli-z/Dryless/issues/3), check blinks
after looking straight ahead, to either edge of the display, and during a
change of gaze. Confirm that looking sideways alone does not count as a blink.
Repeat with a strict closure threshold and verify that manual frame and time
limits still apply. The Windows reference cases are in
[`test_issue3_side_gaze.py`](../windows/tests/test_issue3_side_gaze.py).

---
