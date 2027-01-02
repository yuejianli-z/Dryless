import AVFoundation
import DrylessCore
import ServiceManagement
import SwiftUI

@MainActor
struct ContentView: View {
    @EnvironmentObject private var controller: AppController
    @Environment(\.scenePhase) private var scenePhase
    @StateObject private var updates = ReleaseCheck.shared
    @StateObject private var login = LoginItem()
    @State private var showLoginOffer = false
    @State private var showLoginFailure = false
    @SceneStorage("selectedSection") private var selectedSectionRaw = AppSection.monitor.rawValue
    @State private var columns = NavigationSplitViewVisibility.automatic
    @State private var eligibleReport: UUID?
    @State private var windowVisible = false
    @State private var previewWindow = UUID()
    @State private var demoPage = AppSection(
        rawValue: ProcessInfo.processInfo.environment["DRYLESS_DEMO_PAGE"] ?? ""
    ) ?? .monitor

    private var selectedSection: AppSection {
        if controller.readmeDemo != nil { return demoPage }
        return AppSection(rawValue: selectedSectionRaw) ?? .monitor
    }

    private var selection: Binding<AppSection?> {
        Binding {
            selectedSection
        } set: { next in
            if controller.readmeDemo != nil { demoPage = next ?? .monitor }
            else { selectedSectionRaw = (next ?? .monitor).rawValue }
        }
    }

    var body: some View {
        NavigationSplitView(columnVisibility: $columns) {
            SidebarView(selection: selection, eligibleReport: columns == .detailOnly ? nil : eligibleReport)
                .navigationSplitViewColumnWidth(min: 190, ideal: 210, max: 220)
        } detail: {
            detail
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .background(BrandPalette.canvas)
                .navigationTitle(selectedSection.title(language: controller.language))
        }
        .background(WindowVisibility(visible: $windowVisible, controller: controller))
        .onChange(of: scenePhase, initial: true) { _, phase in
            if phase == .active && !controller.cameraFree && controller.readmeDemo == nil { login.refresh() }
        }
        .onChange(of: canOfferLogin, initial: true) { _, eligible in
            if eligible && controller.updateSettings({ $0.loginPromptHandled = true }) {
                showLoginOffer = true
            }
        }
        .alert(zh ? "登录时启动 Dryless？" : "Start Dryless at login?", isPresented: $showLoginOffer) {
            Button(zh ? "开启" : "Enable") {
                login.setEnabled(true)
                showLoginFailure = login.status != .enabled
            }
            Button(zh ? "不用了" : "No thanks", role: .cancel) {}
        } message: {
            Text(loginCameraNotice)
        }
        .alert(zh ? "登录项尚未启用" : "Login item isn't enabled", isPresented: $showLoginFailure) {
            Button(zh ? "打开系统设置" : "Open System Settings") { login.openSettings() }
            Button(zh ? "关闭" : "Close", role: .cancel) {}
        } message: {
            Text(login.error ?? (zh ? "请在系统设置中允许 Dryless 登录时启动。" :
                 "Allow Dryless in Login Items in System Settings."))
        }
        .onChange(of: windowVisible && scenePhase != .background && selectedSection == .monitor, initial: true) { _, visible in
            if controller.readmeDemo == nil { controller.camera.setPreviewOnScreen(visible, window: previewWindow) }
        }
        .onDisappear {
            if controller.readmeDemo == nil { controller.camera.setPreviewOnScreen(false, window: previewWindow) }
        }
        .toolbar {
            ToolbarItemGroup(placement: .primaryAction) {
                if controller.readmeDemo == nil, let release = updates.available {
                    Menu {
                        Button(controller.language == .zh ? "在 GitHub 查看新版" : "View release on GitHub") {
                            updates.openRelease()
                        }
                        Button(controller.language == .zh ? "跳过此版本" : "Skip this version") {
                            updates.skip()
                        }
                    } label: {
                        Label("Dryless v\(release)", systemImage: "arrow.up.circle")
                            .foregroundStyle(BrandPalette.accent)
                    }
                    .disabled(updates.status == .checking)
                    .accessibilityLabel(controller.language == .zh ? "发现新版本 \(release)" : "New release \(release)")
                }
                Button {
                    controller.toggleCamera()
                } label: {
                    Label(
                        L10n.text(controller.cameraIsOnOrStarting ? "stop_camera" : "start_camera", controller.language),
                        systemImage: controller.cameraIsOnOrStarting ? "video.fill" : "video.slash"
                    )
                }
                .disabled(controller.cameraFree || controller.camera.state == .stopping)

                Button {
                    controller.toggleSound()
                } label: {
                    Label(
                        L10n.text(controller.settingsStore.settings.soundEnabled ? "sound_off" : "sound_on", controller.language),
                        systemImage: controller.settingsStore.settings.soundEnabled ? "speaker.wave.2.fill" : "speaker.slash.fill"
                    )
                }

                Button {
                    controller.togglePause()
                } label: {
                    Label(
                        L10n.text(controller.isPaused ? "resume" : "pause", controller.language),
                        systemImage: controller.isPaused ? "play.fill" : "pause.fill"
                    )
                }
                .disabled(controller.camera.state != .running)
            }
        }
    }

    private var zh: Bool { controller.language == .zh }
    private var loginCameraNotice: String {
        #if DRYLESS_CAMERA_FREE
        return zh ? "试用版不使用摄像头。" : "This preview has no camera access."
        #else
        guard controller.settingsStore.settings.shouldStartCamera else {
            return zh ? "登录时摄像头将保持关闭。可在设置中更改。" :
                "The camera will stay off at login. You can change this in Settings."
        }
        guard AVCaptureDevice.authorizationStatus(for: .video) == .authorized else {
            return zh ? "摄像头尚未获得授权。授权后，Dryless 才会在登录时尝试开启摄像头。" :
                "Dryless will only try to start the camera at login after you grant camera access."
        }
        return zh ? "按当前设置，登录时会尝试开启摄像头。可在设置中更改。" :
            "Dryless will try to start the camera at login. You can change this in Settings."
        #endif
    }

    private var canOfferLogin: Bool {
        !controller.cameraFree && controller.hasTracked && controller.readmeDemo == nil && scenePhase == .active && windowVisible &&
            !controller.backgroundLaunch && !controller.settingsStore.settings.loginPromptHandled &&
            login.status == .notRegistered && controller.settingsStore.loadError == nil
    }

    @ViewBuilder
    private var detail: some View {
        switch selectedSection {
        case .monitor:
            MonitorView(controller: controller, windowVisible: windowVisible)
        case .stats:
            StatsView(controller: controller, eligibleReport: $eligibleReport)
        case .settings:
            SettingsView(controller: controller)
                .environmentObject(updates)
                .environmentObject(login)
        }
    }
}

/// The scene can remain active behind another window or after minimization.
private struct WindowVisibility: NSViewRepresentable {
    @Binding var visible: Bool
    let controller: AppController
    func makeNSView(context: Context) -> Probe {
        let probe = Probe()
        probe.controller = controller
        probe.change = { visible = $0 }
        return probe
    }
    func updateNSView(_ nsView: Probe, context: Context) {}

    final class Probe: NSView {
        weak var controller: AppController?
        var change: ((Bool) -> Void)?
        override func viewDidMoveToWindow() {
            super.viewDidMoveToWindow()
            NotificationCenter.default.removeObserver(self)
            guard let window else { return }
            controller?.mainWindow = window
            NotificationCenter.default.addObserver(self, selector: #selector(closing),
                name: NSWindow.willCloseNotification, object: window)
            NotificationCenter.default.addObserver(self, selector: #selector(refresh),
                name: NSWindow.didChangeOcclusionStateNotification, object: window)
            DispatchQueue.main.async { [weak self] in
                if self?.controller?.backgroundLaunch == true { self?.window?.orderOut(nil) }
                self?.refresh()
            }
        }
        @objc private func closing() {
            controller?.mainWindow = nil
        }
        @objc private func refresh() {
            if let window { change?(window.occlusionState.contains(.visible) && !window.isMiniaturized) }
        }
    }
}
