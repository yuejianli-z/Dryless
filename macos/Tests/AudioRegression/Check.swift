import AppKit
import Combine
import DrylessCore
import Foundation

@main struct AudioRegression {
    @MainActor static func main() async throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let settings = SettingsStore(fileURL: root.appendingPathComponent("config.json"))
        var cfg = AppSettings.default
        cfg.soundEnabled = CommandLine.arguments.last == "sound"
        try settings.save(cfg)
        let store = HistoryStore(storageDirectory: root)
        let bulk = CommandLine.arguments.contains("--bulk")
        if bulk {
            struct Payload: Encodable {
                let version = 2
                let records: [MinuteBlinkRecord]
            }
            let encoder = JSONEncoder()
            encoder.dateEncodingStrategy = .iso8601
            let records = (0..<86_400).map {
                MinuteBlinkRecord(bucketStart: Date(timeIntervalSince1970: Double($0 * 60)), blinks: 1)
            }
            try encoder.encode(Payload(records: records)).write(to: root.appendingPathComponent("blink_data.json"))
        }
        let controller = AppController(settingsStore: settings, historyStore: store)
        var states: [CameraState] = []
        let observer = controller.camera.$state.sink { states.append($0) }
        controller.camera.startReadmeDemo(settings: cfg, image: nil)
        controller.camera.suspend()
        precondition(Array(states.suffix(3)) == [.starting, .running, .stopping])
        controller.camera.startReadmeDemo(settings: cfg, image: nil)
        controller.camera.stop()
        precondition(!controller.cameraIsOnOrStarting, "A queued lock must not remember a stopped camera")
        observer.cancel()
        controller.camera.startReadmeDemo(settings: cfg, image: nil)
        precondition(controller.camera.state == .running)
        let origin = ProcessInfo.processInfo.systemUptime
        var maxLag = 0.0
        // Schedule independently of the main queue. Each blink follows the first alert by 300 ms.
        await withCheckedContinuation { done in
            DispatchQueue.global(qos: .userInitiated).async {
                for i in 0...1320 {
                    let due = origin + Double(i) / 20
                    Thread.sleep(forTimeInterval: max(0, due - ProcessInfo.processInfo.systemUptime))
                    let stamp = ProcessInfo.processInfo.systemUptime
                    let phase = i % 166
                    let ratio = phase >= 164 ? 0.05 : 0.30
                    let eyes = EyeMeasurement(faceDetected: true, leftOpenness: ratio, rightOpenness: ratio)
                    var result = BlinkDetectionResult.missing(totalBlinks: i / 166)
                    result.state = phase >= 164 ? .closed : .open
                    result.faceDetected = true
                    result.blinked = i > 0 && phase == 0
                    let sample = FrameObservation(eyes: eyes, result: result, landmarks: nil,
                                                  quality: .ok, sampleHz: 20, meshHz: 10, reused: false)
                    DispatchQueue.main.async {
                        maxLag = max(maxLag, ProcessInfo.processInfo.systemUptime - stamp)
                        controller.camera.onMeasurement?(sample, stamp)
                        if i == 1320 { done.resume() }
                    }
                }
            }
        }
        let rows = try await controller.readHistory { try $0.loadRecords() }
        print("sound", cfg.soundEnabled, "maxLag", maxLag, "saved", rows.last?.blinks as Any,
              "validSeconds", rows.last?.validSeconds as Any, "alerts", controller.alertCounts)
        precondition(controller.snapshot.totalBlinks == 7 && controller.snapshot.recentMinutes.first?.blinks == 7)
        precondition(rows.count == (bulk ? 86_401 : 1) && rows.last?.blinks == 7 && controller.historyError == nil)
        precondition(controller.alertCounts.values.reduce(0, +) == 7 && controller.audioError == nil)
        precondition(maxLag < 0.25, "Main queue stalled beyond the watchdog limit")
        precondition(Formatters.seconds(2.3) == "2.3s" && Formatters.seconds(10.1) == "10.1s")
        precondition(controller.hasTracked)
        controller.togglePause()
        controller.updateSettings { $0.saveHistory = false; $0.offlineMode = true }
        ReleaseCheck.shared.checkNow()
        precondition(ReleaseCheck.shared.offline && ReleaseCheck.shared.status == .idle)
        let eyes = EyeMeasurement(faceDetected: true, leftOpenness: 0.3, rightOpenness: 0.3)
        var result = BlinkDetectionResult.missing(totalBlinks: 8)
        result.state = .open
        let sample = FrameObservation(eyes: eyes, result: result, landmarks: nil,
                                      quality: .ok, sampleHz: 20, meshHz: 10, reused: false)
        controller.camera.onMeasurement?(sample, origin + 121)
        precondition(controller.snapshot.totalBlinks == 8 && controller.snapshot.recentMinutes.count == 2)
        controller.updateSettings { $0.saveHistory = true }
        controller.camera.onMeasurement?(sample, origin + 181)
        let afterToggle = try await controller.readHistory { try $0.loadRecords() }
        precondition(afterToggle.count == rows.count, "Do not backfill disabled or mixed minutes")
        controller.camera.onMeasurement?(sample, origin + 241)
        controller.clearHistory()
        controller.camera.onMeasurement?(sample, origin + 301)
        let afterClear = try await controller.readHistory { try $0.loadRecords() }
        precondition(afterClear.isEmpty && controller.snapshot.recentMinutes.isEmpty,
                     "Queued and partial records must not reappear after clearing")
        controller.camera.onMeasurement?(sample, origin + 361)
        let afterRestart = try await controller.readHistory { try $0.loadRecords() }
        precondition(afterRestart.count == 1 && controller.snapshot.recentMinutes.count == 1 &&
                     controller.historyError == nil && controller.maintenanceError == nil)
        controller.shutdown()
    }
}
