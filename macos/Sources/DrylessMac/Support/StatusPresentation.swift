import DrylessCore
import SwiftUI

extension PrimaryAppState {
    func title(language: AppLanguage) -> String {
        switch self {
        case .cameraOff: return L10n.text("camera_off", language)
        case .starting: return L10n.text("camera_starting", language)
        case .stopping: return L10n.text("camera_stopping", language)
        case .suspended: return L10n.text("camera_suspended", language)
        case .permissionDenied: return L10n.text("camera_denied", language)
        case .cameraUnavailable: return L10n.text("camera_missing", language)
        case .cameraError: return L10n.text("camera_failed", language)
        case .paused: return L10n.text("alerts_paused", language)
        case .microbreak: return L10n.text("microbreak_active", language)
        case .noFace: return language == .zh ? "未检测到人" : "No person detected"
        case .person: return language == .zh ? "在场，未见正脸" : "Present, no clear face"
        case .checking: return language == .zh ? "正在确认在场状态" : "Checking presence"
        case .resting: return language == .zh ? "双眼已闭合" : "Eyes closed"
        case .waiting: return language == .zh ? "等待恢复" : "Waiting to resume"
        case .sideView: return language == .zh ? "侧视监测中" : "Side-view monitoring"
        case .calibrating: return L10n.text("calibrating", language)
        case .alert(let level): return level.description(for: language)
        case .monitoring: return L10n.text("monitoring", language)
        }
    }

    var systemImage: String {
        switch self {
        case .cameraOff: return "video.slash"
        case .starting: return "ellipsis.circle"
        case .stopping: return "stop.circle"
        case .suspended: return "moon.zzz"
        case .permissionDenied: return "hand.raised"
        case .cameraUnavailable, .cameraError: return "exclamationmark.triangle"
        case .paused: return "pause.circle"
        case .microbreak: return "figure.walk"
        case .noFace, .checking: return "person.crop.circle.badge.questionmark"
        case .person: return "person.fill"
        case .waiting: return "viewfinder"
        case .resting: return "eye.slash"
        case .sideView: return "eye"
        case .calibrating: return "viewfinder"
        case .alert(let level): return level.systemImage
        case .monitoring: return "checkmark.circle"
        }
    }

    var tint: Color {
        switch self {
        case .monitoring, .sideView: return BrandPalette.sage
        case .alert, .microbreak: return BrandPalette.warning
        case .permissionDenied, .cameraUnavailable, .cameraError: return BrandPalette.danger
        case .starting, .stopping, .calibrating: return BrandPalette.accent
        default: return .secondary
        }
    }
}
