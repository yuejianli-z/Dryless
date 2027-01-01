#if !DRYLESS_CAMERA_FREE
#error("This synthetic test must never be linked with a camera implementation.")
#endif
import AppKit
import DrylessCore
import SwiftUI

@main
struct TrialChecks {
    @MainActor static func main() async throws {
        _ = NSApplication.shared
        let controller = CameraFreePreview.makeController()
        defer { controller.shutdown() }
        func off(_ label: String) {
            let settings = controller.settingsStore.settings
            precondition(controller.cameraFree && controller.camera.state == .off)
            precondition(!controller.cameraIsOnOrStarting && controller.camera.preview.frame == nil)
            precondition(!settings.shouldStartCamera && !settings.resumeOnUnlock && settings.offlineMode)
            precondition(!ReleaseCheck.shared.stableBuild && ReleaseCheck.shared.offline)
            print("PASS", label, "camera=off, offline, no frame, no automatic restart")
        }
        off("initial")
        controller.start()
        off("first launch")
        precondition(controller.updateSettings {
            $0.setCameraStartup(.on, active: true)
            $0.resumeOnUnlock = true
            $0.offlineMode = false
        })
        controller.toggleCamera()
        controller.startCamera()
        controller.camera.restart(settings: controller.settingsStore.settings)
        off("blocked startup overrides and shortcuts")

        // Post in-process notifications only. Never post to the distributed
        // notification center or request actual system sleep or user switching.
        let localCenter = NSWorkspace.shared.notificationCenter
        for event in [NSWorkspace.willSleepNotification, NSWorkspace.sessionDidResignActiveNotification,
                      NSWorkspace.didWakeNotification, NSWorkspace.sessionDidBecomeActiveNotification] {
            localCenter.post(name: event, object: nil)
            try await Task.sleep(nanoseconds: 40_000_000)
            off(event.rawValue)
        }
        let records = try await controller.readHistory { try $0.loadRecords() }
        precondition(records.count == 60 && records == controller.snapshot.recentMinutes)
        let rates: [Double?] = [0, nil, 15, 20, 27.4, 12.1, 6.3, 6.2, 5.1, 7.4, 11.4, 3.6]
        for (record, rate) in zip(records.suffix(12), rates) {
            let measured = MinuteStrip.rate(for: record)
            precondition(abs((measured ?? -1) - (rate ?? -1)) < 1e-8)
        }
        for (available, expected) in [(0, 15), (15, 15), (16, 30), (30, 30), (31, 60), (60, 60)] {
            precondition(SessionWindow.automatic.count(for: available) == expected)
        }
        let scale = MinuteStrip.ceiling(for: records)
        for window in SessionWindow.allCases {
            controller.rhythmWindow = window
            let count = controller.rhythmWindow.count(for: records.count)
            let session = controller.snapshot.recentMinutes
            precondition(session == records && MinuteStrip.ceiling(for: session) == scale)
            let stored = try await controller.readHistory { try $0.loadRecords() }
            precondition(stored == records)
            precondition(count == (window == .fifteen ? 15 : window == .thirty ? 30 : 60))
            print("PASS shared window, fixed scale and unchanged history", window.rawValue)
        }
        for count in [15, 30, 60] {
            let slice = Array(records.suffix(count))
            let expected = Double(slice.compactMap(\.blinks).reduce(0, +)) * 60 /
                slice.compactMap(\.validSeconds).reduce(0, +)
            precondition(abs(MinuteStrip.weightedRate(for: slice)! - expected) < 1e-8)
            print("PASS", count, "sample minutes weighted rate", expected)
        }
        for language: AppLanguage in [.en, .zh] {
            precondition(controller.updateSettings { $0.language = language })
            let root = MonitorView(controller: controller).frame(width: 840, height: 575)
            let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 840, height: 575),
                                  styleMask: [.titled, .closable], backing: .buffered, defer: false)
            window.isReleasedWhenClosed = false
            window.contentView = NSHostingView(rootView: root)
            window.contentView?.layoutSubtreeIfNeeded()
            window.close()
            window.contentView = NSHostingView(rootView: root)
            window.contentView?.layoutSubtreeIfNeeded()
            controller.start()
            off("recreate monitor \(language)")
            window.close()
        }
    }
}
