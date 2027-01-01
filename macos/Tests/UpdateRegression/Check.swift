import DrylessCore
import Foundation

// Compile this file with ReleaseCheck.swift and link DrylessCore.
// The process never instantiates the application, the singleton, or a URL session.
private final class Preferences: UpdatePreferences {
    var values = [String: Any]()
    func object(forKey key: String) -> Any? { values[key] }
    func set(_ value: Any?, forKey key: String) { values[key] = value }
}

@MainActor
private final class Fixture {
    let preferences = Preferences()
    var now = 1_750_000_000.0
    var requests = [TimeInterval]()
    var waiting = [(TimeInterval, CheckedContinuation<Void, Never>)]()
    var answer: Result<GitHubRelease.Availability, Error> = .success(.available("0.3.2"))
    var holdResponse = false
    var held: CheckedContinuation<Void, Never>?

    func service(suffix: String = "", build: String = "0.3.1", demo: Bool = false) -> ReleaseCheck {
        ReleaseCheck(bundleID: "com.yuejianli.dryless.mac" + suffix, version: "0.3.1", build: build,
                     demo: demo, defaults: preferences, now: { self.now },
                     sleep: { delay in
                         await withCheckedContinuation { self.waiting.append((delay, $0)) }
                     }, fetch: { version in
                         precondition(version == "0.3.1")
                         self.requests.append(self.now)
                         if self.holdResponse { await withCheckedContinuation { self.held = $0 } }
                         return try self.answer.get()
                     })
    }

    func wake(after interval: TimeInterval) {
        now += interval
        let timers = waiting
        waiting.removeAll()
        for (_, continuation) in timers { continuation.resume() }
    }

    func until(_ done: () -> Bool) async {
        for _ in 0..<1000 {
            if done() { return }
            await Task.yield()
        }
        preconditionFailure("Expected scheduled action did not occur")
    }
}

@main
struct UpdateRegression {
    @MainActor static func main() async {
        let fixture = Fixture()
        for preview in [fixture.service(suffix: ".preview"), fixture.service(suffix: ".preview.031d"),
                        fixture.service(build: "301.4"), fixture.service(demo: true)] {
            preview.setOffline(false)
            preview.setAutomatic(true)
            preview.startMonitoring()
            preview.checkNow()
            precondition(!preview.stableBuild && !preview.automatic && preview.status == .idle)
            preview.stopMonitoring()
        }
        precondition(fixture.preferences.values.isEmpty && fixture.requests.isEmpty && fixture.waiting.isEmpty)
        print("PASS previews, custom preview identifiers and demos cannot check")

        let service = fixture.service()
        service.startMonitoring()
        service.checkNow()
        precondition(service.offline && fixture.preferences.values.isEmpty)
        service.setOffline(false)
        service.startMonitoring()
        service.startMonitoring()
        await fixture.until { service.available == "0.3.2" && fixture.waiting.count == 1 }
        precondition(fixture.requests.count == 1 && fixture.waiting[0].0 == 86_400)
        service.skip()
        fixture.wake(after: 86_399)
        await fixture.until { fixture.waiting.count == 1 }
        precondition(fixture.requests.count == 1 && fixture.waiting[0].0 == 1)
        fixture.wake(after: 1)
        await fixture.until { fixture.requests.count == 2 && fixture.waiting.count == 1 }
        precondition(service.available == nil && fixture.requests[1] - fixture.requests[0] == 86_400)
        service.stopMonitoring()
        fixture.wake(after: 3)
        print("PASS no windows required, 24-hour boundary, idempotent start and skip")

        let relaunched = fixture.service()
        relaunched.setOffline(false)
        relaunched.startMonitoring()
        await fixture.until { fixture.waiting.count == 1 }
        precondition(fixture.requests.count == 2 && fixture.waiting[0].0 == 86_397)
        fixture.answer = .failure(URLError(.timedOut))
        fixture.wake(after: 86_397)
        await fixture.until { fixture.requests.count == 3 && fixture.waiting.count == 1 }
        relaunched.setOffline(true)
        fixture.wake(after: 300)
        relaunched.setAutomatic(false)
        relaunched.checkNow()
        precondition(relaunched.automatic && relaunched.status == .idle)
        relaunched.setOffline(false)
        await fixture.until { fixture.waiting.count == 1 }
        precondition(fixture.requests.count == 3 && fixture.waiting[0].0 == 86_100)
        print("PASS relaunch, failed attempt reservation and offline preserve preference")

        relaunched.setAutomatic(false)
        fixture.wake(after: 86_400)
        fixture.answer = .success(.current)
        relaunched.checkNow()
        relaunched.checkNow()
        await fixture.until { relaunched.status == .current }
        precondition(fixture.requests.count == 4 && fixture.waiting.isEmpty)
        relaunched.stopMonitoring()
        let off = fixture.service()
        off.setOffline(false)
        off.startMonitoring()
        precondition(!off.automatic)
        off.setAutomatic(true)
        await fixture.until { fixture.waiting.count == 1 }
        precondition(fixture.requests.count == 4 && fixture.waiting[0].0 == 86_400)
        print("PASS opt-out persists, manual checks coalesce and postpone next auto check")

        fixture.answer = .success(.available("0.4.0"))
        fixture.holdResponse = true
        fixture.wake(after: 86_400)
        await fixture.until { fixture.held != nil && fixture.waiting.count == 1 }
        off.setOffline(true)
        fixture.wake(after: 86_400)
        fixture.held?.resume()
        fixture.held = nil
        fixture.holdResponse = false
        for _ in 0..<10 { await Task.yield() }
        precondition(off.available == nil && off.status == .idle && fixture.requests.count == 5)
        off.setOffline(false)
        await fixture.until { off.available == "0.4.0" && fixture.waiting.count == 1 }
        off.stopMonitoring()
        fixture.wake(after: 86_400)
        for _ in 0..<10 { await Task.yield() }
        precondition(fixture.requests.count == 6 && fixture.waiting.isEmpty)
        print("PASS late responses discarded, resume when due and stop without background traffic")

        let toggled = fixture.service()
        toggled.setOffline(false)
        fixture.holdResponse = true
        toggled.startMonitoring()
        await fixture.until { fixture.held != nil && fixture.waiting.count == 1 }
        toggled.setAutomatic(false)
        fixture.wake(after: 86_400)
        fixture.held?.resume()
        fixture.held = nil
        for _ in 0..<10 { await Task.yield() }
        precondition(toggled.available == nil && fixture.requests.count == 7 && fixture.waiting.isEmpty)
        toggled.setAutomatic(true)
        await fixture.until { fixture.held != nil && fixture.waiting.count == 1 }
        toggled.checkNow()
        toggled.setAutomatic(false)
        fixture.wake(after: 1)
        fixture.held?.resume()
        fixture.held = nil
        await fixture.until { toggled.available == "0.4.0" }
        precondition(fixture.requests.count == 8 && fixture.waiting.isEmpty)
        toggled.stopMonitoring()
        print("PASS disabling automatic checks cancels an automatic request but preserves explicit manual requests")
    }
}
