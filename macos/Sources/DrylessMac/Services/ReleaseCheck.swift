import AppKit
import Combine
import Foundation
import DrylessCore

protocol UpdatePreferences: AnyObject {
    func object(forKey key: String) -> Any?
    func set(_ value: Any?, forKey key: String)
}

extension UserDefaults: UpdatePreferences {}

/// One application-level schedule also serves menu-bar-only sessions.
@MainActor
final class ReleaseCheck: ObservableObject {
    static let shared = ReleaseCheck()

    enum Status: Equatable { case idle, checking, current, missingPackage, failed, skipped, browserError }
    @Published private(set) var status: Status = .idle
    @Published private(set) var available: String?
    @Published private(set) var automatic: Bool
    @Published private(set) var offline = true
    let stableBuild: Bool
    let localVersion: String

    private let defaults: UpdatePreferences
    private let now: () -> TimeInterval
    private let sleep: @MainActor (TimeInterval) async throws -> Void
    private let fetch: @MainActor (String) async throws -> GitHubRelease.Availability
    private var monitoring = false
    private var timer: Task<Void, Never>?
    private let disabled: Bool
    private var request: Task<Void, Never>?
    private var manual = false
    private static let day: TimeInterval = 86_400
    private enum Key {
        static let automatic = "dryless.updates.automatic"
        static let lastAttempt = "dryless.updates.lastAttempt"
        static let skipped = "dryless.updates.skipped"
    }

    private convenience init() {
        let bundle = Bundle.main
        let process = ProcessInfo.processInfo
        self.init(
            bundleID: bundle.bundleIdentifier,
            version: bundle.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String,
            build: bundle.object(forInfoDictionaryKey: "CFBundleVersion") as? String,
            demo: process.arguments.contains("--readme-demo") || process.environment["XCODE_RUNNING_FOR_PREVIEWS"] == "1",
            defaults: UserDefaults.standard,
            now: { Date().timeIntervalSince1970 },
            sleep: { try await Task.sleep(for: .seconds($0)) },
            fetch: { try await GitHubRelease.latest(localVersion: $0, stable: true) }
        )
    }

    init(bundleID: String?, version: String?, build: String?, demo: Bool,
         defaults: UpdatePreferences, now: @escaping () -> TimeInterval,
         sleep: @escaping @MainActor (TimeInterval) async throws -> Void,
         fetch: @escaping @MainActor (String) async throws -> GitHubRelease.Availability) {
        let stable = !demo && GitHubRelease.isStableBuild(bundleID: bundleID, version: version, build: build)
        self.stableBuild = stable
        self.disabled = demo
        self.localVersion = version ?? "0.3.1"
        self.defaults = defaults
        self.now = now
        self.sleep = sleep
        self.fetch = fetch
        automatic = stable && (defaults.object(forKey: Key.automatic) as? Bool ?? true)
    }

    func startMonitoring() {
        guard stableBuild, !monitoring else { return }
        monitoring = true
        schedule()
    }

    func stopMonitoring() {
        monitoring = false
        timer?.cancel()
        timer = nil
        cancelRequest()
    }

    private func cancelRequest() {
        request?.cancel()
        request = nil
        status = .idle
    }

    func setOffline(_ enabled: Bool) {
        guard offline != enabled else { return }
        offline = enabled
        if enabled {
            cancelRequest()
            available = nil
        }
        schedule()
    }

    func setAutomatic(_ enabled: Bool) {
        guard stableBuild, !offline, automatic != enabled else { return }
        automatic = enabled
        defaults.set(enabled, forKey: Key.automatic)
        if !enabled && request != nil && !manual { cancelRequest() }
        schedule()
    }

    // Re-read the persisted reservation at every wake, including after a
    // manual check, clock change or relaunch. Failed attempts count too.
    private func schedule() {
        timer?.cancel()
        timer = nil
        guard monitoring, automatic, !offline else { return }
        let remaining = GitHubRelease.delay(now: now(),
                                           lastAttempt: defaults.object(forKey: Key.lastAttempt) as? Double ?? 0)
        if remaining == 0 { start(manually: false) }
        let delay = remaining == 0 ? Self.day : remaining
        timer = Task { [weak self, sleep] in
            do { try await sleep(max(1, delay)) }
            catch { return }
            guard !Task.isCancelled else { return }
            self?.timer = nil
            self?.schedule()
        }
    }

    func checkNow() {
        start(manually: true)
    }

    private func start(manually: Bool) {
        guard GitHubRelease.canCheck(stable: stableBuild, automatic: automatic,
                                     demo: disabled, manual: manually, offline: offline) else { return }
        if request != nil {
            if manually {
                manual = true
                status = .checking
            }
            return
        }
        manual = manually
        defaults.set(now(), forKey: Key.lastAttempt)
        if manual { status = .checking }
        request = Task {
            guard !Task.isCancelled, !offline else { return }
            let result = try? await fetch(localVersion)
            // A cancelled request may finish after a new manual one has started.
            guard !Task.isCancelled else { return }
            request = nil
            guard let result else {
                if manual {
                    available = nil
                    status = .failed
                }
                return
            }
            switch result {
            case .available(let version):
                // GitHub can roll back to a skipped version after withdrawing a release.
                let skipped = !manual && version == (defaults.object(forKey: Key.skipped) as? String)
                available = skipped ? nil : version
                status = .idle
            case .missingPackage:
                available = nil
                status = manual ? .missingPackage : .idle
            case .current:
                available = nil
                status = manual ? .current : .idle
            }
        }
    }

    func skip() {
        guard let available, status != .checking else { return }
        defaults.set(available, forKey: Key.skipped)
        self.available = nil
        status = .skipped
    }

    func openRelease() {
        guard stableBuild, !offline, !disabled, let available, let url = URL(string: GitHubRelease.page + available) else { return }
        status = NSWorkspace.shared.open(url) ? .idle : .browserError
    }
}

private extension GitHubRelease {
    static func latest(localVersion: String, stable: Bool) async throws -> Availability {
        let config = URLSessionConfiguration.ephemeral
        config.httpCookieStorage = nil
        config.urlCredentialStorage = nil
        config.urlCache = nil
        config.timeoutIntervalForRequest = 8
        config.timeoutIntervalForResource = 8
        let session = URLSession(configuration: config, delegate: NoRedirects(), delegateQueue: nil)
        defer { session.invalidateAndCancel() }
        var query = URLRequest(url: endpoint)
        query.setValue("Dryless-Update-Check", forHTTPHeaderField: "User-Agent")
        query.setValue("application/vnd.github+json", forHTTPHeaderField: "Accept")
        query.setValue("identity", forHTTPHeaderField: "Accept-Encoding")
        let (bytes, response) = try await session.bytes(for: query)
        guard let http = response as? HTTPURLResponse,
              http.statusCode == 200, http.url == endpoint, http.expectedContentLength <= Int64(limit),
              (http.value(forHTTPHeaderField: "Content-Encoding") ?? "identity").lowercased() == "identity"
        else { throw URLError(.badServerResponse) }
        var data = Data()
        for try await byte in bytes {
            guard data.count < limit else { throw URLError(.dataLengthExceedsMaximum) }
            data.append(byte)
        }
        guard http.expectedContentLength < 0 || http.expectedContentLength == Int64(data.count)
        else { throw URLError(.badServerResponse) }
        return try availability(data, localVersion: localVersion, stable: stable)
    }
}

private final class NoRedirects: NSObject, URLSessionTaskDelegate {
    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse, newRequest request: URLRequest,
                    completionHandler: @escaping @Sendable (URLRequest?) -> Void) {
        completionHandler(nil)
    }
}
