#if DRYLESS_CAMERA_FREE
import DrylessCore
import Foundation
import SwiftUI

/// This build only presents in-memory measurements backed by disposable sample files.
/// Never read even an explicitly supplied production data path in the trial app.
@MainActor
enum CameraFreePreview {
    private static let folder = FileManager.default.temporaryDirectory
        .appendingPathComponent("Dryless-031D-" + UUID().uuidString, isDirectory: true)

    static func constrain(_ settings: inout AppSettings) {
        settings.setCameraStartup(.off, active: false)
        settings.cameraEnabledOnLaunch = false
        settings.resumeOnUnlock = false
        settings.loginPromptHandled = true
        settings.offlineMode = true
    }

    static func makeController() -> AppController {
        let settings = SettingsStore(fileURL: folder.appendingPathComponent("config.json"))
        var sample = AppSettings(soundEnabled: false, previewVisible: false, language: .zh)
        constrain(&sample)
        settings.replace(sample)
        let store = HistoryStore(storageDirectory: folder)
        let controller = AppController(settingsStore: settings, historyStore: store)
        let minute = Calendar.current.dateInterval(of: .minute, for: Date())?.start ?? Date()
        let records = minutes(endingAt: minute)
        var snapshot = SessionSnapshot.initial
        snapshot.recentMinutes = records
        snapshot.totalBlinks = records.compactMap(\.blinks).reduce(0, +)
        snapshot.sessionDuration = Double(records.count) * 60
        snapshot.blinkRate = MinuteStrip.rate(for: records.last)
        snapshot.rollingValidSeconds = records.last?.validSeconds ?? 0
        snapshot.rollingBlinks = records.last?.blinks ?? 0
        controller.snapshot = snapshot
        // Use the same history reader as Stats without writing one file per minute.
        struct Example: Encodable {
            let version = 2
            let records: [MinuteBlinkRecord]
        }
        do {
            let encoder = JSONEncoder()
            encoder.dateEncodingStrategy = .iso8601
            try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
            try encoder.encode(Example(records: records))
                .write(to: folder.appendingPathComponent("blink_data.json"), options: .atomic)
        } catch {
            controller.historyError = error.localizedDescription
        }
        return controller
    }

    static func minutes(endingAt end: Date) -> [MinuteBlinkRecord] {
        let tail: [Double?] = [1, 9, 11, 0, nil, 15, 20, 27.4, 12.1, 6.3, 6.2, 5.1, 7.4, 11.4, 3.6]
        let rates: [Double?] = (0..<45).map { Double(3 + $0 * 7 % 19) } + tail
        return rates.enumerated().map { index, rate in
            let count = rate.map { Int($0) }
            let seconds: Double
            if let rate, rate > 0 { seconds = Double(Int(rate)) * 60 / rate }
            else { seconds = rate == nil ? 0 : 60 }
            return MinuteBlinkRecord(bucketStart: end.addingTimeInterval(Double(index - rates.count) * 60),
                                     blinks: count, validSeconds: seconds, sessionID: "synthetic-031d")
        }
    }

    static func discard() {
        try? FileManager.default.removeItem(at: folder)
    }
}

/// Explicit, local package smoke test. Uses only its own SwiftUI scene, and never
/// requests real sleep, changes the login item, or sends distributed notifications.
@MainActor
struct PreviewLifecycleCheck: View {
    let controller: AppController
    @Environment(\.openWindow) private var openWindow
    private static var started = false

    var body: some View {
        Color.clear.onAppear {
            guard !Self.started else { return }
            Self.started = true
            // Keep the check alive when its first scene goes away.
            Task { @MainActor in await verify() }
        }
    }

    private func check(_ condition: Bool, _ event: String) {
        let safe = controller.cameraFree && controller.camera.state == .off &&
            !controller.cameraIsOnOrStarting && controller.camera.preview.frame == nil &&
            !controller.settingsStore.settings.shouldStartCamera && controller.settingsStore.settings.offlineMode &&
            !ReleaseCheck.shared.stableBuild && ReleaseCheck.shared.offline
        let ok = condition && safe
        print(ok ? "PASS" : "FAIL", event, "cameraOffAndOffline=\(safe)")
        fflush(stdout)
        if !ok {
            controller.shutdown()
            exit(1)
        }
    }

    private func waitForWindow() async {
        for _ in 0..<100 {
            if controller.mainWindow?.isVisible == true && !controller.backgroundLaunch { return }
            try? await Task.sleep(for: .milliseconds(40))
        }
    }

    private func verify() async {
        await waitForWindow()
        let window = controller.mainWindow
        check(window?.isVisible == true && controller.snapshot.recentMinutes.count == 60,
              "first launch with 60 samples")
        let reopen = openWindow
        window?.close()
        try? await Task.sleep(for: .milliseconds(300))
        check(controller.mainWindow == nil && window?.isVisible == false, "close")
        reopen(id: "main")
        await waitForWindow()
        check(controller.mainWindow?.isVisible == true, "reopen")
        let center = NSWorkspace.shared.notificationCenter
        for event in [NSWorkspace.willSleepNotification, NSWorkspace.didWakeNotification] {
            center.post(name: event, object: nil)
            try? await Task.sleep(for: .milliseconds(150))
            check(controller.mainWindow?.isVisible == true, "simulated " + event.rawValue)
        }
        controller.shutdown()
        exit(0)
    }
}
#endif
