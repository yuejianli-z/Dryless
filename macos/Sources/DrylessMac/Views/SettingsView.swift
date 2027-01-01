import DrylessCore
import SwiftUI

@MainActor
struct SettingsView: View {
    @Environment(\.openURL) private var openURL
    @ObservedObject var controller: AppController
    @State private var advancedOpen: Bool
    @EnvironmentObject private var updates: ReleaseCheck
    @ObservedObject private var settingsStore: SettingsStore
    @AppStorage(DrylessAppearance.key) private var appearance = DrylessAppearance.initial

    init(controller: AppController) {
        self.controller = controller
        _advancedOpen = State(initialValue: controller.readmeDemo != nil)
        self._settingsStore = ObservedObject(wrappedValue: controller.settingsStore)
    }

    var body: some View {
        HiddenScrollerScrollView {
            VStack(alignment: .leading, spacing: 18) {
                if controller.readmeDemo == nil {
                    StartupAndPrivacyView(controller: controller)
                }
                reminderSettings
                soundSettings
                if !controller.cameraFree { cameraSettings }
                advancedSettings
                languageAndAppearance
                if controller.readmeDemo == nil {
                    updateSettings
                        .disabled(updates.offline)
                }

                if let error = settingsStore.loadError ?? controller.audioError ?? controller.historyError {
                    Label(error, systemImage: "exclamationmark.triangle")
                        .font(.caption)
                        .foregroundStyle(BrandPalette.danger)
                        .padding(.horizontal, 4)
                }
            }
            .padding(20)
            .tint(BrandPalette.accent)
            .frame(maxWidth: 840, alignment: .topLeading)
            .frame(maxWidth: .infinity, alignment: .top)
        }
        .onDisappear { controller.stopSoundPreview() }
    }

    private var updateSettings: some View {
        SettingsGroup(
            title: copy(zh: "软件更新", en: "Software updates"),
            subtitle: !updates.stableBuild ? copy(zh: "预览版不检查更新。", en: "Update checks are disabled in previews.")
                : updates.offline ? copy(zh: "离线模式下已停用。", en: "Disabled in offline mode.")
                : copy(zh: "仅查询 GitHub 上的正式版。", en: "Checks stable releases on GitHub.")
        ) {
            HStack(spacing: 12) {
                BrandEyeImage(state: controller.menuBarEyeState, size: 24)
                Text("Dryless \(updates.localVersion)")
                    .fontWeight(.medium)
                Spacer(minLength: 8)
                if updates.stableBuild {
                    Toggle(copy(zh: "自动检查", en: "Check daily"), isOn: Binding(
                        get: { updates.automatic }, set: { updates.setAutomatic($0) }
                    ))
                    .toggleStyle(.switch)
                    .controlSize(.small)
                }
                Button {
                    updates.checkNow()
                } label: {
                    Text(updates.status == .checking
                         ? copy(zh: "正在检查…", en: "Checking…")
                         : copy(zh: "检查更新", en: "Check for updates"))
                        .frame(minWidth: 116)
                }
                .disabled(!updates.stableBuild || updates.offline || updates.status == .checking)
            }
            HStack(spacing: 16) {
                Button(copy(zh: "项目主页", en: "Project page")) { openProject(issues: false) }
                Button(copy(zh: "问题反馈", en: "Report an issue")) { openProject(issues: true) }
            }
            .buttonStyle(.link)
            if let version = updates.available {
                Divider()
                HStack {
                    Text(copy(zh: "发现新版本 v\(version)", en: "New release v\(version)"))
                        .foregroundStyle(BrandPalette.accent)
                    Spacer()
                    Button(copy(zh: "跳过此版本", en: "Skip this version")) {
                        updates.skip()
                    }
                    Button(copy(zh: "在 GitHub 查看新版", en: "View release on GitHub")) {
                        updates.openRelease()
                    }
                }
                .disabled(updates.status == .checking)
            }
            if let updateMessage {
                Text(updateMessage)
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    private func openProject(issues: Bool) {
        guard !updates.offline, !settingsStore.settings.offlineMode, controller.readmeDemo == nil,
              let project = URL(string: "https://github.com/yuejianli-z/Dryless") else { return }
        openURL(issues ? project.appendingPathComponent("issues") : project)
    }

    private var updateMessage: String? {
        switch updates.status {
        case .idle, .checking: return nil
        case .current: return copy(zh: "暂无更新的正式版。", en: "No newer stable release.")
        case .missingPackage:
            return copy(zh: "暂无适用于此 Mac 的安装包。", en: "No installer is available for this Mac yet.")
        case .skipped: return copy(zh: "已跳过，可随时手动检查。", en: "Skipped. You can still check manually.")
        case .failed: return copy(zh: "暂时无法检查更新，请稍后重试。", en: "Could not check GitHub. Try again later.")
        case .browserError: return copy(zh: "未能打开浏览器，请重试。", en: "Could not open the browser. Please retry.")
        }
    }

    private var reminderSettings: some View {
        SettingsGroup(
            title: L10n.text("settings_alert", controller.language),
            subtitle: copy(zh: "连续未眨眼时逐级提醒，共三个等级。", en: "Three reminder stages respond to time without a blink.")
        ) {
            SliderRow(
                title: L10n.text("first_alert", controller.language),
                value: intBinding(\.alertDelaySeconds),
                range: 5...60,
                step: 1,
                suffix: "s"
            )
            Divider()
            SliderRow(
                title: L10n.text("escalation", controller.language),
                value: intBinding(\.escalationIntervalSeconds),
                range: 3...30,
                step: 1,
                suffix: "s"
            )

            HStack(spacing: 8) {
                ForEach(AlertLevel.allCases) { level in
                    Label(level.description(for: controller.language), systemImage: level.systemImage)
                        .font(.caption)
                        .foregroundStyle(level == .strong ? BrandPalette.warning : .secondary)
                        .padding(.horizontal, 9)
                        .frame(height: 28)
                        .background(Color.secondary.opacity(0.06), in: RoundedRectangle(cornerRadius: 6, style: .continuous))
                }
            }
        }
    }

    private var soundSettings: some View {
        SettingsGroup(
            title: L10n.text("settings_sound", controller.language),
            subtitle: copy(zh: "选择音色时自动试听第一档。", en: "Select a sound to hear its first stage.")
        ) {
            Toggle(L10n.text("enable_sound", controller.language), isOn: boolBinding(\.soundEnabled))

            Divider()

            HStack(alignment: .center, spacing: 14) {
                Text(copy(zh: "声音主题", en: "Sound theme"))
                    .frame(width: 104, alignment: .leading)

                HStack(spacing: 6) {
                    ForEach(SoundTheme.allCases) { theme in
                        Button {
                            controller.selectSoundTheme(theme)
                        } label: {
                            Text(theme.displayName)
                                .font(.callout)
                                .frame(width: 58, height: 28)
                                .foregroundStyle(theme == settingsStore.settings.soundTheme ? BrandPalette.onAccent : Color.primary)
                                .background(
                                    theme == settingsStore.settings.soundTheme
                                        ? BrandPalette.accent
                                        : Color.secondary.opacity(0.12),
                                    in: RoundedRectangle(cornerRadius: 6, style: .continuous)
                                )
                        }
                        .buttonStyle(.plain)
                        .accessibilityAddTraits(theme == settingsStore.settings.soundTheme ? .isSelected : [])
                    }
                }

                Button {
                    controller.previewAllAlertStages()
                } label: {
                    Label(
                        controller.isPreviewingSoundSequence ? copy(zh: "停止", en: "Stop") : copy(zh: "试听三档", en: "Preview all 3"),
                        systemImage: controller.isPreviewingSoundSequence ? "stop.fill" : "play.fill"
                    )
                    .frame(minWidth: 90)
                }
                .buttonStyle(.bordered)
            }

            Text(controller.previewStage.map { stage in
                copy(zh: "正在播放第 \(stage + 1) 档", en: "Playing stage \(stage + 1)")
            } ?? " ")
            .font(.caption)
            .foregroundStyle(.secondary)
            .accessibilityHidden(controller.previewStage == nil)
        }
    }

    private var cameraSettings: some View {
        SettingsGroup(
            title: L10n.text("settings_camera", controller.language),
            subtitle: copy(zh: "隐藏预览不会暂停检测；关闭摄像头会释放设备。", en: "Hiding preview keeps detection running; camera off releases the device.")
        ) {
            Toggle(L10n.text("show_preview", controller.language), isOn: boolBinding(\.previewVisible))

            Divider()

            HStack(spacing: 14) {
                Text(copy(zh: "分辨率", en: "Resolution"))
                    .frame(width: 104, alignment: .leading)
                Picker(copy(zh: "分辨率", en: "Resolution"), selection: resolutionBinding) {
                    Text("640 x 480").tag("640x480")
                    Text("1280 x 720").tag("1280x720")
                    Text("1920 x 1080").tag("1920x1080")
                }
                .labelsHidden()
                .pickerStyle(.segmented)
            }

            HStack(spacing: 8) {
                Label(controller.camera.state.label(language: controller.language), systemImage: cameraStatusIcon)
                    .foregroundStyle(.secondary)
                Spacer()
                if let size = controller.camera.actualResolution {
                    Text(copy(zh: "实际 \(Int(size.width)) x \(Int(size.height))", en: "Actual \(Int(size.width)) x \(Int(size.height))"))
                        .foregroundStyle(.secondary)
                }
                Button(controller.cameraIsOnOrStarting ? L10n.text("stop_camera", controller.language) : L10n.text("start_camera", controller.language)) {
                    controller.toggleCamera()
                }
                .disabled(controller.camera.state == .stopping)
            }
            .font(.caption)
        }
    }

    private var advancedSettings: some View {
        SettingsGroup(
            title: L10n.text("settings_detection", controller.language),
            subtitle: copy(zh: "通常无需修改；调整阈值会重新校准。", en: "Usually best left unchanged; threshold edits recalibrate detection.")
        ) {
            DisclosureGroup(copy(zh: "显示高级检测参数", en: "Show advanced detection controls"), isExpanded: $advancedOpen) {
                VStack(spacing: 12) {
                    SliderRow(
                        title: L10n.text("blink_threshold", controller.language),
                        value: doubleBinding(\.blinkRatioThreshold),
                        range: 0.40...0.80,
                        step: 0.05,
                        suffix: ""
                    )
                    Divider()
                    SliderRow(
                        title: copy(zh: "检测间隔（帧）", en: "Sample every N frames"),
                        value: intBinding(\.processEveryNFrames), range: 1...5, step: 1, suffix: ""
                    )
                    VStack(alignment: .leading, spacing: 4) {
                        Text(copy(zh: "眼部动作会临时加快检测。闭眼帧数按实际检测次数计算。",
                                  en: "Eye movement speeds up sampling. Closure counts use analyzed frames."))
                        if let hz = controller.observation?.sampleHz, hz > 0 {
                            let speed = String(format: "%.1f Hz · %.0f ms", hz, 1000/hz)
                            Text(copy(zh: "近期实际采样 \(speed)", en: "Recent samples \(speed)"))
                                .monospacedDigit()
                        } else {
                            Text(copy(zh: "稳定检测到人脸后显示实际采样间隔。",
                                      en: "The interval appears after steady face tracking."))
                        }
                    }
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    Divider()
                    closureSettings
                }
                .padding(.top, 10)
            }
        }
    }

    private enum ClosureMode: Hashable { case automatic, time, frames }

    private var currentClosureMode: ClosureMode {
        let current = settingsStore.settings
        if current.minClosedFrames > 0 { return .frames }
        return current.minClosedMilliseconds > 0 ? .time : .automatic
    }

    private var closureMode: Binding<ClosureMode> {
        Binding {
            currentClosureMode
        } set: { mode in
            guard mode != currentClosureMode else { return }
            controller.updateSettings {
                $0.minClosedMilliseconds = mode == .time ? 60 : 0
                $0.minClosedFrames = mode == .frames ? 2 : 0
            }
        }
    }

    private var closureSettings: some View {
        VStack(alignment: .leading, spacing: 8) {
            Picker(copy(zh: "闭眼判定", en: "Eye closure"), selection: closureMode) {
                Text(copy(zh: "自动", en: "Auto")).tag(ClosureMode.automatic)
                Text(copy(zh: "时长", en: "Duration")).tag(ClosureMode.time)
                Text(copy(zh: "帧数", en: "Samples")).tag(ClosureMode.frames)
            }
            .pickerStyle(.segmented)
            .frame(maxWidth: 400)

            switch currentClosureMode {
            case .automatic:
                EmptyView()
            case .time:
                SliderRow(
                    title: copy(zh: "最短闭眼时长", en: "Minimum closure time"),
                    value: intBinding(\.minClosedMilliseconds),
                    range: 10...300, step: 10, suffix: " ms"
                )
            case .frames:
                SliderRow(
                    title: copy(zh: "连续闭眼帧数", en: "Consecutive closed-eye samples"),
                    value: intBinding(\.minClosedFrames),
                    range: 1...10, step: 1, suffix: ""
                )
            }
            Text(copy(zh: "达到闭眼条件后，重新睁眼时计一次眨眼。", en: "A blink counts when your eyes reopen after meeting the closure threshold."))
                .font(.caption)
                .foregroundStyle(.secondary)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private var languageAndAppearance: some View {
        SettingsGroup(
            title: L10n.text("settings_language", controller.language),
            subtitle: copy(zh: "更改立即生效。", en: "Changes take effect immediately.")
        ) {
            HStack(spacing: 14) {
                Text(copy(zh: "语言", en: "Language"))
                    .frame(width: 104, alignment: .leading)
                Picker("Language", selection: languageBinding) {
                    ForEach(AppLanguage.allCases) { language in
                        Text(language.displayName).tag(language)
                    }
                }
                .labelsHidden()
                .pickerStyle(.segmented)
                .frame(maxWidth: 280)
                Spacer()
            }

            if controller.readmeDemo == nil {
                Divider()
                HStack(spacing: 14) {
                    Text(copy(zh: "外观", en: "Appearance"))
                        .frame(width: 104, alignment: .leading)
                    Picker(copy(zh: "外观", en: "Appearance"), selection: $appearance) {
                        Text(copy(zh: "跟随系统", en: "System")).tag(DrylessAppearance.system)
                        Text(copy(zh: "浅色", en: "Light")).tag(DrylessAppearance.light)
                        Text(copy(zh: "暖灰", en: "Warm gray")).tag(DrylessAppearance.dark)
                    }
                    .labelsHidden()
                    .pickerStyle(.segmented)
                    .frame(maxWidth: 280)
                    Spacer()
                }
            }
        }
    }

    private func intBinding(_ keyPath: WritableKeyPath<AppSettings, Int>) -> Binding<Double> {
        Binding {
            Double(settingsStore.settings[keyPath: keyPath])
        } set: { value in
            controller.updateSettings { $0[keyPath: keyPath] = Int(value.rounded()) }
        }
    }

    private func doubleBinding(_ keyPath: WritableKeyPath<AppSettings, Double>) -> Binding<Double> {
        Binding {
            settingsStore.settings[keyPath: keyPath]
        } set: { value in
            controller.updateSettings { $0[keyPath: keyPath] = value }
        }
    }

    private func boolBinding(_ keyPath: WritableKeyPath<AppSettings, Bool>) -> Binding<Bool> {
        Binding {
            settingsStore.settings[keyPath: keyPath]
        } set: { value in
            controller.updateSettings { $0[keyPath: keyPath] = value }
        }
    }

    private var languageBinding: Binding<AppLanguage> {
        Binding {
            settingsStore.settings.language
        } set: { value in
            controller.updateSettings { $0.language = value }
        }
    }

    private var resolutionBinding: Binding<String> {
        Binding {
            "\(settingsStore.settings.cameraWidth)x\(settingsStore.settings.cameraHeight)"
        } set: { value in
            let parts = value.split(separator: "x").compactMap { Int($0) }
            guard parts.count == 2 else { return }
            controller.updateSettings {
                $0.cameraWidth = parts[0]
                $0.cameraHeight = parts[1]
            }
        }
    }

    private var cameraStatusIcon: String {
        controller.cameraIsOnOrStarting ? "video.fill" : "video.slash"
    }

    private func copy(zh: String, en: String) -> String {
        controller.language == .zh ? zh : en
    }
}

struct SettingsGroup<Content: View>: View {
    var title: String
    var subtitle: String
    @ViewBuilder var content: Content

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            VStack(alignment: .leading, spacing: 2) {
                Text(title)
                    .font(.headline)
                Text(subtitle)
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
            .padding(.horizontal, 4)

            AppCard(spacing: 12) {
                content
            }
        }
    }
}

private struct SliderRow: View {
    var title: String
    var value: Binding<Double>
    var range: ClosedRange<Double>
    var step: Double
    var suffix: String

    var body: some View {
        VStack(alignment: .leading, spacing: 7) {
            HStack {
                Text(title)
                Spacer()
                Text(displayValue)
                    .foregroundStyle(.secondary)
                    .monospacedDigit()
            }
            Slider(value: value, in: range, step: step)
                .accessibilityLabel(title)
                .accessibilityValue(displayValue)
        }
    }

    private var displayValue: String {
        if step >= 1 {
            return "\(Int(value.wrappedValue.rounded()))\(suffix)"
        }
        return String(format: "%.2f%@", value.wrappedValue, suffix)
    }
}
