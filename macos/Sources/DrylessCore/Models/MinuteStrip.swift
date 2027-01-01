import Foundation

public enum MinuteStrip {
    // Old records without exposure metadata represent a full minute.
    private static func sample(_ record: MinuteBlinkRecord?) -> (blinks: Double, seconds: Double)? {
        guard let record, let blinks = record.blinks, blinks >= 0 else { return nil }
        let seconds = record.validSeconds.map(LiveBlinkWindow.normalizedExposure) ?? 60
        guard (LiveBlinkWindow.minimumValidSeconds...60).contains(seconds) else { return nil }
        return (Double(blinks), seconds)
    }

    public static func rate(for record: MinuteBlinkRecord?) -> Double? {
        sample(record).map { $0.blinks * 60 / $0.seconds }
    }

    public static func weightedRate(for records: [MinuteBlinkRecord]) -> Double? {
        var blinks = 0.0
        var seconds = 0.0
        for record in records {
            guard let sample = sample(record) else { continue }
            blinks += sample.blinks
            seconds += sample.seconds
        }
        return seconds > 0 ? blinks * 60 / seconds : nil
    }

    // Scale all window sizes against the same recent history, before label rounding.
    public static func ceiling(for records: [MinuteBlinkRecord]) -> Double {
        records.suffix(60).reduce(30.0) { max($0, rate(for: $1) ?? 0) }
    }

    public static func normalizedHeight(rate: Double, ceiling: Double) -> Double {
        guard rate.isFinite, ceiling.isFinite, ceiling > 0 else { return 0 }
        return min(1, max(0, rate / ceiling))
    }

    public static func index(at x: Double, width: Double, slots: Int) -> Int {
        guard slots > 1, width.isFinite, width > 0, x.isFinite, x > 0 else { return 0 }
        guard x < width else { return slots - 1 }

        // Compare the same left edges that the chart draws. Dividing x by a
        // fractional slot width can round a touch on the edge into the previous slot.
        let step = width / Double(slots)
        var lower = 0
        var upper = slots
        while upper - lower > 1 {
            let middle = lower + (upper - lower) / 2
            if step * Double(middle) <= x {
                lower = middle
            } else {
                upper = middle
            }
        }
        return lower
    }

    public static func label(rate: Double?, columnWidth: Double) -> String {
        guard let rate, rate.isFinite, rate >= 0 else { return "" }
        if columnWidth < 18 { return integerLabel(rate) }
        let decimal = String(format: "%.1f", rate)
        return decimal.hasSuffix(".0") ? String(decimal.dropLast(2)) : decimal
    }

    public static func integerLabel(_ rate: Double) -> String {
        String(format: "%.0f", rate.rounded())
    }
}
