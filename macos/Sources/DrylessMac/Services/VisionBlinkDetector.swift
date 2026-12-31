import AVFoundation
import CoreVideo
import DrylessCore
import ImageIO
import Vision

struct EyeLandmarks: Equatable {
    let left: [CGPoint]
    let right: [CGPoint]

    static let readmeDemo = EyeLandmarks(
        left: [
            CGPoint(x: 0.3655, y: 0.3846), CGPoint(x: 0.3806, y: 0.3686),
            CGPoint(x: 0.4033, y: 0.3730), CGPoint(x: 0.4168, y: 0.3930),
            CGPoint(x: 0.4011, y: 0.3933), CGPoint(x: 0.3802, y: 0.3931)
        ],
        right: [
            CGPoint(x: 0.5331, y: 0.3905), CGPoint(x: 0.5189, y: 0.3730),
            CGPoint(x: 0.4970, y: 0.3761), CGPoint(x: 0.4841, y: 0.3959),
            CGPoint(x: 0.4990, y: 0.3973), CGPoint(x: 0.5191, y: 0.3983)
        ]
    )
}

struct VisionMeasurement {
    let eyeMeasurement: EyeMeasurement
    let landmarks: EyeLandmarks?
}

final class VisionBlinkDetector {
    private let request = VNDetectFaceLandmarksRequest()

    private var presence = PresenceTracker()
    private var side = SideView()
    private var generation: Int?

    func measure(pixelBuffer: CVPixelBuffer, at now: TimeInterval, generation token: Int) -> VisionMeasurement {
        if generation != token {
            generation = token
            presence = PresenceTracker()
            side = SideView()
        }
        let handler = VNImageRequestHandler(cvPixelBuffer: pixelBuffer, orientation: .up, options: [:])
        do {
            try handler.perform([request])
        } catch {
            side = SideView()
            presence = PresenceTracker()
            return unavailable(face: false)
        }
        guard let face = request.results?.first as? VNFaceObservation else {
            side = SideView()
            let vote = presence.sample(at: now, face: false) {
                let people = VNDetectHumanRectanglesRequest()
                people.upperBodyOnly = true
                do {
                    try handler.perform([people])
                    guard let observations = people.results else { return nil }
                    if observations.isEmpty { return false }
                    return observations.contains { $0.confidence >= 0.6 } ? true : nil
                } catch { return nil }
            }
            return unavailable(face: false, presence: vote)
        }
        _ = presence.sample(at: now, face: true) { nil }
        let size = CGSize(width: CVPixelBufferGetWidth(pixelBuffer), height: CVPixelBufferGetHeight(pixelBuffer))
        let yaw = face.yaw?.doubleValue ?? 0
        guard let marks = face.landmarks,
              let left = Eye(marks.leftEye, pupil: marks.leftPupil, box: face.boundingBox, size: size),
              let right = Eye(marks.rightEye, pupil: marks.rightPupil, box: face.boundingBox, size: size),
              EyeVisibility.reliable(leftWidth: left.width, rightWidth: right.width,
                                     leftDetail: left.detail(pixelBuffer), rightDetail: right.detail(pixelBuffer),
                                     yaw: yaw) else {
            side = SideView()
            return unavailable(face: true)
        }
        let lateral = side.sample(at: now, yaw: yaw, leftPupil: left.offset, rightPupil: right.offset)
        return VisionMeasurement(
            eyeMeasurement: EyeMeasurement(faceDetected: true, leftOpenness: left.openness,
                                           rightOpenness: right.openness, sideView: lateral),
            landmarks: EyeLandmarks(left: left.points, right: right.points))
    }

    private func unavailable(face: Bool, presence: Presence = .checking) -> VisionMeasurement {
        VisionMeasurement(eyeMeasurement: EyeMeasurement(faceDetected: face, leftOpenness: 0,
                          rightOpenness: 0, eyesTracked: false, presence: presence), landmarks: nil)
    }

    private struct Eye {
        let points: [CGPoint]
        let width: Double
        let center: CGPoint
        let openness: Double
        let offset: Double?

        init?(_ region: VNFaceLandmarkRegion2D?, pupil: VNFaceLandmarkRegion2D?,
              box: CGRect, size: CGSize) {
            guard let contour = region?.normalizedPoints, contour.count >= 4 else { return nil }
            func imagePoint(_ p: CGPoint) -> CGPoint {
                CGPoint(x: box.minX + box.width * p.x, y: 1 - box.minY - box.height * p.y)
            }
            func pixel(_ p: CGPoint) -> CGPoint { CGPoint(x: p.x * size.width, y: p.y * size.height) }
            let normalized = contour.map(imagePoint)
            guard normalized.allSatisfy({ (0...1).contains($0.x) && (0...1).contains($0.y) }) else { return nil }
            points = normalized
            let pixels = normalized.map(pixel)
            guard let a = pixels.min(by: { $0.x < $1.x }), let b = pixels.max(by: { $0.x < $1.x }) else { return nil }
            // Project onto the corner axis in pixels. Vision contour point counts vary by revision.
            let dx = b.x - a.x, dy = b.y - a.y
            let span = hypot(dx, dy)
            guard span >= 8, dx > span * 0.5 else { return nil }
            width = span
            center = CGPoint(x: (a.x + b.x) / 2, y: (a.y + b.y) / 2)
            let heights = pixels.map { (dx * ($0.y - a.y) - dy * ($0.x - a.x)) / (span * span) }
            openness = (heights.max() ?? 0) - (heights.min() ?? 0)
            if let pupil = pupil?.normalizedPoints.first {
                let p = pixel(imagePoint(pupil))
                offset = ((p.x - center.x) * dx + (p.y - center.y) * dy) / (span * span)
            } else { offset = nil }
        }

        // Verify local contrast separately from the inferred contour, even on a closed lid.
        func detail(_ buffer: CVPixelBuffer) -> Double {
            let x = Int(center.x), y = Int(center.y)
            let rx = max(2, Int(width * 0.25)), ry = max(2, Int(width * 0.16))
            guard x >= rx, y >= ry, x + rx <= CVPixelBufferGetWidth(buffer),
                  y + ry <= CVPixelBufferGetHeight(buffer),
                  CVPixelBufferGetPixelFormatType(buffer) == kCVPixelFormatType_32BGRA,
                  CVPixelBufferLockBaseAddress(buffer, .readOnly) == kCVReturnSuccess else { return 0 }
            defer { CVPixelBufferUnlockBaseAddress(buffer, .readOnly) }
            guard let base = CVPixelBufferGetBaseAddress(buffer) else { return 0 }
            let stride = CVPixelBufferGetBytesPerRow(buffer)
            var sum = 0.0, squares = 0.0
            for row in (y - ry)..<(y + ry) {
                let bytes = base.advanced(by: stride * row).assumingMemoryBound(to: UInt8.self)
                for column in (x - rx)..<(x + rx) {
                    let i = column * 4
                    let value = 0.114 * Double(bytes[i]) + 0.587 * Double(bytes[i + 1]) + 0.299 * Double(bytes[i + 2])
                    sum += value
                    squares += value * value
                }
            }
            let count = Double(4 * rx * ry)
            return sqrt(max(0, squares / count - (sum / count) * (sum / count)))
        }
    }
}
