import AppKit
import Carbon
import SwiftUI

@main
@MainActor
struct DrylessMacApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) private var appDelegate
    @StateObject private var controller: AppController
    @AppStorage(DrylessAppearance.key) private var appearance = DrylessAppearance.initial

    init() {
        #if DRYLESS_CAMERA_FREE
        let model = CameraFreePreview.makeController()
        #else
        if let status = OfflineChecks.runIfRequested() { exit(status) }
        let model: AppController
        if let fixture = ReadmeDemoFixture.fromArguments() {
            model = AppController(settingsStore: fixture.settingsStore, historyStore: fixture.historyStore,
                                  readmeDemo: fixture)
        } else {
            model = AppController()
        }
        #endif
        _controller = StateObject(wrappedValue: model)
        appDelegate.controller = model
    }

    var body: some Scene {
        // A primary Window quits automatically on close. WindowGroup lets
        // the delegate honor the user's background preference.
        WindowGroup("Dryless", id: "main") {
            ContentView()
                .environmentObject(controller)
                #if DRYLESS_CAMERA_FREE
                .background {
                    if CommandLine.arguments.contains("--verify-camera-free") {
                        PreviewLifecycleCheck(controller: controller)
                    }
                }
                #endif
                .tint(BrandPalette.accent)
                .preferredColorScheme(controller.readmeDemo == nil ? appearance.scheme : nil)
                .frame(
                    minWidth: 840,
                    idealWidth: 1000,
                    maxWidth: 1040,
                    minHeight: 590,
                    idealHeight: 590,
                    maxHeight: 700
                )
                .task {
                    if controller.readmeDemo != nil {
                        NSLog("Dryless demo window ready. Camera input and update requests are disabled.")
                    }
                }
        }
        .defaultSize(width: 1000, height: 590)
        .windowResizability(.contentSize)
        .windowToolbarStyle(.unified)
        .commands {
            CommandGroup(replacing: .newItem) {}
            CommandMenu("Dryless") {
                Toggle(controller.language == .zh ? "即时眼部诊断" : "Live eye diagnostics",
                       isOn: $controller.diagnosticsVisible)
                    .keyboardShortcut("d", modifiers: [.command, .shift])
                    .disabled(!controller.canShowDiagnostics)
                Divider()

                Button(controller.cameraIsOnOrStarting ? L10n.text("stop_camera", controller.language) : L10n.text("start_camera", controller.language)) {
                    controller.toggleCamera()
                }
                .keyboardShortcut("k", modifiers: [.command, .shift])
                .disabled(controller.cameraFree)

                Button(L10n.text(controller.isPaused ? "resume" : "pause", controller.language)) {
                    controller.togglePause()
                }
                .keyboardShortcut("p", modifiers: [.command])
                .disabled(controller.camera.state != .running)

                Button(L10n.text(controller.settingsStore.settings.soundEnabled ? "sound_off" : "sound_on", controller.language)) {
                    controller.toggleSound()
                }

                Divider()

                OpenMainWindowButton(controller: controller)
                    .keyboardShortcut("0", modifiers: [.command])
            }
        }

        MenuBarExtra {
            MenuBarStatusView()
                .environmentObject(controller)
        } label: {
            if let image = BrandAssets.image(for: controller.menuBarEyeState, template: true) {
                Image(nsImage: image)
                    .resizable()
                    .scaledToFit()
                    .frame(width: 18, height: 18)
                    .accessibilityLabel("Dryless")
            } else {
                Image(systemName: controller.menuBarEyeState == .open ? "eye" : "eye.slash")
                    .accessibilityLabel("Dryless")
            }
        }
    }
}

@MainActor
final class AppDelegate: NSObject, NSApplicationDelegate {
    weak var controller: AppController?

    func applicationDidFinishLaunching(_ notification: Notification) {
        guard let controller else { return }
        let event = NSAppleEventManager.shared().currentAppleEvent
        let login = event?.eventID == kAEOpenApplication &&
            event?.paramDescriptor(forKeyword: keyAEPropData)?.enumCodeValue == keyAELaunchedAsLogInItem
        controller.backgroundLaunch = !controller.cameraFree && login && controller.settingsStore.settings.backgroundAtLogin
        controller.start()
        if controller.backgroundLaunch {
            NSApp.setActivationPolicy(.accessory)
            controller.mainWindow?.orderOut(nil)
            return
        }
        if CommandLine.arguments.contains("--readme-demo") {
            NSLog("Dryless demo finished launching.")
        }
        controller.activateMainWindow()
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        controller?.settingsStore.settings.keepRunningOnClose == false
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        controller?.activateMainWindow()
        return controller?.mainWindow == nil
    }
}
