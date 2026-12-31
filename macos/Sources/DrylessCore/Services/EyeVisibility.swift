import Foundation

public enum EyeVisibility {
    public static func reliable(leftWidth: Double, rightWidth: Double, leftDetail: Double,
                                rightDetail: Double, yaw: Double) -> Bool {
        let narrower = min(leftWidth, rightWidth)
        let weaker = min(leftDetail, rightDetail)
        return narrower >= 8 && narrower >= 0.60 * max(leftWidth, rightWidth) &&
            weaker >= max(3, 0.12 * max(leftDetail, rightDetail)) && abs(yaw) < 1.05
    }
}

/// Display only. A sideways look must never become a blink by itself.
public struct SideView {
    private var previous: TimeInterval?
    private var start: TimeInterval?
    private var direction: Bool?
    private var active = false

    public init() {}

    public mutating func sample(at now: TimeInterval, yaw: Double, leftPupil: Double?, rightPupil: Double?) -> Bool {
        if let previous, now <= previous || now - previous > OpenEyeClock.maxGap { self = SideView() }
        let threshold = active ? 0.67 : 1
        var signal = yaw / 0.32
        if abs(signal) < threshold, let a = leftPupil, let b = rightPupil,
           a * b > 0, abs(a - b) <= 0.16, max(abs(a), abs(b)) <= 0.38 {
            signal = (a + b) / 0.21
        }
        guard abs(signal) >= threshold else { self = SideView(); return false }
        previous = now
        if direction != (signal > 0) {
            start = now
            direction = signal > 0
            active = false
        }
        if now - (start ?? now) >= 0.08 { active = true }
        return active
    }
}
