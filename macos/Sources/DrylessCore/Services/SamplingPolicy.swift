import Foundation

/// Counts completed face observations. Camera FPS and mesh refresh rate are
/// separate measurements and neither is a substitute for the blink sample rate.
public struct SampleRate {
    private var stamps: [Double] = []
    private var next = -Double.infinity
    public private(set) var hertz: Double?
    public init() {}
    public mutating func add(_ now: Double) {
        if let last = stamps.last, now <= last || now - last > 0.5 { self = SampleRate() }
        stamps.append(now)
        while stamps.count > 256 || now - stamps[0] > 2 { stamps.removeFirst() }
        let span = now - stamps[0]
        if now >= next && span >= 0.75 {
            hertz = (Double(stamps.count - 1) / span * 10).rounded() / 10
            next = now + 1
        }
    }
}

public struct SamplingPolicy {
    private var last = -Double.infinity
    private var misses = 0
    private var background: [Double]?
    private var wakeUntil = -Double.infinity
    public private(set) var rate = SampleRate()
    public init() {}

    public mutating func shouldDetect(at now: Double, frame: Int, interval: Int, visible: Bool,
                                      fast: Bool, motion: Bool, thumbnail: () -> [Double]) -> Bool {
        if visible && background != nil {
            background = nil
            misses = 0
            return true
        }
        let gap = now - last
        if fast || motion || gap >= 0.19 || gap <= 0 { return true }
        let n = min(5, max(1, interval))
        if frame % n != 0 && gap < max(0.06, Double(n) / 32) { return false }
        guard var old = background, now >= wakeUntil else { return true }
        let current = thumbnail()
        guard current.count == old.count, !old.isEmpty else { background = nil; return true }
        let delta = zip(current, old).map(-)
        let average = delta.reduce(0, +) / Double(delta.count)
        let change = delta.reduce(0) { $0 + abs($1 - average) } / Double(delta.count)
        for i in old.indices { old[i] += delta[i] * 0.02 }
        background = old
        if change >= 1.18 { wakeUntil = now + 0.4; return true }
        return false
    }

    public mutating func observed(at now: Double, face: Bool, visible: Bool, thumbnail: () -> [Double]) {
        last = now
        if face { rate.add(now) } else { rate = SampleRate() }
        if face || visible {
            misses = 0
            background = nil
            wakeUntil = -.infinity
        } else {
            misses += 1
            if misses == 6 { background = thumbnail() }
        }
    }
}
