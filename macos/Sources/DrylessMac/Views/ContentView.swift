import DrylessCore
import SwiftUI

@MainActor
struct ContentView: View {
    @EnvironmentObject private var controller: AppController
    @Environment(\.scenePhase) private var scenePhase
    @StateObject private var updates = ReleaseCheck.shared
    @SceneStorage("selectedSection") private var selectedSectionRaw = AppSection.monitor.rawValue
    @State private var columns = NavigationSplitViewVisibility.automatic
    @State private var eligibleReport: UUID?
    @State private var windowVisible = true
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
        .background(WindowVisibility(visible: $windowVisible))
        .onChange(of: windowVisible && scenePhase != .background && selectedSection == .monitor, initial: true) { _, visible in
            if controller.readmeDemo == nil { controller.camera.setPreviewOnScreen(visible, window: previewWindow) }
        }
        .onDisappear {
            if controller.readmeDemo == nil { controller.camera.setPreviewOnScreen(false, window: previewWindow) }
        }
        .task(id: scenePhase == .active && updates.automatic && controller.readmeDemo == nil) {
            guard scenePhase == .active, updates.automatic, controller.readmeDemo == nil else { return }
            await updates.runDailyChecks()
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
                .disabled(controller.camera.state == .stopping)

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
        }
    }
}

/// The scene can remain active behind another window or after minimization.
private struct WindowVisibility: NSViewRepresentable {
    @Binding var visible: Bool
    func makeNSView(context: Context) -> Probe {
        let probe = Probe()
        probe.change = { visible = $0 }
        return probe
    }
    func updateNSView(_ nsView: Probe, context: Context) {}

    final class Probe: NSView {
        var change: ((Bool) -> Void)?
        override func viewDidMoveToWindow() {
            super.viewDidMoveToWindow()
            NotificationCenter.default.removeObserver(self)
            guard let window else { return }
            NotificationCenter.default.addObserver(self, selector: #selector(refresh),
                name: NSWindow.didChangeOcclusionStateNotification, object: window)
            DispatchQueue.main.async { [weak self] in self?.refresh() }
        }
        @objc private func refresh() {
            if let window { change?(window.occlusionState.contains(.visible) && !window.isMiniaturized) }
        }
    }
}
