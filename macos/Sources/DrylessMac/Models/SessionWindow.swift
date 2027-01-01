import DrylessCore

enum SessionWindow: String, CaseIterable, Identifiable {
    case automatic
    case fifteen
    case thirty
    case sixty

    static var initialWindow: Self {
        #if DRYLESS_CAMERA_FREE
        return .fifteen
        #else
        return .automatic
        #endif
    }

    var id: String { rawValue }

    func count(for available: Int) -> Int {
        switch self {
        case .automatic:
            if available <= 15 { return 15 }
            if available <= 30 { return 30 }
            return 60
        case .fifteen: return 15
        case .thirty: return 30
        case .sixty: return 60
        }
    }

    func title(language: AppLanguage) -> String {
        switch self {
        case .automatic: return language == .zh ? "自动" : "Auto"
        case .fifteen: return "15"
        case .thirty: return "30"
        case .sixty: return "60"
        }
    }
}
