import AppKit
import AVFoundation
import CoreImage
import CoreMedia
import DrylessCore
import Foundation
import OSLog

enum CameraFailure: Error, Equatable {
    case unknownAuthorization
    case inputUnavailable
    case outputUnavailable
    case startTimedOut
    case disconnected
    case system(String)
    case unsupportedResolution(Int, Int)
    case resolutionMismatch(Int, Int, Int, Int)

    func detail(language: AppLanguage) -> String {
        switch (self, language) {
        case (.unsupportedResolution(let w, let h), .zh): return "摄像头不支持 \(w) × \(h)。请选择其他分辨率。"
        case (.unsupportedResolution(let w, let h), .en): return "The camera does not support \(w) × \(h). Choose another resolution."
        case (.resolutionMismatch(let w, let h, let aw, let ah), .zh): return "请求 \(w) × \(h)，摄像头实际输出 \(aw) × \(ah)。采集已停止。"
        case (.resolutionMismatch(let w, let h, let aw, let ah), .en): return "Requested \(w) × \(h), but received \(aw) × \(ah). Capture stopped."
        case (.disconnected, .zh): return "摄像头信号中断。请检查连接后重试。"
        case (.disconnected, .en): return "The camera stopped sending frames. Check the connection and retry."
        case (.unknownAuthorization, .zh): return "无法确认摄像头权限状态。"
        case (.inputUnavailable, .zh): return "无法连接所选摄像头。"
        case (.outputUnavailable, .zh): return "无法读取摄像头画面。"
        case (.startTimedOut, .zh): return "摄像头启动超时。请检查设备是否被其他应用占用。"
        case (.unknownAuthorization, .en): return "The camera authorization state could not be determined."
        case (.inputUnavailable, .en): return "The selected camera could not be connected."
        case (.outputUnavailable, .en): return "The camera video feed could not be read."
        case (.startTimedOut, .en): return "Camera startup timed out. Check whether another app is using the device."
        case (.system(let message), _): return message
        }
    }
}

enum CameraState: Equatable {
    case off
    case starting
    case running
    case stopping
    case suspended
    case denied
    case unavailable
    case failed(CameraFailure)

    var isRunning: Bool { self == .running }

    var canStart: Bool {
        switch self {
        case .off, .suspended, .denied, .unavailable, .failed: return true
        case .starting, .running, .stopping: return false
        }
    }

    func label(language: AppLanguage) -> String {
        switch self {
        case .off: return L10n.text("camera_off", language)
        case .starting: return L10n.text("camera_starting", language)
        case .running: return L10n.text("camera_ready", language)
        case .stopping: return L10n.text("camera_stopping", language)
        case .suspended: return L10n.text("camera_suspended", language)
        case .denied: return L10n.text("camera_denied", language)
        case .unavailable: return L10n.text("camera_missing", language)
        case .failed: return L10n.text("camera_failed", language)
        }
    }

    func failureDetail(language: AppLanguage) -> String? {
        if case .failed(let failure) = self { return failure.detail(language: language) }
        return nil
    }
}

// The video image and its landmarks are one visual update. Only the preview
// observes the video feed, so camera frames do not refresh Stats or Settings.
final class CameraPreviewFeed: ObservableObject {
    struct Frame {
        let image: NSImage
        let landmarks: EyeLandmarks?
    }
    @Published private(set) var frame: Frame? = nil

    func replace(_ image: NSImage?, landmarks: EyeLandmarks?) {
        if frame == nil && image == nil { return }
        frame = image.map { Frame(image: $0, landmarks: landmarks) }
    }
}

#if DRYLESS_CAMERA_FREE
// This target never links the device session, permission requests or capture callbacks.
final class CameraService: ObservableObject {
    @Published private(set) var state: CameraState = .off
    let preview = CameraPreviewFeed()
    let actualResolution: CGSize? = nil
    var onMeasurement: ((FrameObservation, TimeInterval) -> Void)?
    let monitorVisible = false
    func setPreviewOnScreen(_ visible: Bool, window: UUID) {}
    func updateSettings(_ settings: AppSettings) {}
    func start(settings: AppSettings, allowPermissionRequest: Bool = false) {}
    func startReadmeDemo(settings: AppSettings, image: NSImage?) {}
    func restart(settings: AppSettings) {}
    func stop() {}
    func suspend() {}
    func disconnectIfStalled(at now: TimeInterval) -> Bool { false }
}
#else
final class CameraService: NSObject, ObservableObject {
    private static let startTimeout: TimeInterval = 8
    private let captureLogger = Logger(subsystem: "com.yuejianli.dryless.mac", category: "CaptureResolution")

    @Published private(set) var state: CameraState = .off
    let preview = CameraPreviewFeed()
    @Published private(set) var actualResolution: CGSize?

    var onMeasurement: ((FrameObservation, TimeInterval) -> Void)?

    private let sessionQueue = DispatchQueue(label: "dryless.camera.session")
    private let videoQueue = DispatchQueue(label: "dryless.camera.video")
    // Only the serial videoQueue creates and uses this context.
    private lazy var context = CIContext()
    private let previewSlot = DispatchSemaphore(value: 1)
    private var pipeline: (token: Int, analyzer: FrameAnalyzer)?
    var monitorVisible: Bool { stateLock.withLock { previewOnScreen } }

    private func analyzer(_ token: Int) -> FrameAnalyzer {
        if let pipeline, pipeline.token == token { return pipeline.analyzer }
        let next = FrameAnalyzer()
        pipeline = (token,next)
        return next
    }
    private let stateLock = NSLock()

    private var session: AVCaptureSession?
    // Owned by sessionQueue. A delayed teardown must never release a newer stream.
    private var sessionGeneration: Int?
    private var failureObservers: [NSObjectProtocol] = []
    private var lockedDevice: AVCaptureDevice?
    private var generation = 0
    private var acceptingFramesForGeneration: Int?
    private var resolutionPublishedForGeneration: Int?
    private var startingGeneration: Int?
    private var frameCounter = 0
    private var frameClock = CameraFrameClock()
    private var settings = AppSettings.default
    private weak var activeOutput: AVCaptureOutput?
    private var lastPreview: TimeInterval = 0
    private var previewWindows: Set<UUID> = []
    private var previewOnScreen: Bool { !previewWindows.isEmpty }

    @MainActor
    func setPreviewOnScreen(_ visible: Bool, window: UUID) {
        let hidden = stateLock.withLock {
            if visible { previewWindows.insert(window) }
            else { previewWindows.remove(window) }
            return !previewOnScreen
        }
        if hidden { preview.replace(nil, landmarks: nil) }
    }

    func disconnectIfStalled(at now: TimeInterval) -> Bool {
        stop(finalState: .failed(.disconnected), stalledAt: now)
    }


    // Publish intent before returning to the main event loop. A queued lock or
    // user switch must see a pending start even before the first frame arrives.
    @MainActor
    private func prepareStart(settings: AppSettings) -> Int {
        let token = beginGeneration(settings: settings)
        state = .starting
        preview.replace(nil, landmarks: nil)
        actualResolution = nil
        return token
    }

    @MainActor
    func start(settings: AppSettings, allowPermissionRequest: Bool = false) {
        let token = prepareStart(settings: settings)
        switch AVCaptureDevice.authorizationStatus(for: .video) {
        case .authorized:
            configureAndStart(generation: token)
        case .notDetermined:
            guard allowPermissionRequest else {
                publish(state: .off, for: token)
                return
            }
            Task { @MainActor [weak self] in
                guard self?.isCurrent(token) == true else { return }
                let granted = await AVCaptureDevice.requestAccess(for: .video)
                guard let self, self.isCurrent(token) else { return }
                if granted {
                    self.configureAndStart(generation: token)
                } else {
                    self.publish(state: .denied, for: token)
                }
            }
        case .denied, .restricted:
            publish(state: .denied, for: token)
        @unknown default:
            publish(state: .failed(.unknownAuthorization), for: token)
        }
    }

    @MainActor
    func startReadmeDemo(settings: AppSettings, image: NSImage?) {
        _ = prepareStart(settings: settings)
        state = .running
        actualResolution = CGSize(width: 1920, height: 1080)
        preview.replace(image, landmarks: image == nil ? nil : .readmeDemo)
    }

    @MainActor
    func restart(settings: AppSettings) {
        let token = prepareStart(settings: settings)
        configureAndStart(generation: token, replacingSession: true)
    }

    func updateSettings(_ settings: AppSettings) {
        let clearToken: Int? = stateLock.withLock {
            let hide = self.settings.previewVisible && !settings.previewVisible
            self.settings = settings
            return hide ? generation : nil
        }
        if let token = clearToken {
            publishFrame(image: nil, landmarks: nil, for: token)
        }
    }

    func stop() {
        stop(finalState: .off)
    }

    func suspend() {
        stop(finalState: .suspended)
    }

    @discardableResult
    private func stop(finalState: CameraState, onlyStarting: Int? = nil, matching: Int? = nil,
                      stalledAt: TimeInterval? = nil) -> Bool {
        let next = stateLock.withLock { () -> Int? in
            // Recheck the actual capture clock under the same lock that invalidates the session.
            if let stalledAt, acceptingFramesForGeneration == nil || !frameClock.isStalled(at: stalledAt) { return nil }
            if let onlyStarting, generation != onlyStarting || startingGeneration != onlyStarting { return nil }
            if let matching, generation != matching { return nil }
            startingGeneration = nil
            generation += 1
            acceptingFramesForGeneration = nil
            resolutionPublishedForGeneration = nil
            return generation
        }
        guard let token = next else { return false }
        videoQueue.async { [weak self] in
            if let self, self.isCurrent(token) { self.pipeline = nil }
        }
        let markStopping = { [weak self] in
            guard self?.isCurrent(token) == true else { return }
            self?.state = .stopping
            self?.preview.replace(nil, landmarks: nil)
            self?.actualResolution = nil
        }
        if Thread.isMainThread { markStopping() }
        else { DispatchQueue.main.async(execute: markStopping) }

        sessionQueue.async { [weak self] in
            guard let self else { return }
            if let owner = self.sessionGeneration, owner > token { return }
            self.clearFailureObservers()
            let oldSession = self.session
            self.session = nil
            self.sessionGeneration = nil
            if oldSession?.isRunning == true {
                oldSession?.stopRunning()
            }
            self.releaseDeviceConfigurationLock()
            self.publish(state: finalState, for: token)
        }
        return true
    }

    private func beginGeneration(settings: AppSettings) -> Int {
        stateLock.withLock {
            generation += 1
            acceptingFramesForGeneration = nil
            resolutionPublishedForGeneration = nil
            self.settings = settings
            frameCounter = 0
            startingGeneration = nil
            frameClock = CameraFrameClock()
            return generation
        }
    }

    private func configureAndStart(generation token: Int, replacingSession: Bool = false) {
        // A person deciding the permission prompt should not consume the start timeout.
        scheduleStartTimeout(for: token)
        sessionQueue.async { [weak self] in
            guard let self, self.isCurrent(token) else { return }
            if replacingSession || self.session != nil {
                self.sessionGeneration = nil
                self.clearFailureObservers()
                let oldSession = self.session
                self.session = nil
                if oldSession?.isRunning == true { oldSession?.stopRunning() }
                self.releaseDeviceConfigurationLock()
            }
            self.configureAndStartOnSessionQueue(generation: token)
        }
    }

    private func configureAndStartOnSessionQueue(generation token: Int) {
        guard isCurrent(token) else { return }

        let captureSession = AVCaptureSession()
        captureSession.beginConfiguration()
        let requested = settingsSnapshot()

        guard let device = selectCamera(index: requested.cameraIndex) else {
            captureSession.commitConfiguration()
            publish(state: .unavailable, for: token)
            return
        }

        do {
            let input = try AVCaptureDeviceInput(device: device)
            guard captureSession.canAddInput(input) else {
                captureSession.commitConfiguration()
                publish(state: .failed(.inputUnavailable), for: token)
                return
            }
            captureSession.addInput(input)

            let output = AVCaptureVideoDataOutput()
            output.alwaysDiscardsLateVideoFrames = true
            output.videoSettings = [
                kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA
            ]
            output.setSampleBufferDelegate(self, queue: videoQueue)
            guard captureSession.canAddOutput(output) else {
                captureSession.commitConfiguration()
                publish(state: .failed(.outputUnavailable), for: token)
                return
            }
            captureSession.addOutput(output)
            try configureFormat(for: device, width: requested.cameraWidth, height: requested.cameraHeight)
            captureSession.commitConfiguration()

            guard isCurrent(token) else {
                releaseDeviceConfigurationLock()
                return
            }
            session = captureSession
            sessionGeneration = token
            observeFailures(captureSession, device: device, token: token)
            captureSession.startRunning()
            if !captureSession.isRunning {
                stop(finalState: .failed(.inputUnavailable), matching: token)
                return
            }

            guard isCurrent(token) else {
                clearFailureObservers()
                captureSession.stopRunning()
                session = nil
                sessionGeneration = nil
                releaseDeviceConfigurationLock()
                return
            }
            stateLock.withLock {
                if generation == token {
                    activeOutput = output
                    acceptingFramesForGeneration = token
                }
            }
        } catch {
            captureSession.commitConfiguration()
            releaseDeviceConfigurationLock()
            publish(state: .failed((error as? CameraFailure) ?? .system(error.localizedDescription)), for: token)
        }
    }

    private func clearFailureObservers() {
        failureObservers.forEach { NotificationCenter.default.removeObserver($0) }
        failureObservers.removeAll()
    }

    // Observe only the active device/session. A stale notification after a
    // resolution change must never stop its replacement.
    private func observeFailures(_ capture: AVCaptureSession, device: AVCaptureDevice, token: Int) {
        clearFailureObservers()
        let center = NotificationCenter.default
        let failure: @Sendable (Notification) -> Void = { [weak self] _ in
            let denied = AVCaptureDevice.authorizationStatus(for: .video) != .authorized
            self?.stop(finalState: denied ? .denied : .failed(.disconnected), matching: token)
        }
        failureObservers = [
            center.addObserver(forName: AVCaptureSession.runtimeErrorNotification, object: capture, queue: nil, using: failure),
            center.addObserver(forName: AVCaptureDevice.wasDisconnectedNotification, object: device, queue: nil, using: failure)
        ]
    }

    private func scheduleStartTimeout(for token: Int) {
        stateLock.withLock {
            guard generation == token else { return }
            startingGeneration = token
            frameClock = CameraFrameClock(startDeadline: ProcessInfo.processInfo.systemUptime + Self.startTimeout)
        }
        DispatchQueue.global(qos: .utility).asyncAfter(deadline: .now() + Self.startTimeout) { [weak self] in
            guard let self else { return }
            // Only a valid first frame completes startup. An explicit error
            // (permission, format, absent device) must keep its own explanation.
            self.stop(finalState: .failed(.startTimedOut), onlyStarting: token)
        }
    }

    private func selectCamera(index: Int) -> AVCaptureDevice? {
        let discovery = AVCaptureDevice.DiscoverySession(
            deviceTypes: [.builtInWideAngleCamera, .external],
            mediaType: .video,
            position: .unspecified
        )
        let devices = discovery.devices
        guard !devices.isEmpty else { return AVCaptureDevice.default(for: .video) }
        return devices.indices.contains(index) ? devices[index] : devices[0]
    }

    private func configureFormat(for device: AVCaptureDevice, width: Int, height: Int) throws {
        let requested = CMVideoDimensions(width: Int32(width), height: Int32(height))
        let videoFormats = device.formats.filter {
            CMFormatDescriptionGetMediaType($0.formatDescription) == kCMMediaType_Video
        }
        guard let selected = videoFormats.first(where: {
            let size = CMVideoFormatDescriptionGetDimensions($0.formatDescription)
            return size.width == requested.width && size.height == requested.height
        }) else {
            throw CameraFailure.unsupportedResolution(width, height)
        }

        try device.lockForConfiguration()
        device.activeFormat = selected
        lockedDevice = device
    }

    private func settingsSnapshot() -> AppSettings {
        stateLock.withLock { settings }
    }

    private func releaseDeviceConfigurationLock() {
        guard let lockedDevice else { return }
        lockedDevice.unlockForConfiguration()
        self.lockedDevice = nil
    }

    private func isCurrent(_ token: Int) -> Bool {
        stateLock.withLock { generation == token }
    }

    private func frameGeneration() -> Int? {
        stateLock.withLock { acceptingFramesForGeneration }
    }

    private func publish(state: CameraState, for token: Int) {
        guard isCurrent(token) else { return }
        if state != .starting {
            stateLock.withLock {
                if startingGeneration == token { startingGeneration = nil }
            }
        }
        DispatchQueue.main.async { [weak self] in
            guard let self, self.isCurrent(token) else { return }
            self.state = state
        }
    }

    private func publishFrame(image: NSImage?, landmarks: EyeLandmarks?, for token: Int) {
        DispatchQueue.main.async { [weak self] in
            guard let self, self.isCurrent(token) else { return }
            self.preview.replace(image, landmarks: landmarks)
        }
    }

    private func publishResolution(_ size: CGSize?, for token: Int) {
        DispatchQueue.main.async { [weak self] in
            guard let self, self.isCurrent(token) else { return }
            self.actualResolution = size
        }
    }

}

extension CameraService: AVCaptureVideoDataOutputSampleBufferDelegate {
    private func deliver(_ measurement: FrameObservation, at uptime: TimeInterval, token: Int) {
        DispatchQueue.main.async { [weak self] in
            guard let self, self.frameGeneration() == token else { return }
            self.onMeasurement?(measurement, uptime)
        }
    }

    func captureOutput(_ output: AVCaptureOutput, didDrop sampleBuffer: CMSampleBuffer,
                       from connection: AVCaptureConnection) {
        guard let token = frameGeneration(), stateLock.withLock({ activeOutput === output }) else { return }
        let now = ProcessInfo.processInfo.systemUptime
        deliver(analyzer(token).missing(at: now), at: now, token: token)
    }

    func captureOutput(
        _ output: AVCaptureOutput,
        didOutput sampleBuffer: CMSampleBuffer,
        from connection: AVCaptureConnection
    ) {
        let frameUptime = ProcessInfo.processInfo.systemUptime
        guard let token = frameGeneration(), stateLock.withLock({ activeOutput === output }) else { return }
        guard let pixelBuffer = CMSampleBufferGetImageBuffer(sampleBuffer) else {
            deliver(analyzer(token).missing(at: frameUptime), at: frameUptime, token: token)
            return
        }

        let localSettings = settingsSnapshot()
        let (arrival, count) = stateLock.withLock { () -> (CameraFrameClock.Arrival, Int) in
            guard generation == token, acceptingFramesForGeneration == token,
                  activeOutput === output else { return (.ignored, 0) }
            // Time only usable video buffers, even when inference skips a frame.
            let result = frameClock.receivedFrame(at: frameUptime, processingOnCaptureQueue: true)
            if result == .accepted {
                startingGeneration = nil
                frameCounter += 1
            }
            return (result, frameCounter)
        }
        // stop() takes stateLock again. A replacement stream must survive this callback.
        switch arrival {
        case .ignored: return
        case .startupTimeout:
            stop(finalState: .failed(.startTimedOut), onlyStarting: token)
            return
        case .disconnected:
            stop(finalState: .failed(.disconnected), matching: token, stalledAt: frameUptime)
            return
        case .accepted: break
        }
        defer {
            stateLock.withLock {
                if acceptingFramesForGeneration == token {
                    frameClock.finishedProcessing(at: ProcessInfo.processInfo.systemUptime)
                }
            }
        }
        let width = CVPixelBufferGetWidth(pixelBuffer)
        let height = CVPixelBufferGetHeight(pixelBuffer)
        if count == 1 || count % 60 == 0 {
            captureLogger.notice("generation=\(token) frame=\(count) requested=\(localSettings.cameraWidth)x\(localSettings.cameraHeight) actual=\(width)x\(height)")
        }
        guard width == localSettings.cameraWidth, height == localSettings.cameraHeight else {
            captureLogger.error("Resolution mismatch: requested=\(localSettings.cameraWidth)x\(localSettings.cameraHeight) actual=\(width)x\(height)")
            stop(finalState: .failed(.resolutionMismatch(localSettings.cameraWidth, localSettings.cameraHeight, width, height)), matching: token)
            return
        }

        if count == 1 { publish(state: .running, for: token) }
        guard let measurement = analyzer(token).process(pixelBuffer, at: frameUptime, settings: localSettings,
                                                        visible: monitorVisible && localSettings.previewVisible)
        else { return }
        guard frameGeneration() == token, isCurrent(token) else { return }
        deliver(measurement, at: frameUptime, token: token)
        let draw = localSettings.previewVisible && stateLock.withLock { previewOnScreen } &&
            (count == 1 || frameUptime - lastPreview >= 0.06)
        if draw { lastPreview = frameUptime }
        publishPreview(
            pixelBuffer: pixelBuffer,
            landmarks: measurement.landmarks,
            generation: token,
            visible: draw
        )
        let shouldPublishResolution = stateLock.withLock { () -> Bool in
            guard acceptingFramesForGeneration == token, resolutionPublishedForGeneration != token else { return false }
            resolutionPublishedForGeneration = token
            return true
        }
        if shouldPublishResolution {
            publishResolution(
                CGSize(width: CVPixelBufferGetWidth(pixelBuffer), height: CVPixelBufferGetHeight(pixelBuffer)),
                for: token
            )
        }
    }

    private func publishPreview(
        pixelBuffer: CVPixelBuffer,
        landmarks: EyeLandmarks?,
        generation token: Int,
        visible: Bool
    ) {
        // Skip only display work if the main thread has not consumed the last frame.
        // The detection result was already delivered above, even with preview hidden.
        guard visible, previewSlot.wait(timeout: .now()) == .success else { return }
        let ciImage = CIImage(cvPixelBuffer: pixelBuffer)
        guard let cgImage = context.createCGImage(ciImage, from: ciImage.extent) else {
            previewSlot.signal()
            return
        }
        DispatchQueue.main.async { [weak self, slot = previewSlot] in
            defer { slot.signal() }
            guard let self, self.isCurrent(token), self.settingsSnapshot().previewVisible, self.stateLock.withLock({ self.previewOnScreen }) else { return }
            let image = NSImage(cgImage: cgImage, size: NSSize(width: cgImage.width, height: cgImage.height))
            self.preview.replace(image, landmarks: landmarks)
        }
    }
}

private extension NSLock {
    func withLock<T>(_ action: () -> T) -> T {
        lock()
        defer { unlock() }
        return action()
    }
}
#endif
