import DrylessCore
import SwiftUI

struct MonitorView: View {
    @ObservedObject var controller: AppController

    var windowVisible = true
    @Environment(\.scenePhase) private var phase
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var display = ReadingClock()
    @State private var reading: Double?
    @State private var displayedStamp: Double?
    private var ticking: Bool {
        windowVisible && phase != .background && !reduceMotion && controller.readmeDemo == nil &&
            controller.observation?.result.eyeOpen == true && controller.snapshot.noBlinkSeconds != nil
    }
    private var elapsed: Double? {
        guard let value = controller.snapshot.noBlinkSeconds else { return nil }
        return displayedStamp == controller.readingStamp ? reading ?? value : value
    }

    private let gap: CGFloat = 16

    var body: some View {
        GeometryReader { proxy in
            VStack(spacing: gap) {
                HStack(alignment: .top, spacing: gap) {
                    cameraPanel
                        .frame(width: min(480, max(260, (proxy.size.width - 3 * gap) * 0.54)))
                    statusPanel
                }
                .frame(maxHeight: .infinity)
                BlinkRhythmPanel(records: controller.snapshot.recentMinutes, language: controller.language,
                                 window: $controller.rhythmWindow)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .padding(16)
        }
        .task(id: ticking ? controller.readingStamp : nil) {
            let stamp = controller.readingStamp
            let now = ProcessInfo.processInfo.systemUptime
            display.sync(elapsed: controller.snapshot.noBlinkSeconds, count: controller.snapshot.totalBlinks,
                         stamp: stamp, now: now, running: ticking)
            displayedStamp = stamp
            reading = display.read(at: now)
            guard ticking && now-stamp < 0.10 else { return }
            for _ in 0..<2 {
                do { try await Task.sleep(for: .milliseconds(50)) } catch { return }
                guard !Task.isCancelled, stamp == controller.readingStamp else { return }
                reading = display.read(at: ProcessInfo.processInfo.systemUptime)
            }
        }
    }

    private var cameraPanel: some View {
        AppCard(spacing: 12, fillsHeight: true) {
            SectionHeader(
                title: controller.cameraFree ? copy(zh: "模拟监测", en: "Sample session") :
                    copy(zh: "实时监测", en: "Live monitor"),
                subtitle: cameraSubtitle
            )

            #if DRYLESS_CAMERA_FREE
            VStack(spacing: 10) {
                Image(systemName: "video.slash").font(.system(size: 28, weight: .light)).foregroundStyle(.secondary)
                Text(copy(zh: "仅使用模拟记录", en: "Synthetic records only"))
                    .font(.headline)
                Text(copy(zh: "试用版不会打开摄像头或请求权限。", en: "No camera access or permission prompts."))
                    .font(.callout)
                    .foregroundStyle(.secondary)
                    .multilineTextAlignment(.center)
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .panelSurface(inset: true)
            #else
            CameraPreviewView(
                feed: controller.camera.preview,
                state: controller.camera.state,
                primaryState: controller.primaryState,
                language: controller.language,
                previewVisible: controller.settingsStore.settings.previewVisible,
                aspectRatio: cameraAspectRatio,
                onCameraAction: controller.toggleCamera
            )
            .frame(maxWidth: .infinity, maxHeight: .infinity)

            #endif

            HStack(spacing: 0) {
                CompactMetric(
                    title: L10n.text("session_blinks", controller.language),
                    value: "\(controller.snapshot.totalBlinks)",
                    systemImage: nil,
                    brandEyeState: controller.menuBarEyeState,
                    tint: .primary
                )
                metricDivider
                CompactMetric(
                    title: copy(zh: "当前频率", en: "Current rate"),
                    value: Formatters.optionalRate(controller.snapshot.blinkRate),
                    unit: copy(zh: " 次/分", en: "/min"),
                    systemImage: "speedometer",
                    tint: .primary
                )
                metricDivider
                CompactMetric(
                    title: copy(zh: "持续睁眼", en: "Eyes open"),
                    value: elapsed.map(Formatters.seconds) ?? "-",
                    systemImage: "timer",
                    tint: controller.snapshot.alertLevel == nil ? .primary : BrandPalette.warning
                )
                metricDivider
                CompactMetric(
                    title: copy(zh: "本次使用", en: "Session time"),
                    value: Formatters.duration(controller.snapshot.sessionDuration),
                    systemImage: "clock",
                    tint: .primary
                )
            }
            .frame(height: 58)

        }
    }

    @ViewBuilder
    private var statusPanel: some View {
        if controller.cameraFree {
            AppCard(spacing: 16, fillsHeight: true) {
                HStack(spacing: 18) {
                    RateRingView(rate: controller.snapshot.blinkRate, language: controller.language, size: 94, visible: windowVisible)
                    VStack(alignment: .leading, spacing: 7) {
                        Text(copy(zh: "最近 60 秒", en: "Last 60 seconds")).font(.headline)
                        let count = controller.snapshot.rollingBlinks
                        let seconds = Int(controller.snapshot.rollingValidSeconds)
                        Text(copy(zh: "\(count) 次眨眼 · \(seconds) 秒有效",
                                  en: "\(count) blinks · \(seconds) s valid"))
                            .font(.callout.monospacedDigit())
                        Text(copy(zh: "模拟数据", en: "Sample data"))
                            .font(.caption).foregroundStyle(.secondary)
                    }
                }
                .padding(.horizontal, 4)
                .frame(maxHeight: .infinity)
                Divider()
                reminderProgressLines
                EyeCareTipCarousel(language: controller.language, pausesAutomatically: !windowVisible)
                    .frame(maxHeight: .infinity, alignment: .bottom)
            }
        } else {
            ScrollView {
                liveStatus
            }
            .scrollBounceBehavior(.basedOnSize)
            .frame(maxWidth: .infinity)
            .panelSurface()
        }
    }

    private var liveStatus: some View {
        VStack(alignment: .leading, spacing: 11) {
            HStack(spacing: 18) {
                RateRingView(
                    rate: controller.snapshot.blinkRate,
                    language: controller.language,
                    size: 90, visible: windowVisible
                )

                VStack(alignment: .leading, spacing: 8) {
                    Label(
                        controller.primaryState.title(language: controller.language),
                        systemImage: controller.primaryState.systemImage
                    )
                    .font(.title3.weight(.semibold))
                    .foregroundStyle(controller.primaryState.tint)

                    Text(statusDetail)
                        .font(.callout)
                        .foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)

                    Text(copy(zh: "参考范围 15–20 次/分钟", en: "Reference 15–20/min"))
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            .frame(maxWidth: .infinity)

            actionBanner

            VStack(alignment: .leading, spacing: 8) {
                HStack {
                    Text(copy(zh: "检测信号", en: "Detection signals"))
                        .font(.headline)
                    Spacer()
                    Button {
                        controller.diagnosticsVisible.toggle()
                    } label: {
                        Label(copy(zh: "即时诊断", en: "Diagnostics"), systemImage: "waveform.path.ecg")
                            .font(.caption)
                    }
                    .buttonStyle(.borderless)
                    .keyboardShortcut("d", modifiers: [.control, .shift])
                    .disabled(!controller.canShowDiagnostics)
                }

                SignalRow(
                    icon: controller.snapshot.faceDetected ? "person.crop.circle.fill" : "person.crop.circle.badge.questionmark",
                    title: copy(zh: "人脸", en: "Face"),
                    value: controller.snapshot.faceDetected ? L10n.text("face_locked", controller.language) : L10n.text("face_none", controller.language)
                )
                SignalRow(
                    icon: nil,
                    brandEyeState: controller.menuBarEyeState,
                    title: copy(zh: "眼部开合", en: "Eye openness"),
                    value: controller.snapshot.measurementValid
                        ? (controller.snapshot.eyeOpen ? copy(zh: "睁开", en: "Open") : copy(zh: "闭合", en: "Closed"))
                        : "-"
                )
            }

            reminderProgressLines

            Group {
                if controller.diagnosticsVisible {
                    EyeDiagnostics(frame: controller.observation, language: controller.language)
                } else {
                    EyeCareTipCarousel(language: controller.language,
                        pausesAutomatically: !windowVisible || controller.snapshot.alertLevel != nil ||
                            controller.snapshot.microbreakActive)
                }
            }
            .frame(maxHeight: .infinity, alignment: .bottom)
        }
        .padding(16)
    }

    private var reminderProgressLines: some View {
        VStack(spacing: 10) {
            ProgressLine(
                icon: "bell",
                title: copy(zh: "下次眨眼提醒", en: "Next blink reminder"),
                value: reminderProgress,
                detail: reminderDetail,
                tint: BrandPalette.warning,
                markers: reminderMarkers
            )
            ProgressLine(
                icon: "figure.walk",
                title: copy(zh: "距微休息", en: "Next microbreak"),
                value: min(1, controller.snapshot.microbreakPresenceSeconds / (20 * 60)),
                detail: microbreakDetail,
                tint: BrandPalette.sage
            )
        }
    }

    private var actionBanner: some View {
        HStack(spacing: 12) {
            Image(systemName: actionIcon)
                .font(.system(size: 18, weight: .semibold))
                .foregroundStyle(actionTint)
                .frame(width: 32, height: 32)
                .background(actionTint.opacity(0.12), in: Circle())

            VStack(alignment: .leading, spacing: 2) {
                Text(actionTitle)
                    .font(.subheadline.weight(.semibold))
                Text(actionDetail)
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .lineLimit(2)
            }

            Spacer(minLength: 8)

            if !controller.cameraFree && controller.camera.state.canStart {
                Button {
                    controller.startCamera()
                } label: {
                    Image(systemName: "video.fill")
                        .frame(width: 18, height: 18)
                }
                .buttonStyle(.bordered)
                .accessibilityLabel(L10n.text("start_camera", controller.language))
            }
        }
        .padding(12)
        .panelSurface(inset: true)
    }

    private var statusDetail: String {
        switch controller.primaryState {
        case .person: return copy(zh: "微休息继续计时，眨眼监测已暂停。", en: "Break timer active. Blink tracking paused.")
        case .checking: return copy(zh: "正在检查画面中是否有人。", en: "Checking for a person in view.")
        case .waiting: return copy(zh: "看清双眼后自动继续记录。", en: "Tracking resumes when both eyes are visible.")
        case .resting: return copy(zh: "睁眼后重新计时。", en: "The timer restarts when you open your eyes.")
        case .sideView: return copy(zh: "仍可识别双眼，继续记录。", en: "Both eyes are visible. Tracking continues.")
        case .monitoring:
            return copy(zh: "正在记录最近 60 秒的眨眼频率。", en: "Tracking your last 60 seconds.")
        case .alert:
            return copy(zh: "轻轻眨一下即可重新计时。", en: "Blink gently to reset the timer.")
        case .paused:
            return copy(zh: "只暂停自动提醒，仍在监测眨眼。", en: "Tracking continues with reminders paused.")
        case .microbreak:
            return copy(zh: "看向远处，休息约 20 秒。", en: "Look into the distance for about 20 seconds.")
        case .calibrating:
            return copy(zh: "请自然睁眼片刻，以建立基线。", en: "Keep your eyes naturally open while the baseline settles.")
        case .noFace:
            return copy(zh: "请回到画面中央并保持自然坐姿。", en: "Return to the center of the frame in a natural posture.")
        default:
            return controller.camera.state.label(language: controller.language)
        }
    }

    private var actionTitle: String {
        switch controller.primaryState {
        case .cameraOff: return copy(zh: "准备开始时开启摄像头", en: "Start the camera when you are ready")
        case .starting: return copy(zh: "正在连接摄像头", en: "Connecting to the camera")
        case .stopping: return copy(zh: "正在释放摄像头", en: "Releasing the camera")
        case .permissionDenied: return copy(zh: "允许摄像头访问", en: "Allow camera access")
        case .cameraUnavailable, .cameraError: return copy(zh: "检查摄像头连接", en: "Check the camera connection")
        case .paused: return copy(zh: "提醒暂时安静", en: "Reminders are quiet")
        case .microbreak: return copy(zh: "看远处 20 秒", en: "Look away for 20 seconds")
        case .person, .checking, .waiting: return copy(zh: "让双眼回到画面中", en: "Bring both eyes into view")
        case .resting: return copy(zh: "自动提醒已暂停", en: "Automatic cues paused")
        case .noFace: return copy(zh: "回到取景区域", en: "Return to the frame")
        case .calibrating: return copy(zh: "保持自然睁眼", en: "Keep your eyes naturally open")
        case .alert: return copy(zh: "现在轻眨几次", en: "Blink gently now")
        default: return copy(zh: "保持自然眨眼", en: "Keep blinking naturally")
        }
    }

    private var actionDetail: String {
        switch controller.primaryState {
        case .monitoring, .sideView:
            return copy(zh: "每次眨眼后，睁眼计时从零开始。", en: "Each blink resets the open-eye timer.")
        case .permissionDenied:
            return copy(zh: "在系统设置的隐私与安全性中允许 Dryless。", en: "Allow Dryless in System Settings, Privacy & Security.")
        case .cameraUnavailable, .cameraError:
            return copy(zh: "连接摄像头后可再次尝试。", en: "Reconnect a camera, then try again.")
        case .paused:
            return controller.settingsStore.settings.saveHistory
                ? copy(zh: "眨眼计数和本地历史仍会继续。", en: "Blink counting and local history continue.")
                : copy(zh: "继续计数，不保存历史。", en: "Blink counting continues without saving history.")
        default:
            return statusDetail
        }
    }

    private var actionIcon: String { controller.primaryState.systemImage }
    private var actionTint: Color { controller.primaryState.tint }

    private var cameraAspectRatio: CGFloat {
        let size = controller.camera.actualResolution ?? configuredCameraSize
        guard size.width > 0, size.height > 0 else { return 4.0 / 3.0 }
        return size.width / size.height
    }

    private var configuredCameraSize: CGSize {
        let settings = controller.settingsStore.settings
        return CGSize(width: settings.cameraWidth, height: settings.cameraHeight)
    }

    private var resolutionText: String {
        guard let size = controller.camera.actualResolution else {
            return controller.camera.state == .running ? "-" : controller.camera.state.label(language: controller.language)
        }
        return "\(Int(size.width)) × \(Int(size.height))"
    }

    private var cameraSubtitle: String {
        let state = controller.camera.state.label(language: controller.language)
        guard controller.camera.actualResolution != nil else { return state }
        return "\(state) · \(resolutionText)"
    }

    private var metricDivider: some View {
        Divider()
            .padding(.vertical, 8)
    }

    private var reminderProgress: Double {
        guard let elapsed else { return 0 }
        return min(1, elapsed / reminderFinalThreshold)
    }

    private var reminderDetail: String {
        if controller.isPaused { return copy(zh: "已暂停", en: "Paused") }
        guard let elapsed else { return "-" }
        let delay = Double(controller.settingsStore.settings.alertDelaySeconds)
        let interval = Double(max(1, controller.settingsStore.settings.escalationIntervalSeconds))
        let remaining: Double
        if elapsed < delay {
            remaining = delay - elapsed
        } else {
            let roundProgress = (elapsed - delay).truncatingRemainder(dividingBy: interval)
            remaining = roundProgress == 0 ? interval : interval - roundProgress
        }
        return Formatters.seconds(remaining)
    }

    private var reminderFinalThreshold: Double {
        let settings = controller.settingsStore.settings
        return Double(settings.alertDelaySeconds + settings.escalationIntervalSeconds * 2)
    }

    private var reminderMarkers: [Double] {
        let settings = controller.settingsStore.settings
        let final = reminderFinalThreshold
        return [
            Double(settings.alertDelaySeconds) / final,
            Double(settings.alertDelaySeconds + settings.escalationIntervalSeconds) / final,
            1
        ]
    }

    private var microbreakDetail: String {
        if controller.snapshot.microbreakActive {
            return String(Int(controller.snapshot.microbreakRemainingSeconds)) + "s"
        }
        return Formatters.duration(max(0, 1200 - controller.snapshot.microbreakPresenceSeconds))
    }

    private func copy(zh: String, en: String) -> String {
        controller.language == .zh ? zh : en
    }
}

private struct CompactMetric: View {
    var title: String
    var value: String
    var unit: String = ""
    var systemImage: String?
    var brandEyeState: BrandEyeState? = nil
    var tint: Color

    // Keep the decimal on the same pixel across 9.9 → 10.0. Only reserve
    // the tens digit. The unit can yield space without shrinking the reading.
    private var reading: Text {
        if value.first?.isNumber == true && value.dropFirst().first == "." {
            return Text("0").foregroundColor(.clear) + Text(value)
        }
        return Text(value)
    }

    var body: some View {
        GeometryReader { proxy in
            let inset = min(6, max(3, (proxy.size.width - 72) / 2))
            let width = proxy.size.width - 2 * inset
            // All four columns use the same type size at a given window width.
            let size = min(18, floor(width / 4.4))
            VStack(alignment: .leading, spacing: 5) {
                ViewThatFits(in: .horizontal) {
                    HStack(spacing: 4) {
                        if let brandEyeState {
                            BrandEyeImage(state: brandEyeState, size: 14, tint: BrandPalette.sage)
                        } else if let systemImage {
                            Image(systemName: systemImage)
                                .frame(width: 14, height: 14)
                        }
                        Text(title)
                    }
                    .fixedSize()
                    Text(title).fontWidth(.condensed)
                }
                .font(.caption2)
                .foregroundStyle(.secondary)
                .frame(height: 14)

                HStack(alignment: .firstTextBaseline, spacing: 0) {
                    reading
                        .font(.system(size: size, weight: .semibold, design: .rounded).monospacedDigit())
                        .accessibilityLabel(Text(value))
                        .layoutPriority(1)
                    if !unit.isEmpty && value != "-" {
                        Text(unit)
                            .font(.system(size: size * 0.66, weight: .semibold, design: .rounded))
                            .minimumScaleFactor(0.6)
                    }
                }
                .foregroundStyle(tint)
                .frame(maxWidth: .infinity, alignment: value == "-" ? .center : .trailing)
                .frame(height: 22)
            }
            .lineLimit(1)
            .frame(width: width, height: proxy.size.height, alignment: .leading)
            .padding(.horizontal, inset)
            .accessibilityElement(children: .combine)
        }
    }
}

private struct SignalRow: View {
    var icon: String?
    var brandEyeState: BrandEyeState? = nil
    var title: String
    var value: String

    var body: some View {
        HStack(spacing: 10) {
            Group {
                if let brandEyeState {
                    BrandEyeImage(state: brandEyeState, size: 18, tint: BrandPalette.sage)
                } else if let icon {
                    Image(systemName: icon)
                        .foregroundStyle(.secondary)
                }
            }
            .frame(width: 20)
            Text(title)
                .font(.subheadline)
                .foregroundStyle(.secondary)
            Spacer(minLength: 8)
            Text(value)
                .monospacedDigit()
                .font(.subheadline.weight(.medium))
                .lineLimit(1)
                .minimumScaleFactor(0.75)
        }
        .padding(.horizontal, 11)
        .frame(height: 36)
        .background(Color.secondary.opacity(0.055), in: RoundedRectangle(cornerRadius: 7, style: .continuous))
    }
}

private struct ProgressLine: View {
    var icon: String
    var title: String
    var value: Double
    var detail: String
    var tint: Color
    var markers: [Double] = []

    var body: some View {
        VStack(spacing: 6) {
            HStack(spacing: 8) {
                Image(systemName: icon)
                    .foregroundStyle(tint)
                    .frame(width: 18)
                Text(title)
                    .font(.caption.weight(.medium))
                Spacer()
                Text(detail)
                    .font(.caption.monospacedDigit())
                    .foregroundStyle(.secondary)
            }
            GeometryReader { proxy in
                ZStack(alignment: .leading) {
                    Capsule()
                        .fill(Color.secondary.opacity(0.13))
                    if value > 0.001 {
                        Capsule()
                            .fill(tint)
                            .frame(width: max(3, proxy.size.width * min(1, max(0, value))))
                    }
                    ForEach(markers, id: \.self) { marker in
                        Rectangle()
                            .fill(Color.secondary.opacity(0.45))
                            .frame(width: 1, height: 8)
                            .position(x: proxy.size.width * min(1, max(0, marker)), y: 4)
                    }
                }
            }
            .frame(height: 8)
        }
    }
}
