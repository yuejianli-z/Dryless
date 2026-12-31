import Foundation

/// The camera supplies normalized lid gaps. The same decision feeds history, cues and display.
public struct BlinkDetectionEngine {
    private typealias Eyes = (left: Double, right: Double)
    private var settings: AppSettings
    private var confirmedOpen: [Eyes] = []
    private var lastBlink: Date?
    private var fastSince: Date?
    public private(set) var needsFastSample = false
    private var blinkCount = 0
    private var lastSample: Date?
    private var baseline: Eyes?
    private var prior: Eyes?
    private var buffer: [Eyes] = []
    private var pose: [Eyes] = []
    private var startup: [Eyes] = []
    private var narrowDip: (reference: Eyes, date: Date, confirmed: Bool)?
    private var dip: (eyes: Eyes, date: Date, depth: Double)?
    private var closure = Closure()
    private var armed = false
    private var seenOpen = false
    private var closedSince: Date?
    private var deepSince: Date?
    private var uncertainSince: Date?

    public init(settings: AppSettings = .default, now: Date = Date()) {
        self.settings = settings
    }

    public mutating func updateSettings(_ settings: AppSettings) {
        if settings.blinkRatioThreshold != self.settings.blinkRatioThreshold {
            recalibrate()
        } else if settings.minClosedFrames != self.settings.minClosedFrames ||
                    settings.minClosedMilliseconds != self.settings.minClosedMilliseconds ||
                    settings.processEveryNFrames != self.settings.processEveryNFrames {
            cancelTransition()
        }
        self.settings = settings
    }

    public mutating func resetSession(at date: Date = Date()) {
        blinkCount = 0
        recalibrate()
    }

    private mutating func cancelTransition() {
        closure = Closure()
        confirmedOpen.removeAll(keepingCapacity: true)
        fastSince = nil
        needsFastSample = false
        lastBlink = nil
        pose.removeAll(keepingCapacity: true)
        startup.removeAll(keepingCapacity: true)
        narrowDip = nil
        dip = nil
        armed = false
        seenOpen = false
        closedSince = nil
        deepSince = nil
        uncertainSince = nil
    }

    private mutating func recalibrate() {
        baseline = nil
        prior = nil
        buffer.removeAll(keepingCapacity: true)
        lastSample = nil
        cancelTransition()
    }

    public mutating func process(_ measurement: EyeMeasurement, at date: Date = Date()) -> BlinkDetectionResult {
        let eyes: Eyes = (measurement.leftOpenness, measurement.rightOpenness)
        let gap = lastSample.map { date.timeIntervalSince($0) } ?? 0
        if gap > 0.25 || gap < 0 { cancelTransition() }
        if gap >= 0.75 || gap < 0 {
            if let baseline { prior = baseline }
            if gap >= 30 || gap < 0 { prior = nil }
            baseline = nil
            buffer.removeAll(keepingCapacity: true)
        }

        let scores = measurement.scores
        guard measurement.faceDetected, measurement.eyesTracked, scores?.valid != false,
              (0.0...0.80).contains(eyes.left), (0.0...0.80).contains(eyes.right),
              date.timeIntervalSinceReferenceDate.isFinite else {
            cancelTransition()
            return result(measurement.faceDetected ? .unknown : .absent)
        }
        guard lastSample != date else {
            cancelTransition()
            return result(.unknown)
        }
        lastSample = date
        if baseline == nil { calibrate(eyes, at: date, scores: scores) }
        guard let baseline else { return result(.calibrating) }
        var relative = Self.relative(eyes, to: baseline)
        let bothShut = (scores?.upper ?? 1) <= 0.35
        if learnStablePose(eyes, scores: scores, low: relative.low, high: relative.high), let updated = self.baseline {
            relative = Self.relative(eyes, to: updated)
        }
        let (low, high) = relative
        let ratio = (low + high) / 2
        let recovered = settings.minClosedFrames == 0 && settings.minClosedMilliseconds == 0 &&
            (scores == nil || settings.blinkRatioThreshold <= 0.50) &&
            recheck(eyes, at: date, low: low, high: high) && !bothShut
        var hit = closure.sample(low: low, high: high, date: date, gap: gap,
                                 settings: settings, stableTurn: pose.count >= 2 && high >= 1.10,
                                 recovered: recovered, eyes: eyes, baseline: baseline, scores: scores, armed: armed)
        var state = closure.state
        let elapsed = closedSince.map { date.timeIntervalSince($0) } ?? 0
        let long = elapsed >= 0.8 - 1e-6
        if long { armed = false; dip = nil }

        // A permissive blink threshold alone must never label an occlusion as rest.
        if state == .closed, seenOpen, scores == nil || bothShut, high <= 0.55, ratio <= 0.48, max(eyes.left, eyes.right) <= 0.14 {
            if deepSince == nil { deepSince = date }
        } else {
            deepSince = nil
        }
        if state == .closed {
            if closedSince == nil { closedSince = date }
            if let deepSince, date.timeIntervalSince(deepSince) >= 2 - 1e-6 {
                state = .resting
            } else if long && deepSince == nil {
                state = .unknown
            }
        } else if state != .opening {
            closedSince = nil
        }
        if state == .unknown {
            if uncertainSince == nil { uncertainSince = date }
            if let uncertainSince, date.timeIntervalSince(uncertainSince) >= 0.25 {
                armed = false
                dip = nil
            }
        } else {
            uncertainSince = nil
        }
        hit = hit && armed && state == .open
        if hit, scores != nil, let lastBlink, date.timeIntervalSince(lastBlink) < 0.15 - 1e-6 { hit = false }
        if hit { blinkCount += 1; dip = nil; lastBlink = date }
        if state == .open {
            armed = true
            seenOpen = true
            let clear = !hit && (scores?.lower ?? 0) >= 0.85 && low >= 0.50 && ratio >= 0.62
            if (low >= 0.8 || clear) && pose.isEmpty && !bothShut { learn(eyes) }
        }
        if state != .open || dip != nil || (low < 0.78 && high < 0.94) {
            if fastSince == nil || (state == .closed && elapsed == 0) { fastSince = date }
            needsFastSample = date.timeIntervalSince(fastSince ?? date) < 0.35
        } else {
            fastSince = nil
            needsFastSample = false
        }
        return result(state, ratio: ratio, blinked: hit)
    }

    private func result(_ state: EyeState, ratio: Double? = nil, blinked: Bool = false) -> BlinkDetectionResult {
        BlinkDetectionResult(faceDetected: state != .absent, state: state, blinked: blinked,
                             totalBlinks: blinkCount, baseline: baseline.map { max($0.left, $0.right) }, ratio: ratio)
    }

    private static func relative(_ eyes: Eyes, to ref: Eyes) -> (low: Double, high: Double) {
        let left = eyes.left / ref.left, right = eyes.right / ref.right
        return (min(left, right), max(left, right))
    }

    private mutating func calibrate(_ eyes: Eyes, at date: Date, scores: EyeScores?) {
        // A low camera can foreshorten both eyes. Lower the floor only with
        // independent image evidence, and retain the prior-open safeguard.
        if let scores, scores.lower >= 0.85, min(eyes.left, eyes.right) >= 0.025,
           prior.map({ Self.relative(eyes, to: $0).high >= 0.60 }) ?? true {
            confirmedOpen.append(eyes)
            if confirmedOpen.count == 8 { acceptBaseline(confirmedOpen); return }
        } else { confirmedOpen.removeAll(keepingCapacity: true) }
        if let event = narrowDip {
            let pair = Self.relative(eyes, to: event.reference)
            if date.timeIntervalSince(event.date) < 0.8 {
                if pair.high < 0.65 {
                    narrowDip?.confirmed = true
                    startup.removeAll()
                    return
                }
                if event.confirmed && pair.low >= 0.8 && pair.high <= 1.2 {
                    startup.append(eyes)
                    if startup.count == 2 {
                        acceptBaseline(Array(repeating: event.reference, count: 8))
                    }
                    return
                }
            }
            narrowDip = nil
            startup.removeAll()
        }
        if let first = startup.first {
            let pair = Self.relative(eyes, to: first)
            if startup.count == 8 && pair.high < 0.5 {
                narrowDip = (first, date, false)
                startup.removeAll()
                return
            }
            if pair.low < 0.75 || pair.high > 1.25 { startup.removeAll() }
        }
        guard (scores?.upper ?? 1) > 0.1, min(eyes.left, eyes.right) >= (scores == nil ? 0.055 : 0.025) else { startup.removeAll(); return }
        startup.append(eyes)
        if startup.count > 8 { startup.removeFirst() }
        if let prior, Self.relative(eyes, to: prior).high < 0.60 { return }
        if startup.count == 8, startup.allSatisfy({ min($0.left, $0.right) >= 0.10 && max($0.left, $0.right) >= 0.15 }) {
            acceptBaseline(startup)
        }
    }

    private mutating func acceptBaseline(_ samples: [Eyes]) {
        buffer.removeAll(keepingCapacity: true)
        confirmedOpen.removeAll(keepingCapacity: true)
        for eyes in samples { learn(eyes) }
        prior = nil
        startup.removeAll()
        narrowDip = nil
    }

    private mutating func learn(_ eyes: Eyes) {
        buffer.append(eyes)
        if buffer.count > 30 { buffer.removeFirst() }
        guard buffer.count >= 8 else { return }
        let index = Int((Double(buffer.count - 1) * 0.80).rounded())
        baseline = (buffer.map { $0.left }.sorted()[index], buffer.map { $0.right }.sorted()[index])
    }

    private mutating func learnStablePose(_ eyes: Eyes, scores: EyeScores?, low: Double, high: Double) -> Bool {
        let side = (scores?.upper ?? 1) > 0.35 && low >= 0.45 && low < 0.85 && high >= 1.10 && high < 1.90 &&
            (low + high) / 2 >= 0.80 && min(eyes.left, eyes.right) >= 0.055
        // Vision also needs to adapt to a sustained change of camera distance.
        let shifted = scores == nil && low >= 0.45 && low < 0.80 && high - low <= 0.12 &&
            min(eyes.left, eyes.right) >= 0.16
        guard side || shifted else { pose.removeAll(keepingCapacity: true); return false }
        if let first = pose.first,
           abs(eyes.left - first.left) > first.left * 0.12 || abs(eyes.right - first.right) > first.right * 0.12 {
            pose.removeAll(keepingCapacity: true)
        }
        pose.append(eyes)
        guard pose.count >= (side ? 8 : 30) else { return false }
        if shifted { closure = Closure() }
        acceptBaseline(pose)
        pose.removeAll(keepingCapacity: true)
        return true
    }

    private mutating func recheck(_ eyes: Eyes, at date: Date, low: Double, high: Double) -> Bool {
        if let dip, date.timeIntervalSince(dip.date) > 0.25 || low >= 0.85 { self.dip = nil }
        let threshold = settings.blinkRatioThreshold
        if low < threshold && high < 0.80 && low + high < (dip?.depth ?? .infinity) {
            dip = (eyes, date, low + high)
        }
        guard let dip, date > dip.date, pose.count >= 2, high >= 1.10 else { return false }
        let a = pose[pose.count - 2], b = pose[pose.count - 1]
        let (lo, hi) = Self.relative(dip.eyes, to: ((a.left + b.left) / 2, (a.right + b.right) / 2))
        return hi < min(0.90, threshold + 0.12) && ((lo + hi) / 2 < threshold || lo < 0.85 * threshold)
    }

    private struct Closure {
        private var lowest: Eyes?
        private var began: Date?
        private var recovery: Date?
        private var frames = 0
        // An ambiguous sample breaks the frame count, but does not prove reopening.
        private var awaitingReopen = false
        private var qualified = false
        private var deepEnough = false
        private var previousMargin: Double?
        private var entry: (lead: Double, gap: Double, margin: Double)?
        private(set) var state: EyeState = .open

        mutating func sample(low: Double, high: Double, date: Date, gap: Double, settings: AppSettings,
                             stableTurn: Bool, recovered: Bool, eyes: Eyes,
                             baseline: Eyes, scores: EyeScores?, armed: Bool) -> Bool {
            let threshold = settings.blinkRatioThreshold
            var margin = max(low - threshold, high - min(0.90, threshold + 0.12))
            if low < 0.45 && high >= 0.72 { margin = max(margin, 0) }
            let ratio = (low + high) / 2
            var reopened = low >= min(0.95, threshold + 0.15) || stableTurn
            let bothShut = (scores?.upper ?? 1) <= 0.35
            if let scores {
                let convincing = high < 0.67 && ratio < 0.55
                if !(convincing || (bothShut && ratio < 0.68)) { margin = max(0, margin) }
                reopened = low >= min(0.73, threshold + 0.15) || stableTurn
                // Require actual bilateral rise. Scores cannot invent a closed frame.
                let rise = lowest.map { eyes.left - $0.left >= 0.15 * baseline.left &&
                                        eyes.right - $0.right >= 0.15 * baseline.right } ?? false
                if (qualified && armed && rise && scores.lower >= 0.85 && low >= 0.28 && ratio >= 0.36) ||
                    (scores.lower >= 0.70 && low >= 0.44 && ratio >= 0.55) {
                    margin = max(0, margin)
                    reopened = true
                } else if margin < 0 || bothShut { reopened = false }
            }
            let requiredFrames = settings.minClosedFrames
            let dwell = requiredFrames > 0 ? 0.0 : Double(settings.minClosedMilliseconds) / 1000
            let interpolate = dwell > 0 && gap > 0 && gap <= 0.100_001
            if !interpolate { entry = nil }
            defer { previousMargin = margin }

            if margin < 0 {
                if scores != nil, lowest.map({ eyes.left + eyes.right < $0.left + $0.right }) ?? true {
                    lowest = eyes
                }
                if began == nil {
                    began = date
                    frames = 0
                    if interpolate, let previousMargin, previousMargin >= 0 {
                        entry = (gap * -margin / (previousMargin - margin), gap, previousMargin)
                    }
                }
                recovery = nil
                frames += 1
                awaitingReopen = true
                state = .closed
                let elapsed = date.timeIntervalSince(began ?? date)
                deepEnough = (low + high) / 2 < threshold || elapsed >= 0.029_999
                if deepEnough && frames >= requiredFrames && elapsed + 0.000_001 >= dwell {
                    qualified = true
                }
                return false
            }
            if !qualified, let began, let entry, let previousMargin, deepEnough,
               previousMargin < 0, min(entry.margin, margin) < 0.15 {
                let tail = gap * -previousMargin / (margin - previousMargin)
                let extra = min(entry.lead + tail, entry.gap, gap)
                qualified = date.timeIntervalSince(began) - gap + extra + 0.000_001 >= dwell
            }
            began = nil
            entry = nil
            if !qualified { lowest = nil }
            var ambiguous = low < 0.45 || (low < threshold && ratio < 0.60)
            if scores != nil { ambiguous = !reopened && (ambiguous || bothShut) }
            if low < threshold || bothShut { recovery = nil }
            if awaitingReopen && low >= threshold && !bothShut && recovery == nil { recovery = date }
            let sustained = recovery.map { date.timeIntervalSince($0) >= 0.20 } ?? false
            if recovered || reopened || sustained {
                let hit = qualified || recovered
                self = Closure()
                return hit
            }
            state = ambiguous ? .unknown : awaitingReopen ? (low >= threshold ? .opening : .unknown) : .open
            return false
        }
    }
}
