import DrylessCore
import Foundation

func checkRestRateAndFrameTimeout() throws {
    try checkExposureThreshold()
    var window = LiveBlinkWindow(startUptime: 0, startDate: Date(timeIntervalSince1970: 0), sessionID: "rest")
    var filter = MonitorFilter()
    var cues = CuePolicy()
    @discardableResult
    func observe(_ now: Double, _ state: EyeState, blink: Bool = false) throws -> LiveBlinkSnapshot {
        let sample = try window.sample(at: now, state: state, blinked: blink)
        filter.update(at: now, state: state, rate: sample.rate)
        let cue = cues.sample(at: now, state: state, blinked: blink, presence: .face, paused: false, settings: .default)
        if state == .resting {
            try expect(cue.elapsed == 0 && cue.level == nil && cue.event == nil, "Rest must suspend open-eye reminders")
        }
        return sample
    }

    for tick in 0...180 {
        try observe(Double(tick) / 4, .open, blink: tick == 100)
    }
    for tick in 181...188 { try observe(Double(tick) / 4, .closed) }
    let resting = try observe(47.25, .resting)
    try expect(resting.validSeconds == 45 && resting.blinks == 1 && filter.shown == .resting &&
               filter.rate == 60.0 / 45, "Rest excludes the entire closure but keeps a qualified 60-second rate")
    let minute = try observe(60, .resting)
    try expect(minute.completedMinutes.first?.validSeconds == 45 && minute.completedMinutes.first?.blinks == 1,
               "A completed minute cannot include resting time")
    let boundary = try observe(75, .resting)
    try expect(boundary.validSeconds == 30 && filter.rate == 2, "The inclusive 30-second boundary keeps the ring visible")
    let expired = try observe(75.01, .resting)
    try expect(expired.rate == nil && filter.rate == nil, "An expired rate disappears immediately during rest")
    let reopened = try observe(75.1, .open)
    try expect(reopened.validSeconds < 30 && reopened.blinks == 1, "Reopening does not fill the resting gap")
    for tick in 1...120 { try observe(75.1 + Double(tick) / 4, .open) }
    try observe(105.2, .resting)
    try expect(filter.rate == 0, "A measured zero remains visible during rest")
    try observe(106, .absent)
    try expect(filter.rate == nil, "Losing the face still clears the visible rate")

    var clock = CameraFrameClock()
    try expect(!clock.isStalled(at: 10), "The first frame belongs to the separate startup timeout")
    clock.receivedFrame(at: 10)
    try expect(!clock.isStalled(at: 12.999) && clock.isStalled(at: 13),
               "Three uninterrupted seconds without a frame trigger disconnect")
    clock.receivedFrame(at: 12.9)
    clock.receivedFrame(at: 10)
    try expect(!clock.isStalled(at: 13) && clock.isStalled(at: 15.9),
               "A fresh frame restarts the full timeout and a stale timestamp cannot undo it")
    for late in [13.0, 13.05] {
        var stream = CameraFrameClock()
        stream.receivedFrame(at: 10)
        let arrival = stream.receivedFrame(at: late)
        try expect(arrival == .disconnected && stream.isStalled(at: 13.06),
                   "A late buffer cannot erase the timeout before a delayed watchdog check")
    }
    var fresh = CameraFrameClock(startDeadline: 18)
    let first = fresh.receivedFrame(at: 17.999)
    let early = fresh.receivedFrame(at: 20.998)
    let stale = fresh.receivedFrame(at: 19)
    try expect(first == .accepted && early == .accepted && stale == .ignored &&
               !fresh.isStalled(at: 21), "Just-in-time buffers refresh only the current clock")
    var pending = CameraFrameClock(startDeadline: 18)
    let timedOut = pending.receivedFrame(at: 18)
    try expect(timedOut == .startupTimeout && !pending.isStalled(at: 24),
               "The first buffer has its own deadline, independent of frame loss")
    var slow = CameraFrameClock()
    slow.receivedFrame(at: 10, processingOnCaptureQueue: true)
    try expect(!slow.isStalled(at: 13.05), "Slow analysis is not a disconnected camera")
    slow.finishedProcessing(at: 14)
    try expect(!slow.isStalled(at: 16.999) && slow.isStalled(at: 17),
               "Once analysis finishes, a blocked camera must still time out")
    let nextFrame = slow.receivedFrame(at: 14.05, processingOnCaptureQueue: true)
    slow.finishedProcessing(at: 14.06)
    try expect(nextFrame == .accepted && slow.isStalled(at: 17.05),
               "Normal processing time must not extend the deadline")
    clock = CameraFrameClock()
    for tick in 0...120 {
        let t = 20 + Double(tick) / 10
        clock.receivedFrame(at: t)
        try expect(!clock.isStalled(at: t), "Receiving frames with no face or inference keeps capture alive")
    }
    clock = CameraFrameClock()
    try expect(!clock.isStalled(at: 40), "An old session cannot time out a new one")
}

private func checkExposureThreshold() throws {
    let anchor = Date(timeIntervalSince1970: 0)
    let lower = 30.0 - 1e-8
    let upper = 30.0 + 1e-8
    for (seconds, expected) in [(29.999, 29.999), (lower.nextDown, lower.nextDown),
                               (lower, 30.0), (29.999999999985, 30.0),
                               (30.0, 30.0), (upper, 30.0), (upper.nextUp, upper.nextUp)] {
        var window = LiveBlinkWindow(startUptime: 0, startDate: anchor, sessionID: "threshold")
        for tick in 0..<240 { _ = try window.sample(at: Double(tick) / 8, state: .open, blinked: tick == 80) }
        let live = try window.sample(at: seconds, state: .open, blinked: false)
        let rate = expected >= 30 ? 60 / expected : nil
        try expect(live.validSeconds == expected && live.rate == rate,
                   "Normalize only the inclusive 30-second tolerance in rolling data: \(seconds)")
        let sealed = try window.sample(at: 60, state: .resting, blinked: false).completedMinutes.first
        try expect(sealed?.validSeconds == expected && sealed?.blinks == (rate == nil ? nil : 1),
                   "Minute records must apply the same threshold before dropping a count")
        let record = MinuteBlinkRecord(bucketStart: anchor, blinks: 1, validSeconds: seconds)
        try expect(MinuteStrip.rate(for: record) == rate && MinuteStrip.weightedRate(for: [record]) == rate,
                   "Minute labels and means use the same normalized denominator")
    }

    let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
    defer { try? FileManager.default.removeItem(at: root) }
    let store = HistoryStore(storageDirectory: root)
    let file = root.appendingPathComponent("blink_data.json")
    let mac = """
    {"version":2,"records":[
      {"bucketStart":"2026-01-02T13:00:00Z","blinks":3,"validSeconds":29.99999999},
      {"bucketStart":"2026-01-02T13:01:00Z","blinks":8,"validSeconds":29.999}]}
    """
    let windows = """
    {"days":{"2026-01-02":[
      {"time":"13:00","blinks":3,"valid_seconds":29.99999999},
      {"time":"13:01","blinks":8,"valid_seconds":29.999}]}}
    """
    for input in [mac, windows] {
        try Data(input.utf8).write(to: file)
        let rows = try store.loadRecords()
        try expect(rows.count == 2 && rows[0].validSeconds == 30 && rows[0].blinks == 3 &&
                   MinuteStrip.weightedRate(for: rows) == 6, "Keep borderline minutes from either historical format")
        let report = try store.report(from: rows[0].bucketStart, through: rows[1].bucketStart, grain: .hour)
        try expect(report.summary.validSeconds == 30 && report.summary.averageRate == 6 &&
                   report.summary.totalBlinks == 3 && report.missingRecords == 1,
                   "Historical summaries exclude unqualified minutes without changing the denominator")
        let csv = try store.csv(from: rows[0].bucketStart, through: rows[1].bucketStart)
        try expect(csv.contains(",3,30.000,") && csv.contains(",,29.999,"),
                   "CSV distinguishes a qualified borderline count from missing observations")
    }
}
