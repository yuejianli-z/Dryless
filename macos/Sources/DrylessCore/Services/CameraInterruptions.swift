/// A wake or unlock only ends its own interruption. A user stop cancels any pending restart.
public struct CameraInterruptions {
    public enum Reason { case sleep, session, lock }
    private var reasons: Set<Reason> = []
    private var restart = false
    public var restartPending: Bool { restart }
    public var blocked: Bool { !reasons.isEmpty }
    public init() {}

    public mutating func begin(_ reason: Reason, active: Bool, starting: Bool = false, settings: AppSettings) -> Bool {
        guard reason != .lock || settings.pauseOnLock, reasons.insert(reason).inserted else { return false }
        guard reasons.count == 1 else { return false }
        restart = active && settings.resumeOnUnlock
        // Cancel in-flight starts too, but only a running session may resume.
        return active || starting
    }

    public mutating func end(_ reason: Reason, settings: AppSettings) -> Bool {
        guard reasons.remove(reason) != nil, reasons.isEmpty else { return false }
        defer { restart = false }
        return restart && settings.resumeOnUnlock
    }

    public mutating func cancelRestart() { restart = false }
}
