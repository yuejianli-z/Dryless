import Foundation

/// One display scale for both themes. Detection, numeric values and the ring's sweep are independent.
public enum RateScale {
    public static let stops: [Double] = [0, 1, 3, 4.5, 6, 7.5, 9, 11, 12, 15, 20]
    private static let colors = [
        0xA63E53, 0xD66772, 0xEE686B, 0xF57D5D, 0xF79C48, 0xF8BA49,
        0xF6D45C, 0xD2DD5D, 0xA2D86D, 0x65CB91, 0x4BB9AF
    ].map(rgb)

    private static func rgb(_ hex: Int) -> SIMD3<Double> {
        SIMD3(Double(hex >> 16), Double(hex >> 8 & 255), Double(hex & 255)) / 255
    }

    /// Interpolate in encoded sRGB using the original rate, before text rounding.
    public static func color(at rate: Double) -> SIMD3<Double> {
        guard rate > 0 else { return colors[0] }
        guard let upper = stops.firstIndex(where: { rate < $0 }) else { return colors[colors.count - 1] }
        let lower = upper - 1
        let fraction = (rate - stops[lower]) / (stops[upper] - stops[lower])
        return colors[lower] + (colors[upper] - colors[lower]) * fraction
    }

    /// Use the higher-contrast of black and white against the solid tile.
    public static func prefersWhiteInk(at rate: Double) -> Bool {
        func linear(_ component: Double) -> Double {
            component <= 0.04045 ? component / 12.92 : pow((component + 0.055) / 1.055, 2.4)
        }
        let rgb = color(at: rate)
        let luminance = 0.2126 * linear(rgb.x) + 0.7152 * linear(rgb.y) + 0.0722 * linear(rgb.z)
        return 1.05 / (luminance + 0.05) > (luminance + 0.05) / 0.05
    }
}
