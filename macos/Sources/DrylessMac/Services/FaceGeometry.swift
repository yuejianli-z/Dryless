import CMediaPipe
import Foundation

struct FaceGeometry {
    struct Eye {
        let open: Double
        let region: EyeRegion
        let points: [CGPoint]
        let pupil: Double?
    }

    let left, right: Eye
    let yaw: Double?
    let landmarks: EyeLandmarks
    let width, height: Int

    init?(_ marks: [DLPoint], _ frame: PixelView) {
        let w = Double(frame.width), h = Double(frame.height)
        func point(_ i: Int, _ margin: Double = 0) -> CGPoint? {
            guard i < marks.count else { return nil }
            let x = Double(marks[i].x), y = Double(marks[i].y)
            guard x >= -margin, y >= -margin, x <= 1+margin, y <= 1+margin else { return nil }
            return CGPoint(x: x*w, y: y*h)
        }
        func offset(_ p: CGPoint, _ a: CGPoint, _ b: CGPoint) -> Double {
            let dx = b.x-a.x, dy = b.y-a.y
            return ((p.x-a.x)*dx + (p.y-a.y)*dy)/(dx*dx+dy*dy) - 0.5
        }
        func eye(_ indices: [Int], _ iris: Int) -> Eye? {
            let p = indices.compactMap { point($0) }
            guard p.count == 6 else { return nil }
            let a = p[0], b = p[3], dx = b.x-a.x, dy = b.y-a.y
            let span = hypot(dx,dy)
            guard span >= 8, abs(dx) >= 0.5*span else { return nil }
            func gap(_ i: Int, _ j: Int) -> Double {
                (dx*(p[j].y-p[i].y)-dy*(p[j].x-p[i].x))/(span*span)
            }
            let u = gap(1,5), v = gap(2,4)
            guard min(u,v) >= -0.06, abs(u-v) <= 0.45 else { return nil }
            var pupil: Double?
            if let c = point(iris), abs(dx*(c.y-a.y)-dy*(c.x-a.x)) <= 0.25*span*span {
                pupil = offset(c,a,b)
            }
            let center = CGPoint(x: (a.x+b.x)/2, y: (a.y+b.y)/2)
            return Eye(open: max(0,(u+v)/2), region: EyeRegion(center: center, span: span), points: p, pupil: pupil)
        }
        guard let l = eye([362,385,387,263,373,380],473), let r = eye([33,160,158,133,153,144],468)
        else { return nil }
        func axis(_ i: Int, _ j: Int) -> (Double,Double)? {
            guard let nose = point(1), let a = point(i,0.25), let b = point(j,0.25) else { return nil }
            let span = hypot(b.x-a.x,b.y-a.y)
            guard span >= 16 else { return nil }
            return (offset(nose,a,b), (Double(marks[j].z)-Double(marks[i].z))*w/span)
        }
        func inside(_ eye: Eye) -> Bool {
            eye.points.allSatisfy { min($0.x,$0.y,w-$0.x,h-$0.y) >= 0.08*eye.region.span }
        }
        if min(l.region.span,r.region.span) >= 0.60*max(l.region.span,r.region.span), inside(l), inside(r),
           let (x,z) = axis(234,454), let (y,d) = axis(10,152), abs(x) < 0.40, abs(z) < 0.65,
           y > -0.22, y < 0.32, abs(d) < 1.25 { yaw = x } else { yaw = nil }
        func normalized(_ eye: Eye) -> [CGPoint] { eye.points.map { CGPoint(x: $0.x/w, y: $0.y/h) } }
        landmarks = EyeLandmarks(left: normalized(l), right: normalized(r))
        left = l
        right = r
        width = frame.width
        height = frame.height
    }

    func clear(_ frame: PixelView) -> Bool {
        let a = left.region.detail(frame), b = right.region.detail(frame)
        return min(a,b) >= max(3,0.12*max(a,b))
    }

    func patches(_ frame: PixelView) -> [[Double]] {
        [left.region,right.region].map { eye in
            let x = max(0,Int(eye.center.x-eye.span*0.55)), y = max(0,Int(eye.center.y-eye.span*0.34))
            let w = min(frame.width-x,Int(eye.span*1.1)), h = min(frame.height-y,Int(eye.span*0.58))
            var gray = [Double]()
            gray.reserveCapacity(128)
            for j in 0..<8 {
                for i in 0..<16 {
                    // Area resampling in integer sixteenths/eighths. Round the
                    // three channels before BGR-to-gray, as in the reference.
                    var b = 0, g = 0, r = 0
                    for row in j*h/8..<((j+1)*h+7)/8 {
                        let dy = min((row+1)*8,(j+1)*h) - max(row*8,j*h)
                        for col in i*w/16..<((i+1)*w+15)/16 {
                            let dx = min((col+1)*16,(i+1)*w) - max(col*16,i*w)
                            let n = dx*dy, start = (row+y)*frame.stride + (col+x)*4
                            b += Int(frame.bytes[start])*n
                            g += Int(frame.bytes[start+1])*n
                            r += Int(frame.bytes[start+2])*n
                        }
                    }
                    func byte(_ sum: Int) -> Int {
                        Int((Double(sum)/Double(w*h)).rounded(.toNearestOrEven))
                    }
                    gray.append(Double((byte(b)*3735 + byte(g)*19235 + byte(r)*9798 + 16384) >> 15))
                }
            }
            return gray
        }
    }
}
