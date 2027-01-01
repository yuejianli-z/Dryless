import Foundation
import DrylessCore

private func eyes(_ a: Double, _ b: Double) -> EyeMeasurement {
    EyeMeasurement(faceDetected: true, leftOpenness: a, rightOpenness: b)
}

private let openEyes = eyes(0.30, 0.30)
private let shut = eyes(0.08, 0.08)
private let invisible = EyeMeasurement(faceDetected: false, leftOpenness: 0, rightOpenness: 0)
private let obscured = EyeMeasurement(faceDetected: true, leftOpenness: 0, rightOpenness: 0, eyesTracked: false)

private func stamp(_ t: Double) -> Date { Date(timeIntervalSinceReferenceDate: t) }

func checkTurns() throws {
    for cutoff in [0.0, 0.125, 0.20] { try runTurns(cutoff) }
}

private func runTurns(_ cutoff: Double) throws {
    // Sweep the 65 ms turn and 85 ms dip from the Windows transition test.
    for (a, b, expected) in [(0.30,0.48,1), (0.32,0.32,1), (0.48,0.50,0), (0.18,1.0,0), (1.0,1.0,0)] {
        for (left, right) in [(0.216,0.375), (0.198,0.357), (0.233,0.388)] {
            for hz in [15, 24, 30, 60] {
                for phase in 0..<20 {
                    var engine = BlinkDetectionEngine(settings: AppSettings(blinkRatioThreshold: 0.40))
                    var hits = 0
                    for i in -12..<hz {
                        let t = (Double(i) + Double(phase) / 20) / Double(hz)
                        let turn = max(0, min(1, t / 0.065))
                        let close = max(0, min(1, (t - 0.087) / 0.033, (0.238 - t) / 0.033))
                        let x = (0.30 + (left - 0.30) * turn) * (1 - (1 - a) * close)
                        let y = (0.30 + (right - 0.30) * turn) * (1 - (1 - b) * close)
                        var pair = phase % 2 == 0 ? eyes(x,y) : eyes(y,x)
                        if cutoff > 0 {
                            pair.scores = EyeScores(left: pair.leftOpenness < cutoff ? 0.02 : 0.96,
                                                    right: pair.rightOpenness < cutoff ? 0.02 : 0.96)
                        }
                        if engine.process(pair, at: stamp(2 + t)).blinked { hits += 1 }
                    }
                    try expect(hits == expected, "Turn \(a), \(b) / \(left) @ \(hz) phase \(phase) counted \(hits)")
                }
            }
        }
    }
    for (frames, ms, missed) in [(0,0,false), (2,0,false), (0,80,false), (0,0,true)] {
        let settings = AppSettings(blinkRatioThreshold: 0.4, minClosedFrames: frames, minClosedMilliseconds: ms)
        var engine = BlinkDetectionEngine(settings: settings)
        for i in 0..<24 { _ = engine.process(openEyes, at: stamp(Double(i) / 30)) }
        _ = engine.process(eyes(0.068,0.185), at: stamp(0.8))
        if missed { _ = engine.process(invisible, at: stamp(0.82)) }
        let first = engine.process(eyes(0.207,0.379), at: stamp(0.84))
        let second = engine.process(eyes(0.216,0.38), at: stamp(0.88))
        try expect(!first.blinked && second.blinked == (ms == 0 && frames == 0 && !missed), "Auto-only two-sample recheck")
    }
}

func checkManualRuns() throws {
    for gate in 1...10 {
        for count in [gate - 1, gate] {
            var engine = BlinkDetectionEngine(settings: AppSettings(minClosedFrames: gate))
            for i in 0..<10 { _ = engine.process(openEyes, at: stamp(Double(i) / 30)) }
            for i in 0..<count {
                let result = engine.process(shut, at: stamp(Double(i + 10) / 30))
                try expect(!result.blinked, "A closed sample is never a blink")
            }
            let reopened = engine.process(openEyes, at: stamp(Double(10 + count) / 30))
            try expect(reopened.blinked == (count == gate), "Only measured closed samples count toward a manual gate")
            let next = engine.process(openEyes, at: stamp(Double(11 + count) / 30))
            try expect(!next.blinked, "Count at most one event per reopening")
        }
    }
    var engine = BlinkDetectionEngine(settings: AppSettings(blinkRatioThreshold: 0.4))
    for i in 0..<24 { _ = engine.process(openEyes, at: stamp(Double(i) / 30)) }
    _ = engine.process(eyes(0.068, 0.185), at: stamp(0.8))
    _ = engine.process(eyes(0.207, 0.379), at: stamp(1.0))
    try expect(!engine.process(eyes(0.216, 0.38), at: stamp(1.06)).blinked, "Expire a turn after 250 ms")
}

func checkObservationStates() throws {
    for hz in [10, 15, 30, 60] {
        var engine = BlinkDetectionEngine()
        func feed(_ pair: EyeMeasurement, _ frame: Int) -> BlinkDetectionResult {
            engine.process(pair, at: stamp(Double(frame) / Double(hz)))
        }
        for i in 0..<hz {
            try expect(feed(shut, i).state == .calibrating, "Closed startup must not establish a baseline")
        }
        for i in hz..<(2 * hz) { _ = feed(openEyes, i) }
        for i in 0..<(2 * hz) {
            try expect(feed(shut, 2 * hz + i).state == .closed, "No early rest")
        }
        try expect(feed(shut, 4 * hz).state == .resting, "Deep closure reaches two seconds")
        try expect(!feed(openEyes, 4 * hz + 1).blinked, "Rest must never count")
        let edge = 4 * hz + 2
        for i in 0..<(hz * 4 / 5) { _ = feed(shut, edge + i) }
        try expect(!feed(openEyes, edge + hz * 4 / 5).blinked, "Reopening exactly at 800 ms")
        for i in (5 * hz)..<(8 * hz) {
            let partial = feed(eyes(0.08, 0.22), i)
            try expect(partial.state == .unknown, "One uncertain eye cannot establish rest")
        }
        try expect(feed(openEyes, 8 * hz).totalBlinks == 0, "No blink after prolonged uncertainty")
    }
    var narrow = BlinkDetectionEngine()
    for (i, pair) in (Array(repeating: shut, count: 10) + [eyes(0.02,0.02), eyes(0.03,0.03), shut, shut]).enumerated() {
        let sample = narrow.process(pair, at: stamp(Double(i) / 30))
        try expect(!sample.blinked && sample.eyeOpen == (i == 13), "Narrow-eye calibration is not a blink")
    }
    var engine = BlinkDetectionEngine()
    for i in 0...20 { _ = engine.process(openEyes, at: stamp(Double(i) / 20)) }
    _ = engine.process(shut, at: stamp(1.05))
    try expect(engine.process(obscured, at: stamp(1.10)).state == .unknown, "Face with obscured eyes")
    try expect(!engine.process(openEyes, at: stamp(1.15)).blinked, "Occlusion cancels the candidate")
    for i in 0...20 {
        try expect(engine.process(eyes(0.16,0.16), at: stamp(2 + Double(i)/20)).state == .calibrating,
                   "Closed reacquisition must respect previous reference")
    }
    for i in 0..<8 { _ = engine.process(eyes(0.16,0.16), at: stamp(34 + Double(i)/20)) }
    try expect(engine.process(eyes(0.16,0.16), at: stamp(34.4)).eyeOpen, "Forget old levels after a long absence")
}

func checkOpenClock() throws {
    var policy = CuePolicy()
    func feed(_ time: Double, _ state: EyeState, blink: Bool = false) -> CueDecision {
        policy.sample(at: time, state: state, blinked: blink, presence: .face, paused: false, settings: .default)
    }
    for i in 0..<32 { _ = feed(Double(i) / 4, .open) }
    try expect(feed(8, .open).event == .mild, "Initial reminder at 8 s")
    try expect(feed(8.1, .unknown).stopAutomatic, "Loss immediately silences")
    let resumed = feed(8.6, .open)
    try expect(resumed.elapsed == 8 && resumed.event == nil, "No catch-up, no replay")
    try expect(feed(8.7, .closed).stopAutomatic, "Closure immediately silences")
    try expect(feed(8.8, .unknown).elapsed == 0, "Lost reopening discards progress")
    _ = feed(9, .open)
    _ = feed(9.2, .open)
    try expect(feed(9.5, .open).elapsed == 0.2, "Capture stall does not add time")
    try expect(feed(10.25, .unknown).elapsed == 0, "Loss at 750 ms")
    _ = feed(11, .open)
    _ = feed(11.2, .open)
    try expect(feed(11.3, .open, blink: true).elapsed == 0, "Blink resets immediately")
    var clock = OpenEyeClock()
    for t in 0...5 { clock.sample(at: Double(t)/10, state: .open) }
    for i in 1...7 { clock.sample(at: 0.5 + Double(i)/10, state: .unknown) }
    for i in 1...8 { clock.sample(at: 1.2 + Double(i)/10, state: .closed) }
    clock.sample(at: 2.051, state: .closed)
    try expect(clock.elapsed == 0, "Stale time cannot survive combined uncertainty and closure")
}

func checkPendingMinutes() throws {
    for outcome in [EyeState.open, .closed, .resting, .unknown, .absent] {
        var window = LiveBlinkWindow(startUptime: 0, startDate: stamp(0), sessionID: "pending")
        _ = try window.sample(at: 59.375, state: .open, blinked: false)
        _ = try window.sample(at: 59.5, state: .open, blinked: false)
        for i in 0...3 {
            let wait = try window.sample(at: 59.625 + Double(i)/5, state: .closed, blinked: false)
            try expect(wait.completedMinutes.isEmpty && wait.validSeconds == 0.125, "Minute must remain pending")
        }
        let end = try window.sample(at: 60.425, state: outcome, blinked: false)
        try expect(end.completedMinutes.first?.validSeconds == 0.125 && end.validSeconds == 0.125, "Discard the full closure")
    }
    var window = LiveBlinkWindow(startUptime: 0, startDate: stamp(0), sessionID: "short")
    for i in 0...478 { _ = try window.sample(at: Double(i)/8, state: .open, blinked: false) }
    _ = try window.sample(at: 59.875, state: .closed, blinked: false)
    _ = try window.sample(at: 60, state: .opening, blinked: false)
    var interrupted = window
    try expect(interrupted.finish().first?.validSeconds == 59.75 && interrupted.finish().isEmpty, "Stop seals only once")
    let result = try window.sample(at: 60.125, state: .open, blinked: true)
    try expect(result.completedMinutes.first?.blinks == 0 && result.validSeconds == 60 && result.blinks == 1, "Short blink spans edge")
    var next = result
    for i in 482...960 { next = try window.sample(at: Double(i)/8, state: .open, blinked: false) }
    try expect(next.completedMinutes.first?.blinks == 1, "Blink belongs to reopening minute")
}

func checkPresenceAndBreaks() throws {
    var tracker = PresenceTracker()
    var count = 0
    func vote(_ now: Double, face: Bool = false, _ answer: Bool? = true) -> Presence {
        tracker.sample(at: now, face: face) { count += 1; return answer }
    }
    try expect(vote(0) == .checking && vote(0.39) == .checking && count == 0, "Face first, no early fallback")
    try expect(vote(0.4) == .checking && vote(0.71) == .person && count == 2, "Two confirming votes")
    try expect(vote(1) == .person && count == 2, "No redundant person request")
    _ = vote(1.5, false)
    try expect(vote(1.81, false) == .away, "Confirm absence")
    try expect(vote(2.7, nil) == .checking && vote(2.8, face: true) == .face, "Uncertain presence and face recovery")
    for state in [EyeState.open, .absent, .unknown, .resting] {
        var cues = CuePolicy()
        func sample(_ time: Double, _ state: EyeState) -> CueDecision {
            cues.sample(at: time, state: state, blinked: false, presence: state == .absent ? .person : .face,
                        paused: false, settings: .default)
        }
        for i in 0..<1200 { _ = sample(Double(i), .absent) }
        let start = sample(1200, state)
        try expect(start.microbreak.started && start.playBreak == (state == .open), "Body present, only open eyes can play")
        try expect(sample(1200.05, .closed).stopAutomatic == (state == .open), "Stop break sound on closure")
        try expect(!sample(1200.10, .open).playBreak, "No replay on return")
        for i in 1201..<1230 { _ = sample(Double(i), .open) }
        let end = sample(1230, .open)
        try expect(end.microbreak.ended && end.elapsed == 0 && end.level == nil, "Fresh clock after break")
    }
}

func checkVisibilityAndDisplay() throws {
    try expect(!EyeVisibility.reliable(leftWidth: 32, rightWidth: 34, leftDetail: 1, rightDetail: 30, yaw: 0),
               "Invisible eye rejected even if landmarks exist")
    try expect(EyeVisibility.reliable(leftWidth: 25, rightWidth: 34, leftDetail: 12, rightDetail: 30, yaw: 0.5),
               "Reliable side view")
    var side = SideView()
    try expect(!side.sample(at: 0, yaw: 0, leftPupil: 0.14, rightPupil: -0.14), "Opposing pupil offsets")
    try expect(!side.sample(at: 0.1, yaw: 0.4, leftPupil: nil, rightPupil: nil), "Ignore an outlier")
    try expect(side.sample(at: 0.2, yaw: 0.4, leftPupil: nil, rightPupil: nil), "Sustained head turn")
    var filter = MonitorFilter()
    filter.update(at: 0, state: .open, rate: 18)
    filter.update(at: 0.49, state: .open, rate: 17)
    try expect(filter.rate == 18, "Do not redraw the rate too often")
    filter.update(at: 0.50, state: .open, rate: 17)
    try expect(filter.rate == 17, "Rate refresh")
    filter.update(at: 0.55, state: .unknown, rate: 17)
    try expect(filter.shown == .open, "Short loss does not flash a warning")
    filter.update(at: 1.25, state: .unknown, rate: 17)
    try expect(filter.shown == .unknown && filter.rate == nil, "Sustained uncertainty clears data")
    filter.update(at: 1.26, state: .open, rate: 16)
    try expect(filter.rate == 16, "First rate appears immediately")
}

func checkReleasePolicy() throws {
    let url = "https://github.com/yuejianli-z/Dryless/releases/tag/v0.3.1"
    func parse(tag: String = "v0.3.1", page: String, draft: Bool = false, preview: Bool = false) -> String? {
        let fields: [String: Any] = ["tag_name": tag, "html_url": page, "draft": draft, "prerelease": preview]
        guard let data = try? JSONSerialization.data(withJSONObject: fields) else { return nil }
        return try? GitHubRelease.validatedVersion(data)
    }
    try expect(parse(page: url) == "0.3.1", "Stable official release")
    try expect(parse(page: url + "?redirect") == nil && parse(page: url, draft: true) == nil &&
               parse(page: url, preview: true) == nil && parse(tag: "v0.3.2", page: url) == nil, "Reject mismatched metadata")
    try expect(GitHubRelease.version("3.04.5") == nil && GitHubRelease.version("1.3.5-beta") == nil, "Stable versions only")
    try expect(!GitHubRelease.canCheck(stable: true, automatic: false, demo: false, manual: false), "Respect opt-out")
    try expect(!GitHubRelease.canCheck(stable: false, automatic: true, demo: false, manual: false), "No polling in preview")
    try expect(!GitHubRelease.canCheck(stable: false, automatic: false, demo: false, manual: true), "No manual checks in preview")
    try expect(GitHubRelease.canCheck(stable: true, automatic: false, demo: false, manual: true), "Stable manual checks remain available")
    let bundleID = "com.yuejianli.dryless.mac"
    try expect(GitHubRelease.isStableBuild(bundleID: bundleID, version: "0.3.1", build: "0.3.1"), "Stable application identity")
    for suffix in [".preview", ".preview.031d", ".debug"] {
        try expect(!GitHubRelease.isStableBuild(bundleID: bundleID + suffix, version: "0.3.1", build: "0.3.1"),
                   "Non-production bundle cannot check regardless of build number")
    }
    try expect(!GitHubRelease.isStableBuild(bundleID: bundleID, version: "0.3.1", build: "301.1"),
               "A preview build number disables checks")
    try expect(!GitHubRelease.canCheck(stable: true, automatic: true, demo: true, manual: true), "Demo stays offline")
    try expect(GitHubRelease.delay(now: 86400, lastAttempt: 1) == 1 &&
               GitHubRelease.delay(now: 86401, lastAttempt: 1) == 0 &&
               GitHubRelease.delay(now: 100, lastAttempt: 200) > 0, "24 hour reservation survives clock rollback")

    func checkAssets(_ assets: Any?, local: String = "0.3.0", stable: Bool = true) -> GitHubRelease.Availability? {
        var fields: [String: Any] = ["tag_name": "v0.3.1", "html_url": url, "draft": false, "prerelease": false]
        fields["assets"] = assets
        guard let data = try? JSONSerialization.data(withJSONObject: fields) else { return nil }
        return try? GitHubRelease.availability(data, localVersion: local, stable: stable)
    }
    let filename = "Dryless-0.3.1-macOS-arm64.dmg"
    let download = "https://github.com/yuejianli-z/Dryless/releases/download/v0.3.1/" + filename
    let mac: [String: Any] = ["name": filename, "state": "uploaded", "size": 1024, "browser_download_url": download]
    var old = mac
    old["name"] = filename.replacingOccurrences(of: ".dmg", with: ".zip")
    old["browser_download_url"] = download.replacingOccurrences(of: ".dmg", with: ".zip")
    try expect(checkAssets([old]) == .missingPackage, "A ZIP alone is not an installable DMG")
    try expect(checkAssets(nil) == .missingPackage, "A newer tag without Mac assets must not prompt")
    try expect(checkAssets(nil, local: "0.3.1") == .current && checkAssets([], local: "0.4.0") == .current,
               "Already current or newer installs need no Mac package")
    try expect(checkAssets([mac]) == .available("0.3.1"), "A complete Mac package is available to older installs")
    try expect(checkAssets([mac], stable: false) == .current &&
               checkAssets([mac], local: "0.3.1", stable: false) == .current, "Previews never advertise an update")
    let invalidFields: [(String, Any)] = [
        ("name", "Dryless-0.3.1-Windows-x64.exe"), ("state", "starter"),
        ("size", 0), ("size", -1), ("size", true), ("size", "1024"), ("size", 1.5),
        ("browser_download_url", download + "?redirect"),
        ("browser_download_url", download.replacingOccurrences(of: "github.com", with: "example.org")),
        ("browser_download_url", download.replacingOccurrences(of: "/v0.3.1/", with: "/v0.3.0/"))
    ]
    for (key, value) in invalidFields {
        var invalid = mac
        invalid[key] = value
        try expect(checkAssets([invalid]) == .missingPackage, "Reject invalid Mac asset \(key): \(value)")
    }
    try expect(checkAssets([[:]]) == .missingPackage && checkAssets("invalid") == .missingPackage,
               "Malformed assets cannot offer an update")
    try expect(checkAssets([NSNull(), [:], mac]) == .available("0.3.1"), "Skip unrelated incomplete assets")
}
