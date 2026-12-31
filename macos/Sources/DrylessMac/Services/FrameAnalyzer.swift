import CMediaPipe
import CoreVideo
import DrylessCore
import Foundation

enum EyeQuality: String { case noFace, landmarks, pose, contrast, crop, unavailable, ok, vision, dropped }

struct FrameObservation {
    let eyes: EyeMeasurement
    let result: BlinkDetectionResult
    let landmarks: EyeLandmarks?
    let quality: EyeQuality
    let sampleHz, meshHz: Double?
    let reused: Bool
}

/// One per capture generation, confined to the serial capture queue.
/// Offline replay uses the same pixel path, sampling and clock as the camera.
final class FrameAnalyzer {
    private let tracker: OpaquePointer?
    private let person = ModelAsset.person.verifiedURL()
    let classifier = IntelEyes()
    private lazy var fallback = VisionBlinkDetector()
    private var engine = BlinkDetectionEngine()
    private var sampling = SamplingPolicy()
    private var meshRate = SampleRate()
    private var side = SideView()
    private var presence = PresenceTracker()
    private var lastProbe: Double?
    private var retryAfter = -Double.infinity
    private var frame = 0
    private var lastMS: Int64 = -1
    private var marks = [DLPoint](repeating: DLPoint(), count: 478)
    private var reference: (geometry: FaceGeometry, patches: [[Double]], stamp: Double?)?
    private(set) var meshCount = 0
    private(set) var reuseCount = 0
    private(set) var scoreCount = 0

    private func predict(_ image: PixelView, _ geometry: FaceGeometry) -> EyeScores? {
        guard let classifier else { return nil }
        scoreCount += 1
        return classifier.predict(image,geometry.left.region,geometry.right.region)
    }
    private(set) var personCount = 0

    init() {
        if let lib = Bundle.main.privateFrameworksURL?.appendingPathComponent("libmediapipe.dylib"),
           let model = ModelAsset.face.verifiedURL() {
            tracker = DLCreate(lib.path, model.path)
        } else { tracker = nil }
    }

    deinit { if let tracker { DLClose(tracker) } }

    func missing(at now: Double) -> FrameObservation {
        reference = nil
        side = SideView()
        presence = PresenceTracker()
        sampling = SamplingPolicy()
        meshRate = SampleRate()
        let eyes = EyeMeasurement(faceDetected: false, leftOpenness: 0, rightOpenness: 0)
        let result = engine.process(eyes, at: Date(timeIntervalSinceReferenceDate: now))
        return FrameObservation(eyes: eyes, result: result, landmarks: nil, quality: .dropped,
                                sampleHz: nil, meshHz: nil, reused: false)
    }

    private func vote(_ image: PixelView, _ now: Double) -> Bool? {
        guard let tracker, let person, now >= retryAfter else { return nil }
        personCount += 1
        lastProbe = now
        switch DLPerson(tracker, person.path, image.bytes, Int32(image.width), Int32(image.height), Int32(image.stride)) {
        case 1: return true
        case 2: return false
        case -1: retryAfter = now + 30; DLUnloadPerson(tracker); return nil
        default: return nil
        }
    }

    func process(_ buffer: CVPixelBuffer, at now: Double, settings: AppSettings, visible: Bool,
                 force: Bool = false, simulateNoFace: Bool = false) -> FrameObservation? {
        engine.updateSettings(settings)
        frame += 1
        guard CVPixelBufferGetPixelFormatType(buffer) == kCVPixelFormatType_32BGRA,
              CVPixelBufferLockBaseAddress(buffer,.readOnly) == kCVReturnSuccess else { return missing(at: now) }
        defer { CVPixelBufferUnlockBaseAddress(buffer,.readOnly) }
        guard let bytes = CVPixelBufferGetBaseAddress(buffer) else { return missing(at: now) }
        let image = PixelView(bytes: bytes.assumingMemoryBound(to: UInt8.self),
                              width: CVPixelBufferGetWidth(buffer), height: CVPixelBufferGetHeight(buffer),
                              stride: CVPixelBufferGetBytesPerRow(buffer))
        if let g = reference?.geometry, g.width != image.width || g.height != image.height { reference = nil }
        var motion = false
        if let ref = reference {
            let threshold = ref.stamp == nil ? 10.0 : 6.0
            for (a,b) in zip(ref.patches,ref.geometry.patches(image)) {
                var total = 0.0
                for i in a.indices { total += abs(a[i] - b[i]) }
                if total >= Double(a.count)*threshold { motion = true; break }
            }
        }
        guard force || sampling.shouldDetect(at: now, frame: frame, interval: settings.processEveryNFrames,
              visible: visible, fast: engine.needsFastSample, motion: motion, thumbnail: image.thumbnail)
        else { return nil }
        var eyes = EyeMeasurement(faceDetected: false, leftOpenness: 0, rightOpenness: 0)
        var quality = EyeQuality.noFace
        var geometry: FaceGeometry?
        var reused = false
        var points: EyeLandmarks?
        var scores: EyeScores?
        if let tracker {
            if let lastProbe, now-lastProbe >= 45 { DLUnloadPerson(tracker); self.lastProbe = nil }
            if let ref = reference, let stamp = ref.stamp, !engine.needsFastSample, !motion,
               now > stamp, now-stamp < 0.12, !simulateNoFace, ref.geometry.clear(image),
               let fresh = predict(image,ref.geometry),
               fresh.lower >= 0.70 {
                geometry = ref.geometry
                scores = fresh
                reused = true
                reuseCount += 1
            } else {
                reference = nil
                lastMS = max(lastMS+1, Int64(now*1000))
                let count = DLFind(tracker, image.bytes, Int32(image.width), Int32(image.height),
                                   Int32(image.stride), lastMS, &marks, 478)
                guard count >= 0 else { return missing(at: now) }
                meshCount += 1
                meshRate.add(now)
                if count > 0 && !simulateNoFace {
                    quality = .landmarks
                    if count == 478 { geometry = FaceGeometry(marks,image) }
                }
            }
            let hasFace = geometry != nil || quality == .landmarks
            let vote = presence.sample(at: now, face: hasFace) { self.vote(image,now) }
            eyes = EyeMeasurement(faceDetected: hasFace, leftOpenness: 0, rightOpenness: 0,
                                  eyesTracked: false, presence: vote)
            if let g = geometry {
                eyes.leftOpenness = g.left.open
                eyes.rightOpenness = g.right.open
                if g.yaw == nil { quality = .pose }
                else if !g.clear(image) { quality = .contrast }
                else {
                    eyes.scores = scores ?? predict(image,g)
                    quality = eyes.scores != nil ? .ok : (classifier == nil ? .unavailable : .crop)
                    eyes.eyesTracked = quality != .crop
                    if eyes.eyesTracked { points = g.landmarks }
                }
            }
        } else {
            let observation = fallback.measure(pixelBuffer: buffer, at: now, generation: 0)
            eyes = observation.eyeMeasurement
            points = observation.landmarks
            quality = .vision
        }
        sampling.observed(at: now, face: eyes.faceDetected, visible: visible, thumbnail: image.thumbnail)
        let result = engine.process(eyes, at: Date(timeIntervalSinceReferenceDate: now))
        if let g = geometry, let yaw = g.yaw, result.eyeOpen {
            eyes.sideView = side.sample(at: now, yaw: yaw*0.32/0.18, leftPupil: g.left.pupil, rightPupil: g.right.pupil)
        } else { side = SideView() }
        let anchor = result.eyeOpen && !engine.needsFastSample && (eyes.scores?.lower ?? 0) >= 0.70
        if !anchor { reference = nil }
        if !reused, let g = geometry, eyes.eyesTracked, !engine.needsFastSample,
           result.measurementValid || result.state == .calibrating, settings.processEveryNFrames > 1 || anchor {
            reference = (g,g.patches(image),anchor ? now : nil)
        }
        return FrameObservation(eyes: eyes, result: result, landmarks: points, quality: quality,
                                sampleHz: sampling.rate.hertz, meshHz: meshRate.hertz, reused: reused)
    }
}

private extension PixelView {
    func thumbnail() -> [Double] {
        var grid = [Double](repeating: 0, count: 40*32)
        for y in 0..<32 {
            let v = max(0,Double(2*y+1)*Double(height)/64-0.5)
            let j = Int(v), next = min(height-1,j+1), fy = v-Double(j)
            for x in 0..<40 {
                let u = max(0,Double(2*x+1)*Double(width)/80-0.5)
                let i = Int(u), right = min(width-1,i+1), fx = u-Double(i)
                let a = gray(i,j)*(1-fx)+gray(right,j)*fx
                let b = gray(i,next)*(1-fx)+gray(right,next)*fx
                grid[y*40+x] = (a*(1-fy)+b*fy).rounded()
            }
        }
        for step in [1,40] {
            let source = grid
            for i in grid.indices {
                let k = step == 1 ? i%40 : i/40, end = step == 1 ? 39 : 31
                var total = 0.0
                for offset in -3...3 {
                    let j = abs(k+offset)
                    total += source[i + (min(j,2*end-j)-k)*step]
                }
                grid[i] = total/7
            }
        }
        return grid
    }
}
