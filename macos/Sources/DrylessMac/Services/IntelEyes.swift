import Accelerate
import CryptoKit
import DrylessCore
import Foundation

enum ModelAsset: String, CaseIterable {
    case face = "face_landmarker.task"
    case eyes = "open-closed-eye.onnx"
    case person = "selfie_segmenter_landscape.tflite"

    var digest: String {
        switch self {
        case .face: return "64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff"
        case .eyes: return "4daa100034482525a26c9afb9297c16580a531189e66e3d2b2ac7d32becfd593"
        case .person: return "490e9ea734313e0de10fa0cd9e3c6133e36ea4db2b7a49bde9ef019f72796b8e"
        }
    }

    func verifiedURL() -> URL? {
        guard let url = AppResources.bundle.url(forResource: rawValue, withExtension: nil, subdirectory: "Models"),
              let bytes = try? Data(contentsOf: url, options: .mappedIfSafe),
              SHA256.hash(data: bytes).map({ String(format: "%02x", $0) }).joined() == digest else { return nil }
        return url
    }
}

/// A row-strided camera view, valid only during the caller's read lock.
struct PixelView {
    let bytes: UnsafePointer<UInt8>
    let width: Int
    let height: Int
    let stride: Int

    func gray(_ x: Int, _ y: Int) -> Double {
        let i = y * stride + x * 4
        let gray = Int(bytes[i])*3735 + Int(bytes[i+1])*19235 + Int(bytes[i+2])*9798
        return Double((gray+16384) >> 15)
    }
}

struct EyeRegion {
    let center: CGPoint
    let span: Double

    func detail(_ frame: PixelView) -> Double {
        let x = Int(center.x.rounded(.toNearestOrEven)), y = Int(center.y.rounded(.toNearestOrEven))
        let rx = max(2, Int((span * 0.25).rounded(.toNearestOrEven)))
        let ry = max(2, Int((span * 0.16).rounded(.toNearestOrEven)))
        let xs = max(0,x-rx)..<min(frame.width,x+rx)
        let ys = max(0,y-ry)..<min(frame.height,y+ry)
        var total = 0.0, squares = 0.0
        for y in ys {
            for x in xs {
                let value = frame.gray(x,y)
                total += value
                squares += value * value
            }
        }
        let n = Double(max(1, xs.count * ys.count))
        return sqrt(max(0, squares / n - pow(total / n, 2)))
    }
}

/// Intel open-closed-eye-0001, exact four-convolution graph from the pinned ONNX.
/// All offsets refer to little-endian raw_data fields of this SHA-256 only.
struct IntelEyes {
    private struct Layer {
        let input, output, k: Int
        let kernel, bias: [Float]

        init(_ model: Data, _ input: Int, _ output: Int, _ k: Int, _ offset: Int, _ biasOffset: Int?) {
            self.input = input
            self.output = output
            self.k = k
            func floats(_ at: Int, _ count: Int) -> [Float] {
                model.withUnsafeBytes { raw in
                    (0..<count).map { raw.loadUnaligned(fromByteOffset: at + $0 * 4, as: Float.self) }
                }
            }
            kernel = floats(offset, input * output * k * k)
            bias = biasOffset.map { floats($0, output) } ?? Array(repeating: 0, count: output)
        }

        func forward(_ x: [Float], size: Int, pool: Int = 1, relu: Bool = false) -> [Float] {
            let n = size - k + 1, w = n / pool, s = input * k * k, l = n * n
            var matrix = [Float](repeating: 0, count: s * l)
            for c in 0..<input {
                for y in 0..<k {
                    for z in 0..<k {
                        let b = ((c*k+y)*k+z)*l, a = (c*size+y)*size+z
                        for i in 0..<n {
                            for j in 0..<n { matrix[b+i*n+j] = x[a+i*size+j] }
                        }
                    }
                }
            }
            var logits = [Float](repeating: 0, count: output*l)
            vDSP_mmul(kernel, 1, matrix, 1, &logits, 1, vDSP_Length(output), vDSP_Length(l), vDSP_Length(s))
            var result = [Float](repeating: 0, count: output*w*w)
            for c in 0..<output {
                for i in 0..<w {
                    for j in 0..<w {
                        var best: Float = relu ? 0 : -.infinity
                        for y in 0..<pool {
                            for z in 0..<pool {
                                best = max(best, logits[c*l+(i*pool+y)*n+j*pool+z] + bias[c])
                            }
                        }
                        result[(c*w+i)*w+j] = best
                    }
                }
            }
            return result
        }
    }

    private let first, second, third, last: Layer
    init?() {
        guard let url = ModelAsset.eyes.verifiedURL(), let raw = try? Data(contentsOf: url), raw.count == 46164 else { return nil }
        first = Layer(raw, 3, 10, 3, 1001, 931)
        second = Layer(raw, 10, 20, 3, 2211, 2101)
        third = Layer(raw, 20, 50, 3, 9665, 9433)
        last = Layer(raw, 50, 2, 1, 45695, nil)
    }

    func score(_ input: [Float]) -> Float {
        let a = first.forward(input, size: 32, pool: 2, relu: true)
        let b = second.forward(a, size: 15, pool: 2, relu: true)
        let c = third.forward(b, size: 6)
        let d = last.forward(c, size: 4, pool: 4)
        return 1 / (1 + exp(d[0] - d[1]))
    }

    // OpenCV warpAffine with inverse mapping, INTER_LINEAR's 5-bit fractional
    // grid and byte rounding before BGR -> CHW normalization.
    private func crop(_ eye: EyeRegion, _ frame: PixelView, _ co: Double, _ sn: Double) -> [Float]? {
        let scale = eye.span * 1.8 / 32
        let u = scale * co, v = scale * sn, reach = 15.5 * (abs(u) + abs(v))
        guard eye.span >= 8, eye.center.x >= reach, eye.center.y >= reach,
              eye.center.x + reach <= Double(frame.width-1), eye.center.y + reach <= Double(frame.height-1)
        else { return nil }
        let tx = Double(Float(eye.center.x - 15.5*(u-v))), ty = Double(Float(eye.center.y - 15.5*(u+v)))
        let ux = Double(Float(u)), vy = Double(Float(v))
        func fixed(_ n: Double) -> Int { Int((n * 1024).rounded(.toNearestOrEven)) }
        var input = [Float](repeating: 0, count: 3072)
        for y in 0..<32 {
            let rowX = fixed(tx - Double(y)*vy) + 16, rowY = fixed(ty + Double(y)*ux) + 16
            for x in 0..<32 {
                let xx = (rowX + fixed(Double(x)*ux)) >> 5, yy = (rowY + fixed(Double(x)*vy)) >> 5
                let i = xx >> 5, j = yy >> 5, dx = xx & 31, dy = yy & 31
                guard i >= 0, j >= 0, i < frame.width, j < frame.height else { return nil }
                let p = j * frame.stride + i * 4
                let next = i + 1 < frame.width ? 4 : 0, below = j + 1 < frame.height ? frame.stride : 0
                for channel in 0..<3 {
                    let a = p + channel, b = a + below
                    let top = Int(frame.bytes[a]) * (32-dx) + Int(frame.bytes[a+next]) * dx
                    let bottom = Int(frame.bytes[b]) * (32-dx) + Int(frame.bytes[b+next]) * dx
                    let value = (top * (32-dy) + bottom * dy + 512) >> 10
                    input[channel*1024 + y*32 + x] = Float(value-127) * (Float(1)/255)
                }
            }
        }
        return input
    }

    func predict(_ frame: PixelView, _ left: EyeRegion, _ right: EyeRegion) -> EyeScores? {
        let dx = left.center.x - right.center.x, dy = left.center.y - right.center.y
        let distance = hypot(dx, dy)
        guard distance > max(left.span, right.span), distance.isFinite else { return nil }
        let direction = dx < 0 ? -distance : distance
        guard let l = crop(left, frame, dx/direction, dy/direction),
              let r = crop(right, frame, dx/direction, dy/direction) else { return nil }
        let pair = EyeScores(left: Double(score(l)), right: Double(score(r)))
        return pair.valid ? pair : nil
    }
}
