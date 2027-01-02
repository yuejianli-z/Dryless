import Foundation

public enum EyeState: Equatable {
    case absent, calibrating, unknown, open, closed, opening, resting

    public var observed: Bool { self == .open || self == .closed || self == .opening }
}

public enum Presence: Equatable {
    case checking, face, person, away

    public var present: Bool { self == .face || self == .person }
}

public struct EyeScores: Equatable {
    public let left: Double
    public let right: Double
    public init(left: Double, right: Double) {
        self.left = left
        self.right = right
    }
    public var lower: Double { min(left, right) }
    public var upper: Double { max(left, right) }
    public var valid: Bool { (0...1).contains(left) && (0...1).contains(right) }
}

public struct EyeMeasurement: Equatable {
    public var faceDetected: Bool
    public var eyesTracked: Bool
    public var sideView: Bool
    public var presence: Presence
    public var scores: EyeScores?
    public var leftOpenness: Double
    public var rightOpenness: Double

    public init(faceDetected: Bool, leftOpenness: Double, rightOpenness: Double, eyesTracked: Bool = true,
                sideView: Bool = false, presence: Presence = .checking, scores: EyeScores? = nil) {
        self.scores = scores
        self.faceDetected = faceDetected
        self.eyesTracked = faceDetected && eyesTracked
        self.sideView = sideView
        self.presence = faceDetected ? .face : presence
        self.leftOpenness = leftOpenness
        self.rightOpenness = rightOpenness
    }

    public var openness: Double {
        max(leftOpenness, rightOpenness)
    }
}

public struct BlinkDetectionResult: Equatable {
    public var faceDetected: Bool
    public var state: EyeState
    public var measurementValid: Bool { state.observed }
    public var eyeOpen: Bool { state == .open }
    public var blinked: Bool
    public var totalBlinks: Int
    public var baseline: Double?
    public var ratio: Double?

    public static func missing(totalBlinks: Int) -> Self {
        Self(faceDetected: false, state: .absent, blinked: false, totalBlinks: totalBlinks, baseline: nil, ratio: nil)
    }
}

public struct MinuteBlinkRecord: Sendable, Codable, Equatable, Identifiable {
    public var bucketStart: Date
    public var blinks: Int?
    public var validSeconds: Double?
    public var sessionID: String?
    public var missingReason: String?

    public init(
        bucketStart: Date,
        blinks: Int?,
        validSeconds: Double? = nil,
        sessionID: String? = nil,
        missingReason: String? = nil
    ) {
        self.bucketStart = bucketStart
        self.blinks = blinks.map { max(0, $0) }
        self.validSeconds = validSeconds.map { LiveBlinkWindow.normalizedExposure(max(0, min(60, $0))) }
        self.sessionID = sessionID
        self.missingReason = missingReason
    }

    public var id: String {
        "\(sessionID ?? "legacy")-\(bucketStart.timeIntervalSinceReferenceDate)"
    }

    private enum CodingKeys: String, CodingKey {
        case bucketStart
        case minuteStart
        case blinks
        case validSeconds
        case sessionID
        case missingReason
    }

    public init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        if let value = try? container.decode(Date.self, forKey: .bucketStart) {
            bucketStart = value
        } else {
            bucketStart = try container.decode(Date.self, forKey: .minuteStart)
        }
        blinks = try? container.decodeIfPresent(Int.self, forKey: .blinks)
        validSeconds = (try? container.decodeIfPresent(Double.self, forKey: .validSeconds))
            .map(LiveBlinkWindow.normalizedExposure)
        sessionID = try? container.decodeIfPresent(String.self, forKey: .sessionID)
        missingReason = try? container.decodeIfPresent(String.self, forKey: .missingReason)
    }

    public func encode(to encoder: Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode(bucketStart, forKey: .bucketStart)
        try container.encodeIfPresent(blinks, forKey: .blinks)
        try container.encodeIfPresent(validSeconds, forKey: .validSeconds)
        try container.encodeIfPresent(sessionID, forKey: .sessionID)
        try container.encodeIfPresent(missingReason, forKey: .missingReason)
    }
}

public struct DailyBlinkStats: Equatable, Identifiable {
    public var date: Date
    public var averageRate: Double
    public var minimumRate: Double
    public var maximumRate: Double
    public var totalBlinks: Int
    public var recordedMinutes: Int
    public var minuteRates: [Double]

    public init(
        date: Date,
        averageRate: Double,
        minimumRate: Double,
        maximumRate: Double,
        totalBlinks: Int,
        recordedMinutes: Int,
        minuteRates: [Double]
    ) {
        self.date = date
        self.averageRate = averageRate
        self.minimumRate = minimumRate
        self.maximumRate = maximumRate
        self.totalBlinks = totalBlinks
        self.recordedMinutes = recordedMinutes
        self.minuteRates = minuteRates
    }

    public var id: Date { date }
}

public struct HourlyBlinkStats: Equatable, Identifiable {
    public let id: Int
    public var hour: Int
    public var averageRate: Double
    public var totalBlinks: Int
    public var recordedMinutes: Int

    public init(hour: Int, averageRate: Double, totalBlinks: Int, recordedMinutes: Int, slot: Int? = nil) {
        self.id = slot ?? hour
        self.hour = hour
        self.averageRate = averageRate
        self.totalBlinks = totalBlinks
        self.recordedMinutes = recordedMinutes
    }

}

public enum HistoryGrain: String, CaseIterable, Equatable, Identifiable {
    case automatic
    case hour
    case day
    case week
    case month

    public var id: String { rawValue }
}

public struct HistoryPeriod: Equatable, Identifiable {
    public var durationMinutes: Double = 0
    public var start: Date
    public var end: Date
    public var naturalStart: Date
    public var isPartial: Bool
    public var recordedMinutes: Int
    public var totalBlinks: Int?
    public var averageRate: Double?
    public var recordedDays: Int

    public init(
        start: Date,
        end: Date,
        naturalStart: Date,
        isPartial: Bool,
        recordedMinutes: Int,
        totalBlinks: Int?,
        averageRate: Double?,
        recordedDays: Int
    ) {
        self.start = start
        self.end = end
        self.naturalStart = naturalStart
        self.isPartial = isPartial
        self.recordedMinutes = recordedMinutes
        self.totalBlinks = totalBlinks
        self.averageRate = averageRate
        self.recordedDays = recordedDays
    }

    public var id: Date { start }
}

public struct HistorySummary: Equatable {
    public var durationMinutes: Double = 0
    public var totalBlinks: Int
    public var recordedMinutes: Int
    public var recordedDays: Int
    public var averageRate: Double?
    public var validSeconds: Double = 0

    public static let empty = HistorySummary(totalBlinks: 0, recordedMinutes: 0, recordedDays: 0, averageRate: nil)
}

public struct HistoryReport: Equatable {
    public var startDate: Date
    public var endDate: Date
    public var grain: HistoryGrain
    public var summary: HistorySummary
    public var periods: [HistoryPeriod]
    public var missingRecords: Int

    public func exportRange(isReloading: Bool) -> ClosedRange<Date>? {
        guard !isReloading, summary.recordedMinutes > 0 || missingRecords > 0 else { return nil }
        return startDate...endDate
    }

    public init(
        startDate: Date,
        endDate: Date,
        grain: HistoryGrain,
        summary: HistorySummary,
        periods: [HistoryPeriod],
        missingRecords: Int
    ) {
        self.startDate = startDate
        self.endDate = endDate
        self.grain = grain
        self.summary = summary
        self.periods = periods
        self.missingRecords = missingRecords
    }
}
