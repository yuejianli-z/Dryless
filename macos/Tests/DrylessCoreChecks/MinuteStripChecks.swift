import DrylessCore
import Foundation

func checkMinuteStripLabels() throws {
    let date = Date(timeIntervalSince1970: 0)
    func minute(_ blinks: Int?, _ seconds: Double?) -> MinuteBlinkRecord {
        MinuteBlinkRecord(bucketStart: date, blinks: blinks, validSeconds: seconds)
    }
    let sparse = [minute(1, 60)] + Array(repeating: minute(0, 60), count: 29)
    try expect(MinuteStrip.weightedRate(for: sparse) == 1.0 / 30, "Retain a single blink across 30 minutes")
    let valid = minute(11, 48)
    let zero = minute(0, 30)
    let missing = minute(nil, 60)
    let short = minute(6, 29.99)
    let legacy = minute(4, nil)
    try expect(MinuteStrip.rate(for: valid) == 13.75, "Use actual exposure, not the raw minute count")
    try expect(MinuteStrip.rate(for: legacy) == 4, "Legacy minutes use 60 seconds")
    try expect(MinuteStrip.rate(for: zero) == 0 && MinuteStrip.rate(for: missing) == nil &&
               MinuteStrip.rate(for: short) == nil && MinuteStrip.rate(for: nil) == nil, "Distinguish zero from missing")
    try expect(MinuteStrip.weightedRate(for: []) == nil &&
               MinuteStrip.weightedRate(for: [missing, short]) == nil, "No usable minutes means no mean")
    try expect(MinuteStrip.weightedRate(for: [zero]) == 0, "A valid zero has a zero mean")
    try expect(MinuteStrip.weightedRate(for: [valid, zero, short, missing, legacy]) == 15.0 * 60 / 138,
               "Sum blinks and exposure only across qualifying minutes including zero")
    let high = minute(70, 30)
    let fractional = minute(17, 31)
    let borderline = minute(20, 30 - 1e-8)
    let invalid = minute(200, 29.999)
    try expect(MinuteStrip.ceiling(for: []) == 30 &&
               MinuteStrip.ceiling(for: [zero, missing, short, invalid, legacy]) == 30,
               "Use the 30/min minimum even when history is missing")
    try expect(MinuteStrip.ceiling(for: [fractional, invalid]) == 17.0 * 60 / 31 &&
               MinuteStrip.ceiling(for: [borderline, invalid]) == 40,
               "Compute the scale from valid rates before rounding")
    let recent = [high] + Array(repeating: valid, count: 59)
    let scale = MinuteStrip.ceiling(for: recent)
    try expect(scale == 140 && MinuteStrip.ceiling(for: recent + [missing]) == 30,
               "Include the oldest of the last 60 minutes and expire it even after a missing minute")
    try expect(MinuteStrip.normalizedHeight(rate: 0, ceiling: 30) == 0 &&
               MinuteStrip.normalizedHeight(rate: 15, ceiling: 30) == 0.5 &&
               MinuteStrip.normalizedHeight(rate: 140, ceiling: scale) == 1 &&
               MinuteStrip.normalizedHeight(rate: 141, ceiling: scale) == 1 &&
               MinuteStrip.normalizedHeight(rate: -1, ceiling: scale) == 0,
               "Scale valid rates linearly and clamp out-of-range heights")
    try expect(MinuteStrip.normalizedHeight(rate: .nan, ceiling: scale) == 0 &&
               MinuteStrip.normalizedHeight(rate: 4, ceiling: 0) == 0 &&
               MinuteStrip.normalizedHeight(rate: 4, ceiling: .infinity) == 0 &&
               MinuteStrip.index(at: .nan, width: 100, slots: 15) == 0 &&
               MinuteStrip.index(at: 1, width: 0, slots: 15) == 0 &&
               MinuteStrip.index(at: 1, width: 100, slots: 0) == 0,
               "Invalid geometry never produces an unusable index or nonfinite height")
    let series = Array(repeating: minute(3, 60), count: 45) + Array(repeating: minute(5, 30), count: 15)
    for (slots, mean) in [(15, 10.0), (30, 8.0 * 60 / 90), (60, 14.0 * 60 / 210)] {
        try expect(MinuteStrip.weightedRate(for: Array(series.suffix(slots))) == mean, "Mean uses chosen visible window")
        let last = recent.suffix(slots).last
        try expect(MinuteStrip.normalizedHeight(rate: MinuteStrip.rate(for: last)!, ceiling: scale) == 13.75 / 140,
                   "The same minute keeps its height when the selected window changes")
        for width in [250.0, 290, 360, 420, 600, 900] {
            let column = width / Double(slots)
            try expect(MinuteStrip.index(at: -1, width: width, slots: slots) == 0 &&
                       MinuteStrip.index(at: 0, width: width, slots: slots) == 0 &&
                       MinuteStrip.index(at: width, width: width, slots: slots) == slots - 1 &&
                       MinuteStrip.index(at: width + 1, width: width, slots: slots) == slots - 1,
                       "Clamp both ends of the single-row timeline")
            for i in 1..<slots {
                let edge = column * Double(i)
                try expect(MinuteStrip.index(at: edge.nextDown, width: width, slots: slots) == i - 1 &&
                           MinuteStrip.index(at: edge, width: width, slots: slots) == i,
                           "Each fractional boundary belongs to the minute on its right")
            }
            try expect(MinuteStrip.label(rate: 0, columnWidth: column) == "0", "Show true zero")
            try expect(MinuteStrip.label(rate: nil, columnWidth: column).isEmpty, "Missing stays blank")
            let label = MinuteStrip.label(rate: MinuteStrip.rate(for: valid), columnWidth: column)
            try expect(label == (column >= 18 ? "13.8" : "14"), "Adapt precision to column width")
        }
    }
    for (rate, wide, narrow) in [(12.1, "12.1", "12"), (6.3, "6.3", "6"), (6.2, "6.2", "6"),
                                 (5.1, "5.1", "5"), (7.4, "7.4", "7"), (11.4, "11.4", "11"),
                                 (3.6, "3.6", "4"), (0.0, "0", "0"), (15.0, "15", "15"),
                                 (20.0, "20", "20"), (27.4, "27.4", "27"), (12.5, "12.5", "13")] {
        try expect(MinuteStrip.label(rate: rate, columnWidth: 18) == wide, "Show at most one decimal")
        try expect(MinuteStrip.label(rate: rate, columnWidth: 17.99) == narrow &&
                   MinuteStrip.integerLabel(rate) == narrow, "Round narrow and overflow labels only")
    }
}

func checkRateScale() throws {
    let anchors: [Double] = [0, 1, 3, 4.5, 6, 7.5, 9, 11, 12, 15, 20]
    let colors = [0xA63E53, 0xD66772, 0xEE686B, 0xF57D5D, 0xF79C48, 0xF8BA49,
                  0xF6D45C, 0xD2DD5D, 0xA2D86D, 0x65CB91, 0x4BB9AF]
    try expect(RateScale.stops == anchors, "Keep the legend anchored to the rate scale")
    func components(_ hex: Int) -> SIMD3<Double> {
        SIMD3(Double(hex >> 16), Double(hex >> 8 & 255), Double(hex & 255))
    }
    for step in 0...200 {
        let rate = Double(step) / 10
        let segment = anchors.indices.last { rate >= anchors[$0] && $0 < anchors.count - 1 }!
        let t = (rate - anchors[segment]) / (anchors[segment + 1] - anchors[segment])
        let rgb = components(colors[segment]) * (1 - t) + components(colors[segment + 1]) * t
        let actual = RateScale.color(at: rate)
        for channel in 0..<3 {
            try expect(abs(actual[channel] * 255 - rgb[channel]) < 1e-9, "Interpolate unrounded sRGB")
        }
        let luminance = zip([actual.x, actual.y, actual.z], [0.2126, 0.7152, 0.0722]).reduce(0.0) {
            $0 + $1.1 * pow(($1.0 + 0.055) / 1.055, 2.4)
        }
        let contrast = RateScale.prefersWhiteInk(at: rate) ? 1.05 / (luminance + 0.05) : (luminance + 0.05) / 0.05
        try expect(contrast >= 4.5, "Maintain text contrast over solid fill")
    }
    let samples = [12.1, 6.3, 6.2, 5.1, 7.4, 11.4, 3.6, 0, 15, 20].map { RateScale.color(at: $0) }
    try expect(Set(samples).count == samples.count, "Distinct fills even when rounded labels match")
    try expect(RateScale.color(at: 27.4) == RateScale.color(at: 20), "Only the color stops at 20")
    try expect(RateScale.prefersWhiteInk(at: 0) && !RateScale.prefersWhiteInk(at: 15), "Ink follows fill brightness")
}
