import Foundation

enum Formatters {
    static func seconds(_ value: TimeInterval) -> String {
        String(format: "%.1fs", value)
    }

    static func oneDecimal(_ value: Double) -> String {
        String(format: "%.1f", value)
    }

    static func rate(_ value: Double) -> String {
        // A sparse but nonzero window must not look like a minute with no blinks.
        if value > 0 && value < 0.1 { return "<0.1" }
        return oneDecimal(value)
    }

    static func optionalRate(_ value: Double?) -> String {
        value.map(rate) ?? "-"
    }

    static func chartClock(_ locale: Locale) -> Date.FormatStyle {
        // Omitting AM/PM alone leaves English hours ambiguous on a 12-hour clock.
        var components = Locale.Components(locale: locale)
        components.hourCycle = .zeroToTwentyThree
        return .dateTime.hour(.twoDigits(amPM: .omitted)).locale(Locale(components: components))
    }

    static func duration(_ value: TimeInterval) -> String {
        let total = max(0, Int(value))
        let hours = total / 3600
        let minutes = (total % 3600) / 60
        let seconds = total % 60
        if hours > 0 {
            return "\(hours)h \(minutes)m"
        }
        return "\(minutes)m \(seconds)s"
    }
}
