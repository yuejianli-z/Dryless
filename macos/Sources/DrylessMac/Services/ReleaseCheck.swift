import AppKit
import Combine
import Foundation
import DrylessCore

/// One shared check for all windows. Version checks never download an installer.
@MainActor
final class ReleaseCheck: ObservableObject {
    static let shared = ReleaseCheck()

    enum Status: Equatable { case idle, checking, current, missingPackage, failed, skipped, browserError }
    @Published private(set) var status: Status = .idle
    @Published private(set) var available: String?
    @Published private(set) var automatic: Bool
    let stableBuild: Bool
    let localVersion: String

    private let defaults: UserDefaults
    private let disabled: Bool
    private var request: Task<Void, Never>?
    private var manual = false
    private static let day: TimeInterval = 86_400
    private enum Key {
        static let automatic = "dryless.updates.automatic"
        static let lastAttempt = "dryless.updates.lastAttempt"
        static let skipped = "dryless.updates.skipped"
    }

    private init() {
        let bundle = Bundle.main
        let short = bundle.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String
        let build = bundle.object(forInfoDictionaryKey: "CFBundleVersion") as? String
        let process = ProcessInfo.processInfo
        let isDisabled = process.arguments.contains("--readme-demo")
            || process.environment["XCODE_RUNNING_FOR_PREVIEWS"] == "1"
        // The preview has a numeric marketing version, but a .preview bundle ID
        // and a distinct build number (e.g. 300.8). Local builds are manual too.
        let isStable = !isDisabled && bundle.bundleIdentifier == "com.yuejianli.dryless.mac"
            && short != nil && short == build && GitHubRelease.version(short ?? "") != nil
        let preferences = UserDefaults.standard
        disabled = isDisabled
        localVersion = short ?? "0.3.0"
        stableBuild = isStable
        defaults = preferences
        automatic = isStable && (preferences.object(forKey: Key.automatic) == nil
            || preferences.bool(forKey: Key.automatic))
    }

    func setAutomatic(_ enabled: Bool) {
        guard stableBuild else { return }
        automatic = enabled
        defaults.set(enabled, forKey: Key.automatic)
        if !enabled && request != nil && !manual {
            request?.cancel()
            request = nil
            status = .idle
        }
    }

    // The active window's view task sleeps until the next possible attempt.
    // Other windows and relaunches see the same reservation, even after failure.
    func runDailyChecks() async {
        while automatic && !Task.isCancelled {
            let remaining = GitHubRelease.delay(now: Date().timeIntervalSince1970,
                                                lastAttempt: defaults.double(forKey: Key.lastAttempt))
            if remaining == 0 {
                start(manually: false)
            }
            let delay = remaining == 0 ? Self.day : remaining
            do { try await Task.sleep(for: .seconds(max(1, delay))) }
            catch { return }
        }
    }

    func checkNow() {
        start(manually: true)
    }

    private func start(manually: Bool) {
        guard GitHubRelease.canCheck(stable: stableBuild, automatic: automatic,
                                     demo: disabled, manual: manually) else { return }
        if request != nil {
            if manually {
                manual = true
                status = .checking
            }
            return
        }
        manual = manually
        if stableBuild {
            defaults.set(Date().timeIntervalSince1970, forKey: Key.lastAttempt)
        }
        if manual { status = .checking }
        request = Task {
            let result = try? await GitHubRelease.latest(localVersion: localVersion, stable: stableBuild)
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
                let skipped = !manual && version == defaults.string(forKey: Key.skipped)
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
        guard let available, let url = URL(string: GitHubRelease.page + available) else { return }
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
