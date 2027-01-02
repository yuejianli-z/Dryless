import SwiftUI

struct OpenMainWindowButton: View {
    @ObservedObject var controller: AppController
    @Environment(\.openWindow) private var openWindow
    var body: some View {
        Button(L10n.text("open", controller.language)) {
            if controller.mainWindow == nil { openWindow(id: "main") }
            controller.activateMainWindow()
        }
    }
}

struct MenuBarStatusView: View {
    @EnvironmentObject private var controller: AppController

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 9) {
                BrandEyeImage(state: controller.menuBarEyeState, size: 24, tint: BrandPalette.sage)
                VStack(alignment: .leading, spacing: 1) {
                    Text("Dryless")
                        .font(.headline)
                    Text(controller.primaryState.title(language: controller.language))
                        .font(.caption)
                        .foregroundStyle(.secondary)
                    if controller.camera.state == .running && controller.isPaused {
                        Text(controller.language == .zh ? "摄像头运行中，继续计数" : "Camera active, counting continues")
                            .font(.caption)
                    }
                }
            }

            Divider()

            OpenMainWindowButton(controller: controller)

            Button(L10n.text(controller.cameraIsOnOrStarting ? "stop_camera" : "start_camera", controller.language)) {
                controller.toggleCamera()
            }
            .disabled(controller.cameraFree || controller.camera.state == .stopping)

            Button(L10n.text(controller.isPaused ? "resume" : "pause", controller.language)) {
                controller.togglePause()
            }
            .disabled(controller.camera.state != .running)

            Button(L10n.text(controller.settingsStore.settings.soundEnabled ? "sound_off" : "sound_on", controller.language)) {
                controller.toggleSound()
            }

            Divider()

            Button(L10n.text("quit", controller.language)) {
                controller.shutdown()
                NSApplication.shared.terminate(nil)
            }
        }
        .padding(8)
        .frame(width: 240, alignment: .leading)
    }
}
