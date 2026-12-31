/// Display-only interpolation. Samples, alerts and statistics never read it.
public struct ReadingClock {
    private var painted = 0.0
    private var base = 0.0
    private var total = 0
    private var anchor: Double?
    public init() {}

    public mutating func sync(elapsed: Double?, count: Int, stamp: Double, now: Double, running: Bool) {
        let value = elapsed ?? 0
        let reset = elapsed == nil || value < base || total != count || (value == 0 && anchor == nil)
        if reset { painted = 0 }
        total = count
        base = value
        anchor = running && elapsed != nil && now >= stamp && now-stamp < 0.10
            ? (reset && value == 0 ? now : stamp) : nil
    }

    public mutating func read(at now: Double) -> Double {
        let advance = anchor.map { min(0.10,max(0,now-$0)) } ?? 0
        painted = max(painted,base+advance)
        return painted
    }
}
