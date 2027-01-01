// From macos/: swiftc Sources/DrylessMac/Support/Formatters.swift Tests/RateFormatting/Check.swift -o "$TMPDIR/rate-check" && "$TMPDIR/rate-check"
import Foundation

@main
struct RateFormattingCheck {
    static func main() {
        let cases: [(Double, String)] = [
            (0, "0.0"), (1.0 / 30, "<0.1"), (0.05, "<0.1"), (0.09999, "<0.1"),
            (0.1, "0.1"), (0.16, "0.2"), (6.3, "6.3"), (20, "20.0"), (27.4, "27.4")
        ]
        for (rate, expected) in cases {
            precondition(Formatters.rate(rate) == expected)
            precondition(Formatters.optionalRate(rate) == expected)
        }
        precondition(Formatters.optionalRate(nil) == "-")
        precondition(Formatters.oneDecimal(1.0 / 30) == "0.0")
        print("PASS: positive sub-0.1 rates, zero, missing, rounding, and unaffected duration")

        let calendar = Calendar(identifier: .gregorian)
        for localeID in ["en_US", "zh_CN"] {
            let clock = Formatters.chartClock(Locale(identifier: localeID))
            for hour in 0..<24 {
                let components = DateComponents(year: 2025, month: 1, day: 8, hour: hour, minute: 7)
                let date = calendar.date(from: components)!
                let hh = String(format: "%02d", hour)
                let axis = date.formatted(clock)
                precondition(axis == (localeID == "zh_CN" ? hh + "时" : hh))
                precondition(date.formatted(clock.month().day()).contains(axis))
                precondition(date.formatted(clock.minute(.twoDigits)) == hh + ":07")
            }
            print("PASS: \(localeID) 00–23, axis, period and minute detail")
        }
    }
}
