import AppKit
import Combine
import DrylessCore
import Foundation
import UniformTypeIdentifiers

@MainActor
final class AppController: ObservableObject {
    @Published var snapshot: SessionSnapshot = .initial
    @Published var isPaused = false
    @Published var rhythmWindow: SessionWindow = .initialWindow
    @Published var alertCounts: [AlertLevel: Int] = Dictionary(
        uniqueKeysWithValues: AlertLevel.allCases.map { ($0, 0) }
    )
    @Published var historyError: String?
    @Published private(set) var maintenanceError: String?
    private var exportToken: HistoryExportToken?
    private var pendingWrites = HistoryExportToken()
    @Published private(set) var historyRevision = 0
    @Published private(set) var hasTracked = false
    private var earliestSavedMinute = Date.distantPast
    private var earliestShownMinute = Date.distantPast
    enum ExportResult {
        case saved(String)
        case failed(String)
    }
    @Published private(set) var exportResult: ExportResult?
    @Published private(set) var exporting = false

    let settingsStore: SettingsStore
    let historyStore: HistoryStore
    private let historyQueue = DispatchQueue(label: "Dryless.history", qos: .utility)
    var cameraFree: Bool {
        #if DRYLESS_CAMERA_FREE
        return true
        #else
        return false
        #endif
    }
    let camera: CameraService
    let readmeDemo: ReadmeDemoFixture?

    private let alerts = AlertService()
    @Published private var diagnosticsRequested = false
    var canShowDiagnostics: Bool {
        camera.state == .running && settingsStore.settings.previewVisible
    }
    // Hiding the preview only suspends the panel. Ending capture clears the opt-in.
    var diagnosticsVisible: Bool {
        get { canShowDiagnostics && diagnosticsRequested }
        set {
            guard canShowDiagnostics else { return }
            diagnosticsRequested = newValue
        }
    }
    private(set) var observation: FrameObservation?
    private(set) var readingStamp: TimeInterval = 0
    private var cues = CuePolicy()
    private var display = MonitorFilter()
    private var watchdog: Task<Void, Never>?
    private var lastFrame: TimeInterval = 0
    private var liveWindow: LiveBlinkWindow?
    private var sessionStartDate = Date()
    private var sessionStartUptime = ProcessInfo.processInfo.systemUptime
    private var lastDisplayUptime: TimeInterval = 0
    private var previousCameraState: CameraState = .off
    private var hasStarted = false
    private var interruptions = CameraInterruptions()
    private var lastHandled: TimeInterval?
    private var cancellables: Set<AnyCancellable> = []

    init(
        settingsStore: SettingsStore = SettingsStore(),
        historyStore: HistoryStore = HistoryStore(),
        camera: CameraService = CameraService(),
        readmeDemo: ReadmeDemoFixture? = nil
    ) {
        self.settingsStore = settingsStore
        self.historyStore = historyStore
        self.camera = camera
        self.readmeDemo = readmeDemo

        camera.onMeasurement = { [weak self] measurement, frameUptime in
            // CameraService validates the generation again on the main queue.
            self?.lastFrame = frameUptime
            self?.handle(measurement, at: frameUptime)
        }

        settingsStore.$settings
            .sink { [weak self] settings in
                guard let self else { return }
                self.objectWillChange.send()
                self.camera.updateSettings(settings)
                ReleaseCheck.shared.setOffline(self.cameraFree || settings.offlineMode || self.readmeDemo != nil)
                if !settings.soundEnabled {
                    self.alerts.cancelAutomatic()
                }
            }
            .store(in: &cancellables)

        settingsStore.$loadError
            .sink { [weak self] error in
                self?.historyError = error
            }
            .store(in: &cancellables)

        camera.$state
            .dropFirst()
            .sink { [weak self] state in
                self?.cameraStateDidChange(state)
            }
            .store(in: &cancellables)

        camera.objectWillChange
            .sink { [weak self] _ in self?.objectWillChange.send() }
            .store(in: &cancellables)

        alerts.objectWillChange
            .sink { [weak self] _ in self?.objectWillChange.send() }
            .store(in: &cancellables)
    }

    var language: AppLanguage { settingsStore.settings.language }
    var isPreviewingSound: Bool { alerts.isPreviewing }
    var isPreviewingSoundSequence: Bool { alerts.isPreviewingSequence }
    var previewStage: Int? { alerts.previewStage }
    var audioError: String? { alerts.lastError }

    var primaryState: PrimaryAppState {
        switch camera.state {
        case .off: return .cameraOff
        case .starting: return .starting
        case .stopping: return .stopping
        case .suspended: return .suspended
        case .denied: return .permissionDenied
        case .unavailable: return .cameraUnavailable
        case .failed: return .cameraError
        case .running: break
        }
        if isPaused { return .paused }
        if snapshot.microbreakActive { return .microbreak }
        switch snapshot.eyeState {
        case .absent:
            if snapshot.presence == .person { return .person }
            return snapshot.presence == .away ? .noFace : .checking
        case .calibrating: return .calibrating
        case .unknown: return .waiting
        case .resting: return .resting
        default: break
        }
        if let level = snapshot.alertLevel { return .alert(level) }
        return snapshot.sideView ? .sideView : .monitoring
    }

    var menuBarEyeState: BrandEyeState {
        switch camera.state {
        case .running: return .open
        default: return .closed
        }
    }

    var cameraIsOnOrStarting: Bool {
        camera.state == .running || camera.state == .starting || interruptions.restartPending
    }

    func start() {
        guard !hasStarted else { return }
        hasStarted = true
        if readmeDemo != nil {
            startCamera()
            return
        }
        observeSystemLifecycle()
        maintainHistory()
        guard !cameraFree else { return }
        ReleaseCheck.shared.startMonitoring()
        if settingsStore.settings.shouldStartCamera {
            camera.start(settings: settingsStore.settings)
        }
    }

    func toggleCamera() {
        guard !cameraFree else { return }
        if interruptions.restartPending { stopCamera(); return }
        switch camera.state {
        case .running, .starting:
            stopCamera()
        case .stopping:
            break
        default:
            startCamera()
        }
    }

    func startCamera() {
        guard !cameraFree, camera.state.canStart, !interruptions.blocked else { return }
        if let readmeDemo {
            // Demo windows must never open the real camera, including after a toggle.
            let settings = settingsStore.settings
            camera.startReadmeDemo(settings: settings, image: settings.previewVisible ? readmeDemo.image : nil)
            observation = readmeDemo.diagnosticSample
            snapshot = readmeDemo.snapshot
            alertCounts = readmeDemo.alertCounts
            return
        }
        camera.start(settings: settingsStore.settings, allowPermissionRequest: true)
    }

    func stopCamera() {
        interruptions.cancelRestart()
        _ = updateSettings { $0.cameraEnabledOnLaunch = false }
        alerts.cancelAll()
        camera.stop()
    }

    func togglePause() {
        guard camera.state == .running else { return }
        isPaused.toggle()
        cues = CuePolicy()
        snapshot.noBlinkSeconds = nil
        alerts.cancelAll()
        snapshot.alertLevel = nil
        snapshot.microbreakActive = false
        snapshot.microbreakPresenceSeconds = 0
        snapshot.microbreakRemainingSeconds = 0
    }

    func toggleSound() {
        let enable = !settingsStore.settings.soundEnabled
        _ = updateSettings { $0.soundEnabled = enable }
        if !enable { alerts.cancelAutomatic() }
    }

    func togglePreview() {
        _ = updateSettings { $0.previewVisible.toggle() }
    }

    @discardableResult
    func updateSettings(_ update: (inout AppSettings) -> Void) -> Bool {
        do {
            let previous = settingsStore.settings
            try settingsStore.mutate { settings in
                update(&settings)
                #if DRYLESS_CAMERA_FREE
                CameraFreePreview.constrain(&settings)
                #endif
            }
            let current = settingsStore.settings
            if !current.resumeOnUnlock { interruptions.cancelRestart() }
            if current.saveHistory != previous.saveHistory { skipPartialMinute() }
            if current.historyRetention != previous.historyRetention { maintainHistory() }
            if previous.alertDelaySeconds != current.alertDelaySeconds ||
                previous.escalationIntervalSeconds != current.escalationIntervalSeconds ||
                previous.blinkRatioThreshold != current.blinkRatioThreshold ||
                previous.minClosedFrames != current.minClosedFrames ||
                previous.minClosedMilliseconds != current.minClosedMilliseconds ||
                previous.processEveryNFrames != current.processEveryNFrames {
                cues.resetReminder()
                snapshot.alertLevel = nil
                snapshot.noBlinkSeconds = nil
                alerts.cancelAutomatic()
            }
            if let readmeDemo {
                if previous.previewVisible != current.previewVisible, camera.state == .running {
                    camera.startReadmeDemo(settings: current, image: current.previewVisible ? readmeDemo.image : nil)
                }
            } else if (previous.cameraWidth != current.cameraWidth || previous.cameraHeight != current.cameraHeight),
                camera.state == .running {
                camera.restart(settings: current)
            }
            return true
        } catch {
            historyError = error.localizedDescription
            NSSound.beep()
            return false
        }
    }

    func selectSoundTheme(_ theme: SoundTheme) {
        _ = updateSettings { $0.soundTheme = theme }
        alerts.preview(theme: theme, allStages: false)
    }

    func previewAllAlertStages() {
        if alerts.isPreviewingSequence {
            alerts.stopPreview()
        } else {
            alerts.preview(theme: settingsStore.settings.soundTheme, allStages: true)
        }
    }

    func stopSoundPreview() {
        alerts.stopPreview()
    }

    // Match the clock used by LiveBlinkWindow, even if the wall clock was adjusted.
    private func skipPartialMinute() {
        pendingWrites.cancel()
        pendingWrites = HistoryExportToken()
        let now = max(ProcessInfo.processInfo.systemUptime, lastHandled ?? 0)
        earliestSavedMinute = sessionStartDate.addingTimeInterval(now - sessionStartUptime)
    }

    func clearHistory() {
        skipPartialMinute()
        earliestShownMinute = earliestSavedMinute
        snapshot.recentMinutes.removeAll()
        maintainHistory(clear: true)
    }

    private func maintainHistory(clear: Bool = false) {
        let retention = settingsStore.settings.historyRetention
        guard clear || retention != .forever else { return }
        exportToken?.cancel()
        exportResult = nil
        let directory = historyStore.storageDirectory
        historyQueue.async {
            let store = HistoryStore(storageDirectory: directory)
            let result = Result {
                if clear { try store.clear() }
                else { try store.prune(retention) }
            }
            DispatchQueue.main.async { [weak self] in
                self?.historyRevision += 1
                switch result {
                case .success: self?.maintenanceError = nil
                case .failure(let error): self?.maintenanceError = error.localizedDescription
                }
            }
        }
    }

    private func persist(_ record: MinuteBlinkRecord) {
        let settings = settingsStore.settings
        guard settings.saveHistory, record.bucketStart >= earliestSavedMinute else { return }
        let directory = historyStore.storageDirectory
        let retention = settings.historyRetention
        let token = pendingWrites
        historyQueue.async { [weak self] in
            guard !token.isCancelled else { return }
            do {
                try HistoryStore(storageDirectory: directory).appendMinute(
                    record, retention: retention, token: token
                )
            } catch {
                let message = error.localizedDescription
                DispatchQueue.main.async { [weak self] in self?.historyError = message }
            }
        }
    }

    // Queue reads behind pending writes, including the minute that triggered a reload.
    func readHistory<T>(_ read: @escaping (HistoryStore) throws -> T) async throws -> T {
        let directory = historyStore.storageDirectory
        return try await withCheckedThrowingContinuation { continuation in
            historyQueue.async {
                continuation.resume(with: Result { try read(HistoryStore(storageDirectory: directory)) })
            }
        }
    }

    func exportHistory(from start: Date, through end: Date) {
        guard !exporting else { return }
        exporting = true
        exportResult = nil
        let panel = NSSavePanel()
        panel.allowedContentTypes = [.commaSeparatedText]
        panel.canCreateDirectories = true
        panel.nameFieldStringValue = "Dryless-history.csv"
        guard panel.runModal() == .OK, let url = panel.url else {
            exporting = false
            return
        }

        let token = HistoryExportToken()
        exportToken = token
        Task {
            defer { exporting = false; exportToken = nil }
            do {
                try await readHistory { snapshot in
                    try snapshot.exportCSV(from: start, through: end, to: url, token: token)
                }
                guard !token.isCancelled else { return }
                exportResult = .saved(url.lastPathComponent)
            } catch {
                guard !token.isCancelled else { return }
                exportResult = .failed(error.localizedDescription)
                NSSound.beep()
            }
        }
    }

    // SwiftUI can construct the window before AppKit delivers the login Apple event.
    weak var mainWindow: NSWindow? {
        didSet { mainWindow?.alphaValue = backgroundLaunch ? 0 : 1 }
    }
    @Published var backgroundLaunch = true {
        didSet { mainWindow?.alphaValue = backgroundLaunch ? 0 : 1 }
    }

    func activateMainWindow() {
        backgroundLaunch = false
        NSApp.setActivationPolicy(.regular)
        NSApp.activate(ignoringOtherApps: true)
        if mainWindow?.isMiniaturized == true { mainWindow?.deminiaturize(nil) }
        mainWindow?.makeKeyAndOrderFront(nil)
    }

    func shutdown() {
        ReleaseCheck.shared.stopMonitoring()
        alerts.cancelAll()
        camera.stop()
        if liveWindow != nil { endSession() }
        historyQueue.sync {} // Drain pending minutes only on application termination.
        #if DRYLESS_CAMERA_FREE
        CameraFreePreview.discard()
        #endif
    }

    private func beginSession() {
        earliestSavedMinute = .distantPast
        earliestShownMinute = .distantPast
        sessionStartDate = Date()
        sessionStartUptime = ProcessInfo.processInfo.systemUptime
        lastDisplayUptime = 0
        cues = CuePolicy()
        display = MonitorFilter()
        lastFrame = sessionStartUptime
        lastHandled = nil
        watchdog?.cancel()
        watchdog = Task { [weak self] in
            while !Task.isCancelled {
                do { try await Task.sleep(for: .milliseconds(100)) } catch { break }
                guard let self, self.camera.state == .running else { return }
                let now = ProcessInfo.processInfo.systemUptime
                let gap = now - self.lastFrame
                if self.camera.disconnectIfStalled(at: now) { return }
                if gap > OpenEyeClock.maxGap {
                    self.handle(nil, at: now)
                }
            }
        }
        let sessionID = UUID().uuidString
        liveWindow = LiveBlinkWindow(startUptime: sessionStartUptime, startDate: sessionStartDate, sessionID: sessionID)
        alertCounts = Dictionary(uniqueKeysWithValues: AlertLevel.allCases.map { ($0, 0) })
        snapshot = .initial
        observation = nil
    }

    private func endSession() {
        watchdog?.cancel()
        watchdog = nil
        cues = CuePolicy()
        for minute in liveWindow?.finish() ?? [] where minute.bucketStart >= earliestShownMinute {
            persist(minute)
            snapshot.recentMinutes.append(minute)
        }
        liveWindow = nil
        observation = nil
        snapshot.eyeState = .absent
        snapshot.presence = .checking
        snapshot.sideView = false
        snapshot.faceDetected = false
        snapshot.measurementValid = false
        snapshot.eyeRatio = nil
        snapshot.blinkRate = nil
        snapshot.noBlinkSeconds = nil
        snapshot.alertLevel = nil
        snapshot.microbreakActive = false
        snapshot.microbreakPresenceSeconds = 0
        snapshot.microbreakRemainingSeconds = 0
        snapshot.sessionEnded = snapshot.sessionDuration > 0
    }

    private func handle(_ frame: FrameObservation?, at nowUptime: TimeInterval) {
        guard camera.state == .running, nowUptime >= sessionStartUptime, liveWindow != nil else { return }
        // Never play a delayed result after the watchdog has reported a gap.
        if let lastHandled, nowUptime <= lastHandled { return }
        lastHandled = nowUptime
        let measurement = frame?.eyes ?? EyeMeasurement(faceDetected: false, leftOpenness: 0, rightOpenness: 0)
        let result = frame?.result ?? .missing(totalBlinks: snapshot.totalBlinks)
        if !hasTracked && result.state == .open && measurement.faceDetected { hasTracked = true }
        let rawChanged = frame?.result.state != observation?.result.state
        observation = frame
        let cue = cues.sample(at: nowUptime, state: result.state, blinked: result.blinked,
                              presence: measurement.presence, paused: isPaused, settings: settingsStore.settings)
        let microbreak = cue.microbreak
        if microbreak.started { alerts.cancelAll() }
        else if cue.stopAutomatic { alerts.cancelAutomatic() }
        if cue.playBreak { _ = alerts.playMicrobreak(settings: settingsStore.settings) }
        if let event = cue.event {
            alertCounts[event, default: 0] += 1
            _ = alerts.playBlink(level: event, settings: settingsStore.settings)
        }

        let live: LiveBlinkSnapshot
        do {
            guard let sample = try liveWindow?.sample(at: nowUptime, state: result.state, blinked: result.blinked) else {
                return
            }
            live = sample
        } catch {
            historyError = error.localizedDescription
            return
        }
        let completed = live.completedMinutes.filter { $0.bucketStart >= earliestShownMinute }
        for record in completed {
            persist(record)
        }

        display.update(at: nowUptime, state: result.state, rate: live.rate)
        let shown = display.shown ?? result.state
        let lateral = result.state == .open ? measurement.sideView : (shown.observed && snapshot.sideView)
        let presence = shown == .absent ? measurement.presence : .face
        let changed = result.blinked || shown != snapshot.eyeState || presence != snapshot.presence ||
            lateral != snapshot.sideView || cue.level != snapshot.alertLevel ||
            microbreak.isActive != snapshot.microbreakActive || !live.completedMinutes.isEmpty ||
            display.rate != snapshot.blinkRate || (cue.elapsed == 0 && (snapshot.noBlinkSeconds ?? 0) > 0)
        guard changed || rawChanged || nowUptime - lastDisplayUptime >= (camera.monitorVisible ? 0.05 : 1)
        else { return }
        readingStamp = nowUptime
        lastDisplayUptime = nowUptime
        var recent = snapshot.recentMinutes
        if !completed.isEmpty {
            recent.append(contentsOf: completed)
            if recent.count > 60 { recent.removeFirst(recent.count - 60) }
        }
        snapshot = SessionSnapshot(
            eyeState: shown, presence: presence, sideView: lateral,
            faceDetected: shown != .absent,
            measurementValid: shown.observed || shown == .resting,
            eyeOpen: shown == .open,
            eyeRatio: result.ratio,
            blinkRate: display.rate,
            rollingValidSeconds: live.validSeconds,
            rollingBlinks: live.blinks,
            noBlinkSeconds: shown.observed && !isPaused && !microbreak.isActive ? cue.elapsed : nil,
            totalBlinks: result.totalBlinks,
            alertLevel: cue.level,
            sessionDuration: max(0, nowUptime - sessionStartUptime),
            recentMinutes: recent,
            microbreakActive: microbreak.isActive,
            microbreakPresenceSeconds: floor(microbreak.presenceSeconds),
            microbreakRemainingSeconds: ceil(microbreak.remainingSeconds),
            sessionEnded: false
        )
    }

    private func cameraStateDidChange(_ state: CameraState) {
        defer { previousCameraState = state }
        if state != .running { diagnosticsRequested = false }
        if state == .running, previousCameraState != .running, readmeDemo == nil {
            beginSession()
            if settingsStore.settings.cameraStartup == .remember && !settingsStore.settings.cameraEnabledOnLaunch {
                _ = updateSettings { $0.cameraEnabledOnLaunch = true }
            }
        } else if state != .running, previousCameraState == .running {
            alerts.cancelAll()
            endSession()
        }
    }

    private func observeSystemLifecycle() {
        let workspaceCenter = NSWorkspace.shared.notificationCenter
        // Sleep, fast user switching and screen lock can overlap. A wake event
        // alone must not resume the camera while the session is still locked.
        func observe(_ center: NotificationCenter, _ begin: Notification.Name, _ end: Notification.Name,
                     _ reason: CameraInterruptions.Reason) {
            center.publisher(for: begin).receive(on: DispatchQueue.main)
                .sink { [weak self] _ in
                    guard let self, self.interruptions.begin(
                        reason, active: self.camera.state == .running, starting: self.camera.state == .starting,
                        settings: self.settingsStore.settings
                    ) else { return }
                    self.alerts.cancelAll()
                    self.camera.suspend()
                }
                .store(in: &cancellables)
            center.publisher(for: end).receive(on: DispatchQueue.main)
                .sink { [weak self] _ in
                    guard let self else { return }
                    if self.interruptions.end(reason, settings: self.settingsStore.settings), !self.cameraFree {
                        self.camera.start(settings: self.settingsStore.settings)
                    } else if !self.interruptions.blocked &&
                                (self.camera.state == .suspended || self.camera.state == .stopping) {
                        self.camera.stop()
                    }
                }
                .store(in: &cancellables)
        }
        observe(workspaceCenter, NSWorkspace.willSleepNotification, NSWorkspace.didWakeNotification, .sleep)
        observe(workspaceCenter, NSWorkspace.sessionDidResignActiveNotification,
                NSWorkspace.sessionDidBecomeActiveNotification, .session)
        observe(DistributedNotificationCenter.default(), Notification.Name("com.apple.screenIsLocked"),
                Notification.Name("com.apple.screenIsUnlocked"), .lock)

        NotificationCenter.default.publisher(for: .NSCalendarDayChanged)
            .merge(with: workspaceCenter.publisher(for: NSWorkspace.didWakeNotification))
            .receive(on: DispatchQueue.main)
            .sink { [weak self] _ in self?.maintainHistory() }
            .store(in: &cancellables)

        NotificationCenter.default.publisher(for: NSApplication.willTerminateNotification)
            .sink { [weak self] _ in self?.shutdown() }
            .store(in: &cancellables)
    }
}
