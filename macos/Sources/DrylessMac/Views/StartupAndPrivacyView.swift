import DrylessCore
import ServiceManagement
import SwiftUI

@MainActor
struct StartupAndPrivacyView: View {
    @ObservedObject var controller: AppController
    @EnvironmentObject private var login: LoginItem
    @State private var shorter: HistoryRetention?
    @State private var confirmClear = false

    private var zh: Bool { controller.language == .zh }
    private var settings: AppSettings { controller.settingsStore.settings }

    private func binding<T>(_ key: WritableKeyPath<AppSettings, T>) -> Binding<T> {
        Binding(get: { settings[keyPath: key] }, set: { value in
            controller.updateSettings { $0[keyPath: key] = value }
        })
    }

    var body: some View {
        SettingsGroup(
            title: zh ? "启动与后台" : "Startup & background",
            subtitle: zh ? "从菜单栏重新打开或退出 Dryless。" : "Reopen or quit Dryless from the menu bar."
        ) {
            #if DRYLESS_CAMERA_FREE
            Label(zh ? "离线试用 · 仅使用模拟记录，不接入相机和登录项。" :
                    "Offline preview · Synthetic records only. Camera and login items are disabled.",
                  systemImage: "video.slash")
                .font(.callout)
            #else
            loginSettings
            Toggle(zh ? "登录时仅在后台运行" : "Start in the background at login", isOn: binding(\.backgroundAtLogin))
                .disabled(login.status != .enabled)
            #endif
            Toggle(zh ? "关闭窗口后继续运行" : "Keep running when the window closes", isOn: binding(\.keepRunningOnClose))
            Divider()
            #if !DRYLESS_CAMERA_FREE
            Picker(zh ? "启动时摄像头" : "Camera at startup", selection: Binding(
                get: { settings.cameraStartup },
                set: { choice in
                    let active = controller.camera.state == .running
                    controller.updateSettings { $0.setCameraStartup(choice, active: active) }
                }
            )) {
                Text(zh ? "记住上次" : "Remember last").tag(CameraStartup.remember)
                Text(zh ? "始终关闭" : "Always off").tag(CameraStartup.off)
                Text(zh ? "自动开启" : "Auto start").tag(CameraStartup.on)
            }
            .pickerStyle(.segmented)
            Text(zh ? "首次使用请手动开启摄像头并授权。" : "Start the camera manually to grant access the first time.")
                .font(.caption)
                .foregroundStyle(.secondary)
            Toggle(zh ? "锁屏时释放摄像头" : "Release camera on lock", isOn: binding(\.pauseOnLock))
            Toggle(zh ? "解锁或唤醒后恢复监测" : "Resume after unlock or wake", isOn: binding(\.resumeOnUnlock))
            #else
            Text(zh ? "关闭窗口或唤醒后，摄像头仍保持关闭。" : "The camera stays off after reopening or waking.")
                .font(.caption).foregroundStyle(.secondary)
            #endif
        }
        SettingsGroup(title: zh ? "隐私" : "Privacy", subtitle: L10n.text("privacy_note", controller.language)) {
            Toggle(zh ? "保存眨眼历史" : "Save blink history", isOn: binding(\.saveHistory))
            Text(zh ? "关闭后仍可实时监测，已有历史按保留期限处理。" :
                 "Live tracking continues when saving is off. Existing history follows the retention period.")
                .font(.caption)
                .foregroundStyle(.secondary)
            HStack {
                retentionPicker
                Spacer()
                clearButton
            }
            if let error = controller.maintenanceError {
                Label(error, systemImage: "exclamationmark.triangle")
                    .font(.caption)
                    .foregroundStyle(BrandPalette.danger)
            }
            Divider()
            Toggle(zh ? "离线模式" : "Offline mode", isOn: binding(\.offlineMode))
                .disabled(controller.cameraFree)
            Text(zh ? "检测始终使用本地模型。离线时停止检查更新并禁用外部链接。" :
                 "Detection uses local models. Offline mode blocks update checks and external links.")
                .font(.caption)
                .foregroundStyle(.secondary)
        }
    }

    @ViewBuilder private var loginSettings: some View {
        Toggle(zh ? "登录时启动" : "Start at login", isOn: Binding(
            get: { login.status == .enabled },
            set: { enabled in
                controller.updateSettings { $0.loginPromptHandled = true }
                login.setEnabled(enabled)
            }
        ))
        .disabled(login.status == .notFound || login.status == .requiresApproval)
        if login.status == .requiresApproval {
            HStack {
                Text(zh ? "等待系统批准登录项。" : "Login item needs approval.")
                Button(zh ? "打开系统设置" : "Open System Settings") { login.openSettings() }
                Button(zh ? "移除登录项" : "Remove login item") { login.setEnabled(false) }
            }
            .font(.caption)
        } else if login.status == .notFound {
            Text(zh ? "请从“应用程序”中打开安装好的 Dryless。" : "Open the installed Dryless app from Applications.")
                .font(.caption)
                .foregroundStyle(.secondary)
        }
        if let error = login.error {
            Text(error).font(.caption).foregroundStyle(BrandPalette.danger)
        }
    }

    private var retentionPicker: some View {
        Picker(zh ? "保留期限" : "Keep history", selection: Binding<HistoryRetention>(
            get: { settings.historyRetention },
            set: { value in
                if value.isShorter(than: settings.historyRetention) { shorter = value }
                else { controller.updateSettings { $0.historyRetention = value } }
            }
        )) {
            Text(zh ? "永久" : "Forever").tag(HistoryRetention.forever)
            Text(zh ? "90 天" : "90 days").tag(HistoryRetention.ninetyDays)
            Text(zh ? "30 天" : "30 days").tag(HistoryRetention.thirtyDays)
        }
        .frame(maxWidth: 220)
        .alert(zh ? "缩短保留期限？" : "Shorten retention?", isPresented: Binding(
            get: { shorter != nil }, set: { if !$0 { shorter = nil } }
        ), presenting: shorter) { period in
            Button(zh ? "删除过期历史" : "Delete older history", role: .destructive) {
                controller.updateSettings { $0.historyRetention = period }
            }
            Button(zh ? "取消" : "Cancel", role: .cancel) {}
        } message: { period in
            Text(zh ? "只保留最近 \(period.rawValue) 天（含今天）。更早的记录及其本地备份将永久删除。" :
                 "Keep \(period.rawValue) days including today. Older records and their local backups will be permanently deleted.")
        }
    }

    private var clearButton: some View {
        Button(zh ? "清除本地历史…" : "Clear local history…", role: .destructive) { confirmClear = true }
            .alert(zh ? "清除所有本地历史？" : "Clear all local history?", isPresented: $confirmClear) {
                Button(zh ? "清除" : "Clear", role: .destructive) { controller.clearHistory() }
                Button(zh ? "取消" : "Cancel", role: .cancel) {}
            } message: {
                Text(zh ? "眨眼历史和迁移备份将永久删除。设置和已导出的 CSV 不受影响。" :
                     "Permanently delete blink history and migration backups. Settings and exported CSV files are kept.")
            }
    }
}
