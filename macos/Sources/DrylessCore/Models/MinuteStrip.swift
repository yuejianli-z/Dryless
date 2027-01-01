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

    // Keep consecutive minutes in equal, readable rows on both narrow cards.
    public static func columns(slots: Int, width: Double) -> Int {
        if width >= Double(slots) * 14 { return slots }
        if slots == 60 { return width >= 420 ? 30 : 20 }
        return 15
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
