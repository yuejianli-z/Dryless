import Foundation

public enum SoundTheme: String, Codable, CaseIterable, Equatable, Identifiable {
    case polite
    case sharp
    case original
    case blip

    public var id: String { rawValue }

    public var displayName: String {
        switch self {
        case .polite: return "Polite"
        case .sharp: return "Sharp"
        case .original: return "Ding"
        case .blip: return "Blip"
        }
    }
}

public enum CameraStartup: String, Codable, CaseIterable {
    case remember, off, on
}

public enum HistoryRetention: Int, Sendable, Codable, CaseIterable {
    case forever = 0, ninetyDays = 90, thirtyDays = 30

    public func isShorter(than previous: Self) -> Bool {
        self != .forever && (previous == .forever || rawValue < previous.rawValue)
    }

    public func cutoff(now: Date, calendar: Calendar) -> Date? {
        guard self != .forever else { return nil }
        return calendar.date(byAdding: .day, value: 1 - rawValue, to: calendar.startOfDay(for: now))
            .map { calendar.startOfDay(for: $0) }
    }
}

public struct AppSettings: Codable, Equatable {
    public var alertDelaySeconds: Int
    public var escalationIntervalSeconds: Int
    public var blinkRatioThreshold: Double
    public var minClosedFrames: Int
    public var minClosedMilliseconds: Int
    public var processEveryNFrames: Int
    public var cameraIndex: Int
    public var cameraWidth: Int
    public var cameraHeight: Int
    public var soundEnabled: Bool
    public var soundTheme: SoundTheme
    public var previewVisible: Bool
    public var cameraEnabledOnLaunch: Bool
    public var cameraStartup: CameraStartup = .remember
    public var loginPromptHandled = false
    public var backgroundAtLogin = true
    public var keepRunningOnClose = true
    public var pauseOnLock = true
    public var resumeOnUnlock = true
    public var saveHistory = true
    public var historyRetention: HistoryRetention = .forever
    public var offlineMode = false
    public var language: AppLanguage

    public var shouldStartCamera: Bool {
        cameraStartup == .on || (cameraStartup == .remember && cameraEnabledOnLaunch)
    }

    public mutating func setCameraStartup(_ choice: CameraStartup, active: Bool) {
        cameraStartup = choice
        if choice == .remember { cameraEnabledOnLaunch = active }
    }

    public static let `default` = AppSettings()

    public init(
        alertDelaySeconds: Int = 8,
        escalationIntervalSeconds: Int = 5,
        blinkRatioThreshold: Double = 0.60,
        minClosedFrames: Int = 0,
        minClosedMilliseconds: Int = 0,
        processEveryNFrames: Int = 2,
        cameraIndex: Int = 0,
        cameraWidth: Int = 640,
        cameraHeight: Int = 480,
        soundEnabled: Bool = true,
        soundTheme: SoundTheme = .blip,
        previewVisible: Bool = true,
        cameraEnabledOnLaunch: Bool = false,
        language: AppLanguage = .en
    ) {
        self.alertDelaySeconds = alertDelaySeconds
        self.escalationIntervalSeconds = escalationIntervalSeconds
        self.blinkRatioThreshold = blinkRatioThreshold
        self.minClosedFrames = min(10, max(0, minClosedFrames))
        self.minClosedMilliseconds = minClosedFrames > 0 ? 0 : min(300, max(0, minClosedMilliseconds))
        self.processEveryNFrames = min(5, max(1, processEveryNFrames))
        self.cameraIndex = cameraIndex
        self.cameraWidth = cameraWidth
        self.cameraHeight = cameraHeight
        self.soundEnabled = soundEnabled
        self.soundTheme = soundTheme
        self.previewVisible = previewVisible
        self.cameraEnabledOnLaunch = cameraEnabledOnLaunch
        self.language = language
    }

    public init(from decoder: Decoder) throws {
        let defaults = AppSettings.default
        let container = try decoder.container(keyedBy: CodingKeys.self)
        alertDelaySeconds = (try? container.decode(Int.self, forKey: .alertDelaySeconds)) ?? defaults.alertDelaySeconds
        escalationIntervalSeconds = (try? container.decode(Int.self, forKey: .escalationIntervalSeconds)) ?? defaults.escalationIntervalSeconds
        blinkRatioThreshold = (try? container.decode(Double.self, forKey: .blinkRatioThreshold)) ?? defaults.blinkRatioThreshold
        let frames = (try? container.decode(Int.self, forKey: .minClosedFrames)) ?? 0
        let milliseconds = (try? container.decode(Int.self, forKey: .minClosedMilliseconds)) ?? 0
        minClosedFrames = min(10, max(0, frames))
        minClosedMilliseconds = frames > 0 ? 0 : min(300, max(0, milliseconds))
        processEveryNFrames = min(5, max(1, (try? container.decode(Int.self, forKey: .processEveryNFrames)) ?? defaults.processEveryNFrames))
        cameraIndex = (try? container.decode(Int.self, forKey: .cameraIndex)) ?? defaults.cameraIndex
        cameraWidth = (try? container.decode(Int.self, forKey: .cameraWidth)) ?? defaults.cameraWidth
        cameraHeight = (try? container.decode(Int.self, forKey: .cameraHeight)) ?? defaults.cameraHeight
        soundEnabled = (try? container.decode(Bool.self, forKey: .soundEnabled)) ?? defaults.soundEnabled
        soundTheme = (try? container.decode(SoundTheme.self, forKey: .soundTheme)) ?? defaults.soundTheme
        previewVisible = (try? container.decode(Bool.self, forKey: .previewVisible)) ?? defaults.previewVisible
        cameraEnabledOnLaunch = (try? container.decode(Bool.self, forKey: .cameraEnabledOnLaunch)) ?? defaults.cameraEnabledOnLaunch
        cameraStartup = (try? container.decode(CameraStartup.self, forKey: .cameraStartup)) ?? defaults.cameraStartup
        loginPromptHandled = (try? container.decode(Bool.self, forKey: .loginPromptHandled)) ?? defaults.loginPromptHandled
        backgroundAtLogin = (try? container.decode(Bool.self, forKey: .backgroundAtLogin)) ?? defaults.backgroundAtLogin
        keepRunningOnClose = (try? container.decode(Bool.self, forKey: .keepRunningOnClose)) ?? defaults.keepRunningOnClose
        pauseOnLock = (try? container.decode(Bool.self, forKey: .pauseOnLock)) ?? defaults.pauseOnLock
        resumeOnUnlock = (try? container.decode(Bool.self, forKey: .resumeOnUnlock)) ?? defaults.resumeOnUnlock
        saveHistory = (try? container.decode(Bool.self, forKey: .saveHistory)) ?? defaults.saveHistory
        historyRetention = (try? container.decode(HistoryRetention.self, forKey: .historyRetention)) ?? defaults.historyRetention
        offlineMode = (try? container.decode(Bool.self, forKey: .offlineMode)) ?? defaults.offlineMode
        language = (try? container.decode(AppLanguage.self, forKey: .language)) ?? defaults.language
    }
}
