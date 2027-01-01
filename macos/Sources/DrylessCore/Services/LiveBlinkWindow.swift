import Foundation

public enum LiveBlinkWindowError: Error {
    case nonMonotonicSample
}

public struct LiveBlinkSnapshot: Equatable {
    public var rate: Double?
    public var validSeconds: TimeInterval
    public var blinks: Int
    public var completedMinutes: [MinuteBlinkRecord]

    public init(rate: Double?, validSeconds: TimeInterval, blinks: Int, completedMinutes: [MinuteBlinkRecord]) {
        self.rate = rate
        self.validSeconds = validSeconds
        self.blinks = blinks
        self.completedMinutes = completedMinutes
    }
}

public struct LiveBlinkWindow {
    public static let windowSeconds: TimeInterval = 60
    public static let minimumValidSeconds: TimeInterval = 30
    public static let maximumSampleGap = OpenEyeClock.maxGap

    // Apply only to accumulated exposure. Never move sample, blink, or minute boundaries.
    static func normalizedExposure(_ seconds: TimeInterval) -> TimeInterval {
        let lower = minimumValidSeconds - 1e-8
        let upper = minimumValidSeconds + 1e-8
        return (lower...upper).contains(seconds) ? minimumValidSeconds : seconds
    }

    private struct Span {
        var begin: TimeInterval
        var end: TimeInterval
    }

    private struct Bucket {
        var blinks = 0
        var validSeconds: TimeInterval = 0
    }

    private let startUptime: TimeInterval
    private let startDate: Date
    private let sessionID: String
    private var previousUptime: TimeInterval?
    private var lastOpen: TimeInterval?
    private var closedAt: TimeInterval?
    private var armed = false
    private var events: [TimeInterval] = []
    private var spans: [Span] = []
    private var buckets: [Int: Bucket] = [:]
    private var nextMinute = 0

    public init(startUptime: TimeInterval, startDate: Date, sessionID: String) {
        self.startUptime = startUptime
        self.startDate = startDate
        self.sessionID = sessionID
    }

    public mutating func sample(at uptime: TimeInterval, state: EyeState, blinked: Bool) throws -> LiveBlinkSnapshot {
        guard uptime.isFinite, uptime >= startUptime, previousUptime.map({ uptime >= $0 }) ?? true else {
            throw LiveBlinkWindowError.nonMonotonicSample
        }
        let delta = previousUptime.map { uptime - $0 } ?? 0
        previousUptime = uptime
        if delta > Self.maximumSampleGap || closedAt.map({ uptime - $0 >= OpenEyeClock.rest - 1e-9 }) == true {
            lastOpen = nil
            armed = false
        }
        // Do not seal the previous minute until we know which side of 800 ms this falls on.
        if (state == .closed || state == .opening) && armed {
            if closedAt == nil { closedAt = uptime }
            if lastOpen != nil { return snapshot(at: uptime, completed: []) }
            return closeMinutes(at: uptime)
        }
        closedAt = nil
        if state == .open {
            if let lastOpen, lastOpen < uptime { addExposure(from: lastOpen, to: uptime) }
            if blinked && armed && delta > 0 {
                events.append(uptime)
                buckets[minuteIndex(at: uptime), default: Bucket()].blinks += 1
            }
            lastOpen = uptime
            armed = true
        } else {
            lastOpen = nil
            if state != .unknown { armed = false }
        }
        return closeMinutes(at: uptime)
    }

    public mutating func finish() -> [MinuteBlinkRecord] {
        guard let previousUptime, closedAt != nil else { return [] }
        closedAt = nil
        lastOpen = nil
        armed = false
        return closeMinutes(at: previousUptime).completedMinutes
    }

    private mutating func closeMinutes(at uptime: TimeInterval) -> LiveBlinkSnapshot {
        let currentMinute = minuteIndex(at: uptime)
        var completed: [MinuteBlinkRecord] = []
        while nextMinute < currentMinute {
            let bucket = buckets.removeValue(forKey: nextMinute) ?? Bucket()
            let validSeconds = Self.normalizedExposure(min(Self.windowSeconds, bucket.validSeconds))
            let isValid = validSeconds >= Self.minimumValidSeconds
            completed.append(
                MinuteBlinkRecord(
                    bucketStart: startDate.addingTimeInterval(TimeInterval(nextMinute * 60)),
                    blinks: isValid ? bucket.blinks : nil,
                    validSeconds: validSeconds,
                    sessionID: sessionID,
                    missingReason: isValid ? nil : "insufficient_tracking"
                )
            )
            nextMinute += 1
        }

        return snapshot(at: uptime, completed: completed)
    }

    private mutating func snapshot(at uptime: TimeInterval, completed: [MinuteBlinkRecord]) -> LiveBlinkSnapshot {

        let cutoff = uptime - Self.windowSeconds
        events.removeAll { $0 <= cutoff }
        spans.removeAll { $0.end <= cutoff }
        let measured = spans.reduce(0.0) { total, span in
            total + (span.end - max(span.begin, cutoff))
        }
        let exposure = Self.normalizedExposure(min(Self.windowSeconds, measured))
        let rate = exposure >= Self.minimumValidSeconds
            ? Double(events.count) * 60 / exposure
            : nil

        return LiveBlinkSnapshot(
            rate: rate,
            validSeconds: exposure,
            blinks: events.count,
            completedMinutes: completed
        )
    }

    private func minuteIndex(at uptime: TimeInterval) -> Int {
        // (start + 60) - start can round just below 60. Use the same absolute
        // boundary as addExposure to keep the cursor advancing on every step.
        let index = Int((uptime - startUptime) / 60)
        if uptime >= startUptime + TimeInterval((index + 1) * 60) { return index + 1 }
        if index > 0 && uptime < startUptime + TimeInterval(index * 60) { return index - 1 }
        return index
    }

    private mutating func addExposure(from begin: TimeInterval, to end: TimeInterval) {
        // Keep separate spans only when tracking really broke. A continuous
        // minute now needs one span irrespective of the camera's frame rate.
        if spans.last?.end == begin {
            let lastIndex = spans.count - 1
            spans[lastIndex].end = end
        } else {
            spans.append(Span(begin: begin, end: end))
        }
        var cursor = begin
        while cursor < end {
            let index = minuteIndex(at: cursor)
            let boundary = startUptime + TimeInterval((index + 1) * 60)
            let segmentEnd = min(end, boundary)
            buckets[index, default: Bucket()].validSeconds += segmentEnd - cursor
            cursor = segmentEnd
        }
    }
}

/// Only usable video buffers refresh this clock. Startup has a separate
/// timeout until the first frame, independent of face detection or sampling.
public struct CameraFrameClock {
    public enum Arrival: Equatable {
        case accepted, ignored, startupTimeout, disconnected
    }

    private var lastFrame: TimeInterval?
    private let startDeadline: TimeInterval?
    private var processing = false
    private var waitingSince: TimeInterval?

    public init(startDeadline: TimeInterval? = nil) {
        self.startDeadline = startDeadline
    }

    // A delayed watchdog must not let a late buffer overwrite the last good timestamp.
    @discardableResult
    public mutating func receivedFrame(at uptime: TimeInterval, processingOnCaptureQueue: Bool = false) -> Arrival {
        guard uptime.isFinite, uptime > (lastFrame ?? -.infinity) else { return .ignored }
        if lastFrame == nil, let startDeadline, uptime >= startDeadline { return .startupTimeout }
        guard !isStalled(at: uptime) else { return .disconnected }
        lastFrame = uptime
        waitingSince = uptime
        processing = processingOnCaptureQueue
        return .accepted
    }

    // Inference and capture share one serial queue. A slow consumer cannot
    // receive another buffer until it returns, even with a healthy camera.
    public mutating func finishedProcessing(at uptime: TimeInterval) {
        guard processing, let lastFrame else { return }
        processing = false
        if uptime.isFinite, uptime - lastFrame > OpenEyeClock.maxGap { waitingSince = uptime }
    }

    public func isStalled(at uptime: TimeInterval) -> Bool {
        guard !processing, let waitingSince else { return false }
        return uptime >= waitingSince + 3
    }
}
