import DrylessCore
import Foundation

enum CheckFailure: Error, CustomStringConvertible {
    case failed(String)

    var description: String {
        switch self {
        case .failed(let message): return message
        }
    }
}

func expect(_ condition: @autoclosure () -> Bool, _ message: String) throws {
    if !condition() { throw CheckFailure.failed(message) }
}

func checkThreeStageReminderContract() throws {
    let settings = AppSettings(alertDelaySeconds: 8, escalationIntervalSeconds: 5)
    try expect(AlertLevel.level(forNoBlinkSeconds: 7.9, settings: settings) == nil, "No alert should fire before 8 seconds")
    try expect(AlertLevel.level(forNoBlinkSeconds: 8, settings: settings) == .mild, "8 seconds should use stage one")
    try expect(AlertLevel.level(forNoBlinkSeconds: 13, settings: settings) == .moderate, "13 seconds should use stage two")
    try expect(AlertLevel.level(forNoBlinkSeconds: 18, settings: settings) == .strong, "18 seconds should use stage three")
    try expect(AlertLevel.level(forNoBlinkSeconds: 23, settings: settings) == .strong, "Later rounds must repeat stage three")

    var scheduler = ReminderScheduler()
    let timeline: [TimeInterval] = [7.9, 8, 8.1, 13, 18, 23, 28]
    let events = timeline.compactMap {
        scheduler.event(elapsed: $0, trackingValid: true, paused: false, microbreakActive: false, settings: settings)
    }
    try expect(events == [.mild, .moderate, .strong, .strong, .strong], "Scheduler should emit once per round and repeat stage three")
    try expect(scheduler.event(elapsed: 33, trackingValid: true, paused: true, microbreakActive: false, settings: settings) == nil, "Pause should suppress reminders")
}

func checkBlinkDetectionCountsClosedToOpenTransitions() throws {
    var engine = BlinkDetectionEngine(
        settings: AppSettings(blinkRatioThreshold: 0.6),
        now: Date(timeIntervalSinceReferenceDate: 100)
    )
    for index in 0..<8 {
        _ = engine.process(
            EyeMeasurement(faceDetected: true, leftOpenness: 0.35, rightOpenness: 0.36),
            at: Date(timeIntervalSinceReferenceDate: 100 + Double(index) / 20)
        )
    }

    let closed = engine.process(
        EyeMeasurement(faceDetected: true, leftOpenness: 0.08, rightOpenness: 0.08),
        at: Date(timeIntervalSinceReferenceDate: 100.45)
    )
    try expect(closed.measurementValid && !closed.eyeOpen && !closed.blinked, "Closing should not count until reopening")

    let reopened = engine.process(
        EyeMeasurement(faceDetected: true, leftOpenness: 0.36, rightOpenness: 0.37),
        at: Date(timeIntervalSinceReferenceDate: 100.50)
    )
    try expect(reopened.eyeOpen && reopened.blinked && reopened.totalBlinks == 1, "A valid closed-to-open transition should count once")

    let missing = engine.process(
        EyeMeasurement(faceDetected: false, leftOpenness: 0, rightOpenness: 0),
        at: Date(timeIntervalSinceReferenceDate: 100.55)
    )
    try expect(!missing.faceDetected && !missing.measurementValid && !missing.blinked, "No face must invalidate the signal without a blink")

    engine.updateSettings(AppSettings(blinkRatioThreshold: 0.65))
    let recalibrating = engine.process(
        EyeMeasurement(faceDetected: true, leftOpenness: 0.36, rightOpenness: 0.37),
        at: Date(timeIntervalSinceReferenceDate: 100.60)
    )
    try expect(!recalibrating.measurementValid, "Threshold edits should force recalibration")
}

func checkBlinkDetectionUsesRecentRelativeBaseline() throws {
    var engine = BlinkDetectionEngine(
        settings: AppSettings(blinkRatioThreshold: 0.6),
        now: Date(timeIntervalSinceReferenceDate: 200)
    )

    for frame in 0..<8 {
        _ = engine.process(
            EyeMeasurement(faceDetected: true, leftOpenness: 0.40, rightOpenness: 0.40),
            at: Date(timeIntervalSinceReferenceDate: 200 + Double(frame) / 20)
        )
    }

    for frame in 8..<38 {
        _ = engine.process(
            EyeMeasurement(faceDetected: true, leftOpenness: 0.20, rightOpenness: 0.20),
            at: Date(timeIntervalSinceReferenceDate: 200 + Double(frame) / 20)
        )
    }

    let adapted = engine.process(
        EyeMeasurement(faceDetected: true, leftOpenness: 0.20, rightOpenness: 0.20),
        at: Date(timeIntervalSinceReferenceDate: 201.95)
    )
    try expect(abs((adapted.baseline ?? 0) - 0.20) < 0.000_1, "Baseline should follow the latest 30 samples, not an earlier camera distance")
    try expect(adapted.eyeOpen, "A stable new relative baseline should remain open")
    try expect(adapted.totalBlinks == 0, "A stable change of camera distance must not create a blink")
}

func checkSideGazeAndBlinks() throws {
    for hz in [10, 15, 30, 60] {
        for mirrored in [false, true] {
            for withBlinks in [false, true] {
                var engine = BlinkDetectionEngine(settings: AppSettings(blinkRatioThreshold: 0.40))
                let closedFrames = max(1, Int((Double(hz) * 0.10).rounded()))
                var count = 0
                for frame in 0..<(25 * hz) {
                    let side = frame >= 2 * hz && frame < 22 * hz
                    let reversed = mirrored != (frame >= 13 * hz)
                    let closed = withBlinks && frame >= 3 * hz && frame % (3 * hz) < closedFrames
                    let a = (side ? 0.216 : 0.30) * (closed ? 0.30 : 1)
                    let b = (side ? 0.375 : 0.30) * (closed ? 0.48 : 1)
                    let eyes = EyeMeasurement(
                        faceDetected: true, leftOpenness: reversed ? b : a, rightOpenness: reversed ? a : b
                    )
                    let sample = engine.process(eyes, at: Date(timeIntervalSinceReferenceDate: Double(frame) / Double(hz)))
                    if sample.blinked { count += 1 }
                }
                try expect(count == (withBlinks ? 8 : 0), "Side gaze at \(hz) Hz should count only real closures")
            }
        }
    }
}

func checkClosureConfirmation() throws {
    let open = EyeMeasurement(faceDetected: true, leftOpenness: 0.30, rightOpenness: 0.30)
    let closed = EyeMeasurement(faceDetected: true, leftOpenness: 0.08, rightOpenness: 0.08)
    let missing = EyeMeasurement(faceDetected: true, leftOpenness: 0, rightOpenness: 0, eyesTracked: false)
    var engine = BlinkDetectionEngine(settings: AppSettings(minClosedFrames: 2))
    @discardableResult
    func sample(_ eyes: EyeMeasurement, _ ms: Int) -> BlinkDetectionResult {
        engine.process(eyes, at: Date(timeIntervalSinceReferenceDate: Double(ms) / 1000))
    }
    for frame in 0..<10 { sample(open, frame * 50) }
    sample(closed, 500)
    sample(closed, 500)
    try expect(!sample(open, 550).blinked, "Duplicate timestamps may not satisfy a frame gate")
    sample(closed, 600)
    let invalid = sample(missing, 650)
    try expect(invalid.faceDetected && !invalid.measurementValid, "Face presence does not imply valid eyes")
    sample(closed, 700)
    try expect(!sample(open, 750).blinked, "Missing landmarks must break a closed run")
    sample(closed, 800)
    sample(closed, 850)
    try expect(!sample(open, 1_200).blinked, "A stale reopening cannot complete a blink")
    sample(closed, 1_250)
    sample(closed, 1_300)
    try expect(sample(open, 1_350).blinked, "Two valid closed samples should qualify")
    sample(closed, 1_400)
    sample(closed, 1_450)
    engine.updateSettings(AppSettings(minClosedMilliseconds: 80))
    try expect(!sample(open, 1_500).blinked, "Switching modes discards pending confirmation")
    sample(closed, 1_550)
    try expect(!sample(open, 1_600).blinked, "One abrupt sample cannot satisfy an 80 ms dwell")
    sample(closed, 1_650)
    sample(closed, 1_730)
    try expect(sample(open, 1_780).blinked, "The measured dwell should qualify at the configured duration")
    engine.updateSettings(.default)
    sample(EyeMeasurement(faceDetected: true, leftOpenness: 0.01, rightOpenness: 0.30), 1_830)
    try expect(!sample(open, 1_880).blinked, "A wink alone must not qualify")
    sample(closed, 1_930)
    sample(EyeMeasurement(faceDetected: true, leftOpenness: .nan, rightOpenness: 0.1), 1_980)
    try expect(sample(open, 2_030).totalBlinks == 2, "Invalid geometry must discard a pending blink")
    try expect(!sample(open, 3_000).measurementValid, "A long camera interruption must restart calibration")

    let partial = EyeMeasurement(faceDetected: true, leftOpenness: 0.15, rightOpenness: 0.15)
    let dip = EyeMeasurement(faceDetected: true, leftOpenness: 0.09, rightOpenness: 0.09)
    for duration in [60, 61] {
        engine = BlinkDetectionEngine(settings: AppSettings(blinkRatioThreshold: 0.40, minClosedMilliseconds: duration))
        for frame in 0..<10 { sample(open, frame * 50) }
        sample(partial, 500)
        sample(dip, 520)
        sample(dip, 560)
        sample(partial, 580)
        try expect(!sample(partial, 620).blinked, "Partial reopening is not a completed blink")
        try expect(sample(open, 640).blinked == (duration == 60), "Only the observed transitions span 60 ms")
    }
}

func checkLiveRateAndMinuteBuckets() throws {
    let start = Date(timeIntervalSince1970: 1_700_000_000)
    var window = LiveBlinkWindow(startUptime: 100, startDate: start, sessionID: "test")
    var snapshot = try window.sample(at: 100, state: .open, blinked: false)
    for second in 1...120 {
        snapshot = try window.sample(at: 100 + Double(second) / 4, state: .open, blinked: second % 12 == 0)
    }
    try expect(snapshot.rate != nil, "Rate should appear after 30 valid seconds")
    try expect(abs((snapshot.rate ?? 0) - 20) < 0.001, "10 blinks in 30 valid seconds should normalize to 20/min")

    snapshot = try window.sample(at: 160, state: .absent, blinked: false)
    try expect(snapshot.completedMinutes.count == 1, "Crossing the minute boundary should close one bucket")
    try expect(snapshot.completedMinutes[0].blinks == 10, "The completed valid minute should preserve its blink count")

    var insufficient = LiveBlinkWindow(startUptime: 0, startDate: start, sessionID: "missing")
    _ = try insufficient.sample(at: 0, state: .open, blinked: false)
    _ = try insufficient.sample(at: 20, state: .open, blinked: false)
    let missing = try insufficient.sample(at: 60, state: .absent, blinked: false)
    try expect(missing.completedMinutes.first?.blinks == nil, "Less than 30 valid seconds should be missing, not zero")

    var continuous = LiveBlinkWindow(startUptime: 0, startDate: start, sessionID: "long")
    for frame in 0...3_600 {
        snapshot = try continuous.sample(at: Double(frame) / 30, state: .open, blinked: frame > 0 && frame % 90 == 0)
    }
    try expect(snapshot.validSeconds == 60 && snapshot.blinks == 20, "Only the last 60 seconds should remain")
    _ = try continuous.sample(at: 121, state: .absent, blinked: false)
    _ = try continuous.sample(at: 130, state: .open, blinked: false)
    for second in 521...560 {
        snapshot = try continuous.sample(at: Double(second) / 4, state: .open, blinked: false)
    }
    try expect(snapshot.validSeconds == 50, "A tracking gap must not be included in either continuous span")

    let offset = 4.0200000000000005
    var boundary = LiveBlinkWindow(startUptime: offset, startDate: start, sessionID: "rounding")
    for frame in 0...300 {
        snapshot = try boundary.sample(at: offset + Double(frame) / 5, state: .open, blinked: frame == 300)
    }
    try expect(snapshot.completedMinutes.first?.blinks == 0, "A blink at the boundary belongs to the next minute")
    for frame in 301...600 {
        snapshot = try boundary.sample(at: offset + Double(frame) / 5, state: .open, blinked: false)
    }
    try expect(snapshot.completedMinutes.first?.blinks == 1, "A fractional uptime must advance at an exact boundary")
}

func checkMicrobreakTimingAndFaceGrace() throws {
    var tracker = MicrobreakTracker()
    _ = tracker.update(facePresent: true, at: 0, paused: false)
    var result = tracker.update(facePresent: true, at: 1, paused: false)
    for second in 2...1_199 {
        result = tracker.update(facePresent: true, at: Double(second), paused: false)
    }
    try expect(!result.isActive, "Microbreak should not start before 20 valid minutes")
    result = tracker.update(facePresent: true, at: 1_200, paused: false)
    try expect(result.started && result.isActive, "Microbreak should start at 20 valid minutes")
    var interrupted = tracker
    let stale = interrupted.update(facePresent: true, at: 1_206, paused: false)
    try expect(stale.ended && !stale.isActive && stale.presenceSeconds == 0, "A tracking gap must cancel a stale prompt")
    for second in 1_201 ... 1_219 {
        result = tracker.update(facePresent: false, at: Double(second), paused: false)
    }
    try expect(result.isActive, "Absence shorter than 20 seconds should keep the prompt active")
    result = tracker.update(facePresent: false, at: 1_220, paused: false)
    try expect(result.ended && !result.isActive, "20 seconds of absence should end the prompt")

    tracker.reset(at: 2_000)
    _ = tracker.update(facePresent: true, at: 2_001, paused: false)
    result = tracker.update(facePresent: true, at: 2_100, paused: true)
    try expect(result.presenceSeconds == 0 && !result.isActive, "Pause should reset microbreak accumulation")
}

func checkCalendarHours() throws {
    var calendar = Calendar(identifier: .gregorian)
    calendar.timeZone = TimeZone(identifier: "America/New_York")!
    let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    defer { try? FileManager.default.removeItem(at: root) }
    let store = HistoryStore(storageDirectory: root)
    for (month, day, hours) in [(3, 8, 23), (6, 1, 24), (11, 1, 25)] {
        let start = calendar.date(from: DateComponents(year: 2026, month: month, day: day))!
        for i in 0..<hours {
            try store.appendMinute(blinks: i + 1, minuteStart: start.addingTimeInterval(Double(i * 3600 + 3540)))
        }
        let report = try store.report(from: start, through: start, grain: .hour, calendar: calendar)
        try expect(report.periods.count == hours, "Calendar day must contain \(hours) hours")
        try expect(report.periods.compactMap(\.totalBlinks) == Array(1...hours), "Every hour is included once")
        let summary = try store.todayHourly(now: start, calendar: calendar)
        try expect(summary.map(\.totalBlinks) == Array(1...hours) && Set(summary.map(\.id)).count == hours,
                   "The hourly summary keeps both occurrences of the repeated hour")
    }
}

func checkHistoryWeightedAggregationAndMissingValues() throws {
    let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString, isDirectory: true)
    let store = HistoryStore(storageDirectory: root)
    var calendar = Calendar(identifier: .gregorian)
    calendar.timeZone = TimeZone(secondsFromGMT: 0)!
    let day = ISO8601DateFormatter().date(from: "2026-05-14T00:00:00Z")!

    try store.appendMinute(MinuteBlinkRecord(bucketStart: day.addingTimeInterval(9 * 3_600), blinks: 0, validSeconds: 60))
    try store.appendMinute(MinuteBlinkRecord(bucketStart: day.addingTimeInterval(9 * 3_600 + 60), blinks: 30, validSeconds: 60))
    try store.appendMinute(MinuteBlinkRecord(bucketStart: day.addingTimeInterval(10 * 3_600), blinks: nil, validSeconds: 12, missingReason: "insufficient_tracking"))

    let report = try store.report(from: day, through: day, grain: .hour, calendar: calendar)
    try expect(report.summary.totalBlinks == 30, "True zero must remain in the weighted total")
    try expect(report.summary.recordedMinutes == 2, "Missing records must not count as recorded minutes")
    try expect(report.summary.validSeconds == 120, "The support prompt must exclude invalid minutes")
    try expect(abs((report.summary.averageRate ?? -1) - 15) < 0.001, "Average should be weighted by recorded minutes")
    try expect(report.missingRecords == 1, "Explicitly missing records should remain distinct")
    try expect(report.periods[9].totalBlinks == 30 && report.periods[10].totalBlinks == nil, "Hourly buckets should preserve zero-versus-missing semantics")

    let csv = try store.csv(from: day, through: day, calendar: calendar)
    try expect(csv.contains("bucket_start,local_date,local_time,blinks"), "CSV should expose minute-level columns")
    try expect(csv.contains("insufficient_tracking"), "CSV should preserve missing reasons")

    // Thirty seconds with 10 blinks is 20/min. A legacy minute has no
    // measured duration and cannot contribute to the support prompt.
    let next = day.addingTimeInterval(86_400)
    try store.appendMinute(MinuteBlinkRecord(bucketStart: next, blinks: 10, validSeconds: 30))
    let partial = try store.report(from: next, through: next, grain: .hour, calendar: calendar)
    try expect(partial.summary.averageRate == 20 && partial.periods[0].averageRate == 20,
               "Both the summary and chart must use tracked seconds")
    try store.appendMinute(MinuteBlinkRecord(bucketStart: next.addingTimeInterval(60), blinks: 8))
    let mixed = try store.report(from: next, through: next, grain: .day, calendar: calendar)
    try expect(mixed.summary.averageRate == 12 && mixed.summary.validSeconds == 30,
               "Unknown legacy exposure counts as one reporting minute only")
    let hourly = try store.todayHourly(now: next, calendar: calendar)
    let daily = try store.loadDailyStats(days: 1, now: next, calendar: calendar)
    try expect(hourly.first?.averageRate == 12 && daily.first?.averageRate == 12,
               "All historical views should use the same exposure-weighted rate")
}

func checkLegacyMacHistoryMigration() throws {
    let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString, isDirectory: true)
    try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
    let file = root.appendingPathComponent("blink_data.json")
    let legacy = """
    {"records":[{"minuteStart":"2026-05-14T09:00:00Z","blinks":0},{"minuteStart":"2026-05-14T09:01:00Z","blinks":18}]}
    """
    try legacy.data(using: .utf8)!.write(to: file, options: .atomic)

    let store = HistoryStore(storageDirectory: root)
    let records = try store.loadRecords()
    try expect(records.compactMap(\.blinks) == [0, 18], "Old Mac records should load without dropping true zero")
    try store.appendMinute(MinuteBlinkRecord(bucketStart: Date(), blinks: 12))
    let backup = root.appendingPathComponent("blink_data.legacy-backup.json")
    try expect(FileManager.default.fileExists(atPath: backup.path), "Migrating old Mac history should preserve a backup")
}

func checkWindowsHistoryAndBadFileProtection() throws {
    let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString, isDirectory: true)
    try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
    let file = root.appendingPathComponent("blink_data.json")
    let windows = """
    {"days":{"2026-05-14":[{"minute":0,"time":"09:00","blinks":0},{"minute":1,"time":"09:01","blinks":20}]}}
    """
    try windows.data(using: .utf8)!.write(to: file, options: .atomic)
    let store = HistoryStore(storageDirectory: root)
    let localDay = Calendar(identifier: .gregorian).date(from: DateComponents(year: 2026, month: 5, day: 14))!
    let report = try store.report(
        from: localDay, through: localDay, grain: .day
    )
    try expect(report.summary.totalBlinks == 20 && report.summary.recordedMinutes == 2, "Windows history should preserve true zero")
    try expect(abs((report.summary.averageRate ?? -1) - 10) < 0.001, "Windows history average should use saved minutes")

    let badRoot = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString, isDirectory: true)
    try FileManager.default.createDirectory(at: badRoot, withIntermediateDirectories: true)
    let badFile = badRoot.appendingPathComponent("blink_data.json")
    let badData = Data("{not-json".utf8)
    try badData.write(to: badFile)
    let badStore = HistoryStore(storageDirectory: badRoot)
    do {
        try badStore.appendMinute(MinuteBlinkRecord(bucketStart: Date(), blinks: 1))
        throw CheckFailure.failed("Appending to bad history should fail")
    } catch is HistoryStoreError {
        let preserved = try Data(contentsOf: badFile)
        try expect(preserved == badData, "Bad history must remain byte-for-byte unchanged")
    }
}

func checkSettingsPersistenceAndBackwardDefaults() throws {
    let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString, isDirectory: true)
    let fileURL = root.appendingPathComponent("config.json")
    var settings = AppSettings.default
    settings.alertDelaySeconds = 11
    settings.soundTheme = .sharp
    settings.minClosedFrames = 3
    settings.previewVisible = false
    settings.language = .zh

    let store = SettingsStore(fileURL: fileURL)
    try store.save(settings)
    let reloaded = SettingsStore(fileURL: fileURL)
    try expect(reloaded.settings == settings, "All current preferences should persist")

    try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
    let oldJSON = """
    {"alertDelaySeconds":9,"language":"en"}
    """.data(using: .utf8)!
    try oldJSON.write(to: fileURL, options: .atomic)
    let migrated = SettingsStore(fileURL: fileURL)
    try expect(migrated.settings.alertDelaySeconds == 9, "Known legacy settings should load")
    try expect(migrated.settings.soundTheme == AppSettings.default.soundTheme, "New fields should receive safe defaults")
    try expect(migrated.settings.minClosedFrames == 0 && migrated.settings.minClosedMilliseconds == 0,
               "Legacy preferences should keep automatic blink confirmation")
    let conflicting = Data(#"{"minClosedFrames":11,"minClosedMilliseconds":180}"#.utf8)
    let clamped = try JSONDecoder().decode(AppSettings.self, from: conflicting)
    try expect(clamped.minClosedFrames == 10 && clamped.minClosedMilliseconds == 0,
               "A stored frame requirement overrides the time gate")

    let badData = Data("{broken".utf8)
    try badData.write(to: fileURL, options: .atomic)
    let recovered = SettingsStore(fileURL: fileURL)
    try expect(recovered.loadError != nil, "Malformed settings should surface a load error")
    try recovered.save(.default)
    let backup = root.appendingPathComponent("config.invalid-backup.json")
    let backupData = try Data(contentsOf: backup)
    try expect(backupData == badData, "Malformed settings should be backed up before recovery")
}

let checks: [(String, () throws -> Void)] = [
    ("startup and privacy migration", checkStartupAndPrivacy),
    ("overlapping camera interruptions", checkCameraInterruptions),
    ("rest and frame timeout", checkRestRateAndFrameTimeout),
    ("minute strip labels", checkMinuteStripLabels),
    ("continuous rate scale and minute tints", checkRateScale),
    ("history privacy lifecycle", checkHistoryPrivacyLifecycle),
    ("history retention and clear", checkHistoryRetention),
    ("protected CSV export", checkExportProtection),
    ("first-open display and bounded interpolation", checkReadingClock),
    ("adaptive capture and measured intervals", checkCapturePolicy),
    ("low angle and narrow calibration", checkLowAngle),
    ("early bilateral reopening", checkEarlyReopening),
    ("conflicting eye evidence", checkConflictingEvidence),
    ("scored manual gates", checkScoredGates),
    ("official update policy", checkReleasePolicy),
    ("turning gaze and manual gates", checkTurns),
    ("one to ten samples and turn expiry", checkManualRuns),
    ("uncertain, low and sustained eyes", checkObservationStates),
    ("open clock and audio decisions", checkOpenClock),
    ("minute edge and pending time", checkPendingMinutes),
    ("presence and silent breaks", checkPresenceAndBreaks),
    ("visibility and display cadence", checkVisibilityAndDisplay),
    ("three-stage reminders", checkThreeStageReminderContract),
    ("blink detection", checkBlinkDetectionCountsClosedToOpenTransitions),
    ("recent relative baseline", checkBlinkDetectionUsesRecentRelativeBaseline),
    ("side gaze and blinks", checkSideGazeAndBlinks),
    ("closure confirmation", checkClosureConfirmation),
    ("live rate and minute buckets", checkLiveRateAndMinuteBuckets),
    ("microbreak timing", checkMicrobreakTimingAndFaceGrace),
    ("calendar hours", checkCalendarHours),
    ("history aggregation", checkHistoryWeightedAggregationAndMissingValues),
    ("legacy Mac history", checkLegacyMacHistoryMigration),
    ("Windows history and bad files", checkWindowsHistoryAndBadFileProtection),
    ("settings persistence", checkSettingsPersistenceAndBackwardDefaults)
]

do {
    for (name, check) in checks {
        try check()
        print("PASS \(name)")
    }
    print("All DrylessCore checks passed")
} catch {
    fputs("FAIL \(error)\n", stderr)
    exit(1)
}
