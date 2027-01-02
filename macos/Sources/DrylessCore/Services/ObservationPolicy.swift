import Foundation

public struct PresenceTracker {
    private var missingSince: TimeInterval?
    private var previousVote: Presence?
    private var nextProbe: TimeInterval = 0
    private var state: Presence = .checking

    public init() {}

    // The person detection request is lazy and needs two matching observations.
    public mutating func sample(at now: TimeInterval, face: Bool, probe: () -> Bool?) -> Presence {
        if face {
            self = PresenceTracker()
            return .face
        }
        if missingSince == nil { missingSince = now }
        guard now >= (missingSince ?? now) + 0.4, now >= nextProbe else { return state }
        guard let vote = probe() else {
            previousVote = nil
            state = .checking
            nextProbe = now + 0.75
            return state
        }
        let candidate: Presence = vote ? .person : .away
        if candidate == previousVote { state = candidate }
        previousVote = candidate
        nextProbe = now + (state == candidate ? 0.75 : 0.30)
        return state
    }
}

public struct OpenEyeClock {
    public static let maxGap = 0.25
    public static let rest = 0.80
    public static let loss = 0.75
    private var previous: TimeInterval?
    private var lastObserved: TimeInterval?
    private var lastOpen: TimeInterval?
    private var closedSince: TimeInterval?
    private var running = false
    public private(set) var elapsed: TimeInterval = 0

    public init() {}

    @discardableResult
    public mutating func sample(at now: TimeInterval, state: EyeState, blinked: Bool = false) -> Bool {
        let delta = previous.map { now - $0 } ?? 0
        let contiguous = delta > 0 && delta <= Self.maxGap
        let lost = lastObserved.map { now - $0 >= Self.loss } ?? false
        let stale = lastOpen.map { now - $0 >= Self.loss + Self.rest } ?? false
        let interrupted = closedSince != nil && (!state.observed || delta > Self.maxGap)
        let rested = closedSince.map { now - $0 >= Self.rest - 1e-9 } ?? false
        let restart = blinked || lost || interrupted || stale || rested || delta < 0 || state == .resting
        if restart {
            elapsed = 0
            lastOpen = nil
            lastObserved = nil
        }
        if state == .closed || state == .opening {
            if closedSince == nil || !contiguous { closedSince = now }
        } else {
            closedSince = nil
        }
        if state == .open {
            if running && contiguous && !restart { elapsed += delta }
            lastOpen = now
        }
        if state.observed { lastObserved = now }
        previous = now
        running = state == .open
        return restart
    }
}

public struct CueDecision {
    public let microbreak: MicrobreakSnapshot
    public let elapsed: TimeInterval
    public let level: AlertLevel?
    public let event: AlertLevel?
    public let playBreak: Bool
    public let stopAutomatic: Bool
}

/// Pausing affects automatic cues only. Detection and minute accumulation stay independent.
public struct CuePolicy {
    private var clock = OpenEyeClock()
    private var scheduler = ReminderScheduler()
    private var breaks = MicrobreakTracker()
    private var wasOpen = false

    public init() {}

    public mutating func resetReminder() {
        clock = OpenEyeClock()
        scheduler.reset()
        wasOpen = false
    }

    public mutating func sample(at now: TimeInterval, state: EyeState, blinked: Bool, presence: Presence,
                                paused: Bool, settings: AppSettings) -> CueDecision {
        let rest = breaks.update(facePresent: presence.present, at: now, paused: paused)
        let blocked = paused || rest.isActive
        let open = state == .open
        var stop = (wasOpen && !open) || blinked || rest.started || rest.ended || paused
        if blocked || rest.ended { resetReminder() }
        if !blocked && clock.sample(at: now, state: state, blinked: blinked) {
            scheduler.reset()
            stop = true
        }
        wasOpen = open
        let elapsed = (clock.elapsed * 1e9).rounded() / 1e9
        // Do not feed a temporary gap to the scheduler. That would replay an old stage.
        let eligible = open && !blocked
        let level = eligible ? AlertLevel.level(forNoBlinkSeconds: elapsed, settings: settings) : nil
        let event = eligible ? scheduler.event(elapsed: elapsed, trackingValid: true, paused: false,
                                               microbreakActive: false, settings: settings) : nil
        return CueDecision(microbreak: rest, elapsed: elapsed, level: level, event: event,
                           playBreak: rest.started && open, stopAutomatic: stop)
    }
}

public struct MonitorFilter {
    private var lastSeen: TimeInterval?
    private var lastRateTime: TimeInterval?
    private var pending: EyeState?
    private var since: TimeInterval = 0
    public private(set) var shown: EyeState?
    public private(set) var rate: Double?

    public init() {}

    public mutating func update(at now: TimeInterval, state: EyeState, rate: Double?) {
        // Brief gaps hold the label, never the authority to play a reminder.
        if state.observed || state == .resting {
            lastSeen = now
            pending = nil
            if state == .open || state == .resting || shown != .resting { shown = state }
        } else if let lastSeen {
            if now - lastSeen >= OpenEyeClock.loss {
                self.lastSeen = nil
                shown = state
                pending = nil
            }
        } else if shown == nil || shown == state {
            shown = state
            pending = nil
        } else if pending != state {
            pending = state
            since = now
        } else if now - since >= OpenEyeClock.maxGap {
            shown = state
        }
        // Rest stops the open-eye timer. The rolling rate expires independently
        // when less than 30 valid seconds remain in the last minute.
        let available = (shown?.observed == true || shown == .resting) ? rate : nil
        if available == nil || self.rate == nil || now - (lastRateTime ?? 0) >= 0.5 {
            self.rate = available
            lastRateTime = now
        }
    }
}
