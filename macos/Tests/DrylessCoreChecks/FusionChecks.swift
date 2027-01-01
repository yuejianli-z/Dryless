import DrylessCore
import Foundation

private struct Trace {
    var engine: BlinkDetectionEngine
    var clock = OpenEyeClock()
    var index = 0

    init(_ frames: Int = 0, _ ms: Int = 0, ratio: Double = 0.75) {
        engine = BlinkDetectionEngine(settings: AppSettings(blinkRatioThreshold: ratio,
            minClosedFrames: frames, minClosedMilliseconds: ms))
    }

    @discardableResult
    mutating func feed(_ pair: (Double, Double), _ scores: EyeScores?, _ count: Int = 1) -> BlinkDetectionResult {
        let sample = EyeMeasurement(faceDetected: true, leftOpenness: pair.0, rightOpenness: pair.1, scores: scores)
        var result: BlinkDetectionResult!
        for _ in 0..<count {
            let t = Double(index) / 30
            result = engine.process(sample, at: Date(timeIntervalSinceReferenceDate: t))
            clock.sample(at: t, state: result.state, blinked: result.blinked)
            index += 1
        }
        return result
    }
}

private let up = EyeScores(left: 0.98, right: 0.97)
private let down = EyeScores(left: 0.03, right: 0.01)
private let wide = (0.29, 0.27), shutPair = (0.045, 0.055)

func checkLowAngle() throws {
    var t = Trace()
    let narrow = (0.088, 0.043)
    try expect(t.feed(narrow, up, 20).state == .open, "Low angle must calibrate from two high scores")
    try expect(t.feed((0.01, 0.01), down, 2).state == .closed, "Bilateral dip")
    try expect(t.feed(narrow, up).blinked && t.clock.elapsed == 0, "Frame 23 must count")
    let unsure = EyeScores(left: 0.75, right: 0.52)
    var u = Trace()
    try expect(u.feed((0.085, 0.04), unsure, 15).state == .calibrating, "Need motion")
    u.feed((0.012, 0.012), down, 3)
    let ready = u.feed((0.085, 0.04), unsure, 2)
    try expect(ready.eyeOpen && ready.totalBlinks == 0, "Calibrate without counting the gesture")
    var cold = Trace()
    try expect(cold.feed(shutPair, down, 300).state == .calibrating && cold.clock.elapsed == 0, "Closed startup")
    try expect(cold.feed(wide, up, 8).totalBlinks == 0, "No phantom blink")
    var geometry = Trace()
    try expect(geometry.feed(narrow, nil, 20).state == .calibrating, "No relaxation without independent scores")
}

func checkEarlyReopening() throws {
    var t = Trace()
    t.feed(wide, up, 30)
    t.feed((0.02, 0.03), down, 3)
    try expect(!t.feed((0.05, 0.14), up).eyeOpen, "Both eyes must rise")
    let r = t.feed((0.12, 0.11), up)
    try expect(r.eyeOpen && r.blinked && t.clock.elapsed == 0, "First credible reopening at frame 35")
    try expect(t.feed(wide, up, 3).totalBlinks == 1, "Only one reopening")
}

func checkConflictingEvidence() throws {
    var t = Trace()
    t.feed(wide, up, 30)
    let conflict = t.feed(wide, down, 300)
    try expect(conflict.state == .unknown && t.clock.elapsed == 0, "Scores conflict with motion")
    try expect(t.feed(wide, up).totalBlinks == 0, "Conflict cannot create a blink")
    t.feed(shutPair, down, 55)
    t.feed(shutPair, EyeScores(left: 0.05, right: 0.97))
    try expect(t.feed(shutPair, down, 60).state != .resting, "Conflicting scores restart rest confirmation")
    try expect(t.feed(shutPair, down).state == .resting, "Two full seconds with consistent evidence")
    try expect(t.feed(wide, up).totalBlinks == 0, "No blink from resting")
    var wink = Trace()
    wink.feed(wide, up, 30)
    try expect(wink.feed((0.04, 0.29), EyeScores(left: 0.04, right: 0.95), 100).state == .unknown, "One eye")
}

func checkScoredGates() throws {
    for minimum in 1...10 {
        var t = Trace(minimum)
        t.feed(wide, up, 20)
        if minimum > 1 { t.feed(shutPair, down, minimum - 1) }
        try expect(!t.feed(wide, up).blinked, "A score cannot supply an extra frame")
        t.feed(shutPair, down, minimum)
        t.index += 10
        try expect(!t.feed(wide, up).blinked, "Disarm across a stall")
        t.feed(shutPair, down, minimum)
        try expect(t.feed(wide, up).blinked, "Observed consecutive samples")
    }
    var interrupted = Trace(2, ratio: 0.60)
    interrupted.feed((0.30, 0.30), up, 12)
    interrupted.feed(shutPair, down)
    interrupted.feed((0.03, 0.30), EyeScores(left: 0.02, right: 0.98))
    let partial = interrupted.feed((0.195, 0.195), EyeScores(left: 0.5, right: 0.5), 5)
    try expect(partial.state == .opening && interrupted.clock.elapsed == 0,
               "Occlusion must not resume the reminder on partial reopening")
    let full = interrupted.feed((0.30, 0.30), up)
    try expect(full.eyeOpen && full.totalBlinks == 0, "Interrupted closure must not qualify")
    var time = Trace(0, 80)
    time.feed(wide, up, 12)
    time.feed(shutPair, down, 2)
    try expect(!time.feed(wide, up).blinked, "Manual duration gate")
    time.feed(shutPair, down, 4)
    try expect(time.feed(wide, up).blinked, "Duration reached")
}

func checkCapturePolicy() throws {
    var policy = SamplingPolicy()
    for i in 0...20 { policy.observed(at: Double(i)/20, face: true, visible: true) { [] } }
    try expect(policy.rate.hertz == 20, "Use recent samples for the interval hint")
    for n in 1...5 {
        let due = policy.shouldDetect(at: 1.03, frame: 11, interval: n, visible: true, fast: false, motion: false) { [] }
        try expect(due == (n == 1), "Respect configured sample spacing")
    }
    try expect(policy.shouldDetect(at: 1.03, frame: 11, interval: 5, visible: true, fast: false, motion: true) { [] },
               "Motion wakes the detector")
    for i in 1...6 { policy.observed(at: 1+Double(i)/10, face: false, visible: false) { [4,4] } }
    try expect(policy.rate.hertz == nil, "Discard stale sample rate")
    try expect(!policy.shouldDetect(at: 1.65, frame: 21, interval: 1, visible: false, fast: false, motion: false) { [6,6] },
               "No full detection on hidden quiet scenes")
    try expect(policy.shouldDetect(at: 1.67, frame: 22, interval: 1, visible: false, fast: false, motion: false) { [15,1] },
               "A returning person wakes tracking")
}

func checkReadingClock() throws {
    var display = ReadingClock()
    display.sync(elapsed: 9.98, count: 0, stamp: 30, now: 30, running: true)
    try expect(abs(display.read(at: 31)-10.08) < 1e-8, "No more than 100 ms of extrapolation")
    display.sync(elapsed: 0, count: 1, stamp: 31, now: 31.08, running: true)
    try expect(display.read(at: 31.08) == 0, "Reset immediately on the first open sample")
    try expect(abs(display.read(at: 31.13)-0.05) < 1e-8, "First 50 ms tick")
    display.sync(elapsed: 0.03, count: 1, stamp: 31.14, now: 31.15, running: false)
    try expect(abs(display.read(at: 35)-0.05) < 1e-8, "No backwards jitter or hidden ticking")
    display.sync(elapsed: nil, count: 1, stamp: 35, now: 35, running: false)
    try expect(display.read(at: 36) == 0, "Clear stale reading")
}

func checkExportProtection() throws {
    let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    defer { try? FileManager.default.removeItem(at: folder) }
    let store = HistoryStore(storageDirectory: folder)
    let now = Date()
    let csv = folder.appendingPathComponent("report.csv")
    try store.appendMinute(MinuteBlinkRecord(bucketStart: now, blinks: 0, validSeconds: 40, sessionID:"  =12+2"))
    try store.appendMinute(MinuteBlinkRecord(bucketStart: now, blinks: nil, validSeconds: 2, missingReason:"@x,\r\""))
    try store.exportSnapshot().exportCSV(from: now, through: now, to: csv)
    let bytes = try Data(contentsOf: csv)
    let text = String(decoding: bytes, as: UTF8.self)
    try expect(text.hasPrefix("\u{feff}bucket_start") && text.contains(",0,40.000,'  =12+2") &&
               text.contains(",,2.000,,\"'@x,\r\"\"\""), "Export zero, gaps and safe spreadsheet cells")
    let calendar = Calendar.current
    let today = calendar.startOfDay(for: now)
    let earlier = calendar.date(byAdding: .day, value: -45, to: today)!
    let recent = try store.report(from: today, through: today, grain: .automatic)
    try expect(recent.exportRange(isReloading: true) == nil, "Block stale CSV while All is loading")
    let empty = try store.report(from: earlier, through: earlier, grain: .automatic)
    try expect(empty.exportRange(isReloading: false) == nil, "No export without rows")
    try store.appendMinute(MinuteBlinkRecord(bucketStart: earlier, blinks: nil, validSeconds: 2))
    let all = try store.report(from: earlier, through: today, grain: .automatic)
    try expect(all.exportRange(isReloading: false) == (earlier...today), "Use resolved dates including missing rows")
    try Data("invalid".utf8).write(to: folder.appendingPathComponent("blink_data.json"))
    do {
        try store.exportCSV(from: now, through: now, to: csv)
        throw CheckFailure.failed("Expected failure reading a damaged history")
    } catch is HistoryStoreError {}
    let preserved = try Data(contentsOf: csv)
    try expect(preserved == bytes, "Failed export must leave an existing CSV intact")
}
