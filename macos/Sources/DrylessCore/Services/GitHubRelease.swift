import Foundation

public struct GitHubRelease: Decodable {
    let draft: Bool
    let prerelease: Bool
    let tag_name: String
    let html_url: String

    public static let page = "https://github.com/yuejianli-z/Dryless/releases/tag/v"
    public static let endpoint = URL(string: "https://api.github.com/repos/yuejianli-z/Dryless/releases/latest")!
    public static let limit = 256 * 1024

    public static func version(_ text: String) -> [Int]? {
        let parts = text.split(separator: ".", omittingEmptySubsequences: false)
        guard parts.count == 3 else { return nil }
        let numbers = parts.compactMap { part -> Int? in
            guard part.utf8.count <= 9, let n = Int(part), n >= 0, String(n) == part else { return nil }
            return n
        }
        return numbers.count == 3 ? numbers : nil
    }

    public static func isStableBuild(bundleID: String?, version: String?, build: String?) -> Bool {
        guard bundleID == "com.yuejianli.dryless.mac", let version, version == build else { return false }
        return Self.version(version) != nil
    }

    public static func delay(now: TimeInterval, lastAttempt: TimeInterval) -> TimeInterval {
        guard lastAttempt > 0 else { return 0 }
        return min(86_400, max(0, 86_400 - (now - lastAttempt)))
    }

    public static func canCheck(stable: Bool, automatic: Bool, demo: Bool, manual: Bool, offline: Bool = false) -> Bool {
        stable && !offline && !demo && (manual || automatic)
    }

    public static func validatedVersion(_ data: Data) throws -> String {
        guard data.count <= limit else { throw URLError(.dataLengthExceedsMaximum) }
        let release = try JSONDecoder().decode(Self.self, from: data)
        let number = String(release.tag_name.dropFirst())
        guard !release.draft, !release.prerelease, release.tag_name.hasPrefix("v"),
              version(number) != nil, release.html_url == page + number
        else { throw URLError(.badServerResponse) }
        return number
    }

    public enum Availability: Equatable {
        case current, missingPackage, available(String)
    }

    public static func availability(_ data: Data, localVersion: String, stable: Bool) throws -> Availability {
        guard stable else { return .current }
        let number = try validatedVersion(data)
        guard let local = version(localVersion), let remote = version(number) else {
            throw URLError(.badServerResponse)
        }
        guard local.lexicographicallyPrecedes(remote) else {
            return .current
        }

        // A release can be published while only the other platform's files are ready.
        let name = "Dryless-\(number)-macOS-arm64.dmg"
        let url = "https://github.com/yuejianli-z/Dryless/releases/download/v\(number)/\(name)"
        let release = try JSONSerialization.jsonObject(with: data) as? [String: Any]
        let assets = release?["assets"] as? [Any] ?? []
        let ready = assets.contains { item in
            guard let asset = item as? [String: Any],
                  asset["name"] as? String == name, asset["state"] as? String == "uploaded",
                  asset["browser_download_url"] as? String == url,
                  let size = asset["size"] as? NSNumber, CFGetTypeID(size) == CFNumberGetTypeID()
            else { return false }
            return !CFNumberIsFloatType(size) && size.int64Value > 0
        }
        return ready ? .available(number) : .missingPackage
    }
}
