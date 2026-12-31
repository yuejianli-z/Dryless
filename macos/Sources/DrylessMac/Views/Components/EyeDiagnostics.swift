import DrylessCore
import SwiftUI

struct EyeDiagnostics: View {
    let frame: FrameObservation?
    let language: AppLanguage

    private func t(_ zh: String, _ en: String) -> String { language == .zh ? zh : en }

    private var quality: String {
        switch frame?.quality {
        case .ok: return t("眼区清晰","Eyes clear")
        case .contrast: return t("眼区对比不足","Low contrast")
        case .crop: return t("眼区不完整","Partial eye area")
        case .pose: return t("角度过大","Steep angle")
        case .landmarks: return t("眼部定位不足","Eye points missing")
        case .unavailable: return t("仅几何判断","Geometry only")
        case .vision: return t("Vision 后备","Vision fallback")
        case .noFace: return t("未定位到人脸","No face")
        case .dropped: return t("丢帧","Dropped frame")
        case nil: return "—"
        }
    }

    private var decision: String {
        guard let frame else { return "—" }
        switch frame.result.state {
        case .absent:
            switch frame.eyes.presence {
            case .person: return t("在场，未见正脸","Present, no face")
            case .away: return t("未检测到人","No person")
            default: return t("确认在场状态","Checking presence")
            }
        case .open: return frame.eyes.sideView ? t("侧视睁眼","Side view, open") : t("睁眼","Open")
        case .closed: return t("闭合中","Closing")
        case .opening: return t("睁开中","Opening")
        case .resting: return t("双眼已闭合","Eyes closed")
        case .unknown: return t("眼部状态未确认","Eyes uncertain")
        case .calibrating: return t("正在校准","Calibrating")
        }
    }

    private func score(_ n: Double?) -> String { n.map { String(format:"%.0f%%",$0*100) } ?? "—" }
    private func hz(_ n: Double?) -> String { n.map { String(format:"%.1f Hz",$0) } ?? "—" }

    private func row(_ title: String, value: String) -> some View {
        HStack(spacing: 8) {
            Text(title)
            Spacer(minLength: 0)
            Text(value).foregroundStyle(.secondary)
        }
    }

    var body: some View {
        let scores = frame?.eyes.scores
        VStack(spacing: 4) {
            row(quality, value: t("定位 ","Mesh ") + hz(frame?.meshHz))
            row(t("睁眼分数","Open score"),
                value: t("左 ","L ") + score(scores?.left) + t("    右 ","    R ") + score(scores?.right))
            row(decision, value: t("采样 ","Samples ") + hz(frame?.sampleHz))
            row(t("本次眨眼","Session blinks"), value: frame.map { String($0.result.totalBlinks) } ?? "—")
        }
        .font(.caption.monospacedDigit())
        .lineLimit(1)
        .minimumScaleFactor(0.78)
        .padding(9)
        .background(BrandPalette.sage.opacity(0.08), in: RoundedRectangle(cornerRadius: 9))
    }
}
