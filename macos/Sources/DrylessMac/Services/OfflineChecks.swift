import CoreImage
import DrylessCore
import Foundation

/// Explicit opt-in only. Exit before constructing the regular app controller.
/// No saved profile, camera, network, alerts or retained frame images.
enum OfflineChecks {
    private enum Failure: Error { case invalidInput, models, inference, presence, numerical }

    static func runIfRequested() -> Int32? {
        let args = CommandLine.arguments
        guard args.count > 1 else { return nil }
        do {
            switch args[1] {
            case "--model-check":
                guard args.count == 3 || args.count == 4 else { throw Failure.invalidInput }
                try verify(args[2], reference: args.count == 4 ? args[3] : nil)
            case "--replay-bgra":
                guard args.count == 3, let ratio = Double(args[2]), ratio > 0 && ratio < 1 else {
                    throw Failure.invalidInput
                }
                try replay(ratio)
            default: return nil
            }
            return 0
        } catch {
            fputs("Dryless offline check failed \(error)\n",stderr)
            return 1
        }
    }

    private static func buffer(_ w: Int, _ h: Int) throws -> CVPixelBuffer {
        var result: CVPixelBuffer?
        guard (1...8192).contains(w), (1...8192).contains(h), w*h <= 33554432,
              CVPixelBufferCreate(nil,w,h,kCVPixelFormatType_32BGRA,nil,&result) == 0, let result
        else { throw Failure.invalidInput }
        return result
    }

    private static func verify(_ path: String, reference: String?) throws {
        for model in ModelAsset.allCases {
            guard model.verifiedURL() != nil else { throw Failure.models }
            print("SHA-256 OK",model.rawValue,model.digest)
        }
        guard let image = CIImage(contentsOf: URL(fileURLWithPath: path)) else { throw Failure.invalidInput }
        let w = Int(image.extent.width), h = Int(image.extent.height)
        let portrait = try buffer(w,h), dark = try buffer(w,h)
        let context = CIContext(options: [.useSoftwareRenderer:true])
        context.render(image,to: portrait)
        context.render(CIImage(color:.black).cropped(to:image.extent),to: dark)
        let pipeline = FrameAnalyzer()
        var settings = AppSettings.default
        settings.processEveryNFrames = 1
        func sample(_ pixel: CVPixelBuffer, _ i: Int, noFace: Bool = false) throws -> FrameObservation {
            guard let result = pipeline.process(pixel,at: Double(i)/20,settings: settings,visible: true,
                                                force: true,simulateNoFace: noFace)
            else { throw Failure.inference }
            return result
        }
        var last = try sample(portrait,0)
        for i in 1..<20 { last = try sample(portrait,i) }
        print("Portrait",last.quality,last.result.state,"scores",last.eyes.scores as Any,
              "blinks",last.result.totalBlinks,"mesh",pipeline.meshCount,"reuse",pipeline.reuseCount,
              "score pairs",pipeline.scoreCount,"sampleHz",last.sampleHz as Any)
        guard last.quality == .ok, last.result.eyeOpen, last.result.totalBlinks == 0,
              (last.eyes.scores?.lower ?? 0) > 0.70, pipeline.reuseCount > 0, pipeline.personCount == 0,
              pipeline.scoreCount == 20, last.sampleHz == 20, let classifier = pipeline.classifier else { throw Failure.inference }
        for i in 20...40 {
            last = try sample(portrait,i,noFace:true)
            guard last.result.state == .absent, !last.reused,
                  i >= 28 || pipeline.personCount == 0 else { throw Failure.presence }
        }
        print("Masked face, portrait",last.eyes.presence,"probes",pipeline.personCount)
        guard last.eyes.presence == .person else { throw Failure.presence }
        _ = pipeline.missing(at:2.05)
        for i in 42...66 { last = try sample(dark,i) }
        print("Black",last.result.state,last.eyes.presence,"probes",pipeline.personCount)
        guard last.eyes.presence == .away, last.eyes.scores == nil, last.result.totalBlinks == 0 else {
            throw Failure.presence
        }
        var idle = 0
        for i in 67...106 {
            if pipeline.process(dark, at: Double(i)/20, settings: settings, visible: false) != nil { idle += 1 }
        }
        guard idle < 20, let wake = pipeline.process(portrait, at: 5.35, settings: settings, visible: false),
              !wake.reused, wake.eyes.faceDetected else { throw Failure.inference }
        print("Hidden black frames",idle,"/ 40 analyzed, resumed on return")
        if let reference {
            func floats(_ name: String) throws -> [Float] {
                let url = URL(fileURLWithPath:reference).appendingPathComponent(name)
                return try Data(contentsOf:url).withUnsafeBytes { Array($0.bindMemory(to:Float.self)) }
            }
            let input = try floats("synthetic.bin"), expected = try floats("reference.bin")
            guard expected.count == 256, input.count == 3072*expected.count else { throw Failure.invalidInput }
            var error: Float = 0
            var mismatches = 0
            for i in expected.indices {
                let score = classifier.score(Array(input[i*3072..<(i+1)*3072]))
                guard score.isFinite else { throw Failure.numerical }
                error = max(error,abs(score-expected[i]))
                for threshold: Float in [0.10,0.35,0.70,0.85] {
                    if (score >= threshold) != (expected[i] >= threshold) { mismatches += 1 }
                }
            }
            print("256 crops maxAbs",error,"threshold differences",mismatches,"/ 1024")
            guard error <= 1e-5, mismatches == 0 else { throw Failure.numerical }
        }
        print("PASS packaged three-model pipeline")
    }

    // The QA driver supplies a little-endian <IId header followed by packed BGRA.
    // Use the same AVI decoder as the Windows benchmark to isolate model differences.
    private static func replay(_ ratio: Double) throws {
        let pipeline = FrameAnalyzer()
        var settings = AppSettings.default
        settings.blinkRatioThreshold = ratio
        settings.processEveryNFrames = 1
        var previous = -Double.infinity
        while true {
            var w: UInt32 = 0, h: UInt32 = 0, stamp: Double = 0
            let size = fread(&w,1,4,stdin)
            if size == 0 && feof(stdin) != 0 { return }
            guard size == 4, fread(&h,1,4,stdin) == 4, fread(&stamp,1,8,stdin) == 8,
                  stamp > previous, stamp.isFinite, abs(stamp) < 1e10 else { throw Failure.invalidInput }
            previous = stamp
            let pixels = try buffer(Int(w),Int(h))
            try fill(pixels)
            let start = ProcessInfo.processInfo.systemUptime
            let cpu = clock()
            guard let sample = pipeline.process(pixels,at: stamp,settings: settings,visible:true,force:true),
                  sample.quality != .vision && sample.quality != .unavailable && sample.quality != .dropped
            else { throw Failure.inference }
            let nanos = Double(clock()-cpu)*1e9/Double(CLOCKS_PER_SEC)
            let ms = (ProcessInfo.processInfo.systemUptime-start)*1000
            print(sample.result.state,sample.result.blinked ? 1 : 0,sample.reused ? 0 : 1,ms,Int(nanos),
                  sample.quality.rawValue,sample.eyes.scores?.left ?? -1,sample.eyes.scores?.right ?? -1)
            fflush(stdout)
        }
    }

    private static func fill(_ pixels: CVPixelBuffer) throws {
        guard CVPixelBufferLockBaseAddress(pixels,[]) == 0 else { throw Failure.invalidInput }
        defer { CVPixelBufferUnlockBaseAddress(pixels,[]) }
        guard let bytes = CVPixelBufferGetBaseAddress(pixels) else { throw Failure.invalidInput }
        let n = CVPixelBufferGetWidth(pixels)*4
        for i in 0..<CVPixelBufferGetHeight(pixels) {
            guard fread(bytes+i*CVPixelBufferGetBytesPerRow(pixels),1,n,stdin) == n else { throw Failure.invalidInput }
        }
    }
}
