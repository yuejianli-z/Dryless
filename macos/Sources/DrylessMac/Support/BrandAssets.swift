import AppKit
import CoreImage
import SwiftUI

enum DrylessAppearance: String {
    case system, light, dark

    static let key = "dryless.windowAppearance"
    static let initial: DrylessAppearance = Bundle.main.bundleIdentifier?.hasSuffix(".preview") == true ? .dark : .system

    var scheme: ColorScheme? {
        switch self {
        case .system: return nil
        case .light: return .light
        case .dark: return .dark
        }
    }
}

enum BrandPalette {
    // Resolve against each window's appearance, including the AppKit-hosted scroll views.
    private static func adaptive(light: NSColor, dark: NSColor) -> Color {
        Color(nsColor: NSColor(name: nil) { appearance in
            appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua ? dark : light
        })
    }

    private static func rgb(_ value: Int) -> NSColor {
        NSColor(srgbRed: CGFloat((value >> 16) & 255) / 255,
                green: CGFloat((value >> 8) & 255) / 255,
                blue: CGFloat(value & 255) / 255, alpha: 1)
    }

    static let canvas = adaptive(light: .clear, dark: rgb(0x201E1C))
    static let sidebar = adaptive(light: .clear, dark: rgb(0x1B1918))
    static let card = Color(nsColor: rgb(0x2A2825))
    static let inset = Color(nsColor: rgb(0x373431))
    static let accent = adaptive(light: rgb(0x337759), dark: rgb(0xE9CBA8))
    static let onAccent = adaptive(light: .white, dark: rgb(0x28211B))
    static let sage = adaptive(light: rgb(0x337759), dark: rgb(0x9DCCB5))
    // The video surface does not change appearance with the system.
    static let cameraOverlay = Color(nsColor: rgb(0x75D8A6))
    static let warning = adaptive(light: rgb(0xA85510), dark: rgb(0xE4BB83))
    static let danger = adaptive(light: rgb(0xB03D38), dark: rgb(0xF1A096))

    static func rate(_ value: Double) -> Color {
        if value < 10 { return danger }
        if value < 15 { return warning }
        return sage
    }
}

private struct PanelSurface: ViewModifier {
    @Environment(\.colorScheme) private var scheme
    @Environment(\.colorSchemeContrast) private var contrast
    let inset: Bool

    func body(content: Content) -> some View {
        let shape = RoundedRectangle(cornerRadius: 10, style: .continuous)
        let material: Material = inset ? .thin : .regular
        let surface = scheme == .dark
            ? AnyShapeStyle(inset ? BrandPalette.inset : BrandPalette.card)
            : AnyShapeStyle(material)
        content
            .background(surface, in: shape)
            .overlay {
                if contrast == .increased {
                    shape.strokeBorder(Color.secondary, lineWidth: 1)
                }
            }
    }
}

extension View {
    func panelSurface(inset: Bool = false) -> some View {
        modifier(PanelSurface(inset: inset))
    }
}

enum BrandEyeState {
    case open
    case closed

    var resourceName: String {
        switch self {
        case .open: return "eye-open-line-source"
        case .closed: return "eye-closed-source"
        }
    }
}

enum BrandAssets {
    private static let menuBarImageSize = NSSize(width: 18, height: 18)
    private static let openTemplate = loadMonochromeTemplate(for: .open)
    private static let closedTemplate = loadMonochromeTemplate(for: .closed)
    private static let githubTemplate = loadTemplate(named: "github-mark", extension: "svg")

    static func image(for state: BrandEyeState, template: Bool = false) -> NSImage? {
        if template {
            return state == .open ? openTemplate : closedTemplate
        }
        guard let url = resourceURL(for: state),
              let source = NSImage(contentsOf: url),
              let copy = source.copy() as? NSImage else {
            return nil
        }
        return copy
    }

    static var githubMark: NSImage? { githubTemplate }

    private static func loadMonochromeTemplate(for state: BrandEyeState) -> NSImage? {
        guard let url = resourceURL(for: state) else { return nil }
        guard let input = CIImage(contentsOf: url) else { return nil }
        let output = input
            .applyingFilter("CIColorInvert")
            .applyingFilter("CIMaskToAlpha")
        let representation = NSCIImageRep(ciImage: output)
        let image = NSImage(size: menuBarImageSize)
        image.addRepresentation(representation)
        image.size = menuBarImageSize
        image.isTemplate = true
        return image
    }

    private static func resourceURL(for state: BrandEyeState) -> URL? {
        AppResources.bundle.url(forResource: state.resourceName, withExtension: "png", subdirectory: "Icons")
    }

    private static func loadTemplate(named name: String, extension fileExtension: String) -> NSImage? {
        guard let url = AppResources.bundle.url(forResource: name, withExtension: fileExtension, subdirectory: "Icons"),
              let image = NSImage(contentsOf: url) else {
            return nil
        }
        image.isTemplate = true
        return image
    }
}

struct BrandEyeImage: View {
    var state: BrandEyeState
    var size: CGFloat
    var tint: Color = BrandPalette.sage

    var body: some View {
        Group {
            if let image = BrandAssets.image(for: state, template: true) {
                Image(nsImage: image)
                    .resizable()
                    .renderingMode(.template)
                    .foregroundStyle(tint)
            } else {
                Image(systemName: state == .open ? "eye" : "eye.slash")
                    .resizable()
                    .scaledToFit()
                    .foregroundStyle(tint)
            }
        }
        .scaledToFit()
        .frame(width: size, height: size)
        .accessibilityHidden(true)
    }
}

struct GitHubMarkImage: View {
    var size: CGFloat
    var tint: Color

    var body: some View {
        Group {
            if let image = BrandAssets.githubMark {
                Image(nsImage: image)
                    .resizable()
                    .renderingMode(.template)
                    .foregroundStyle(tint)
            } else {
                Image(systemName: "star.fill")
                    .resizable()
                    .scaledToFit()
                    .foregroundStyle(tint)
            }
        }
        .scaledToFit()
        .frame(width: size, height: size)
        .accessibilityHidden(true)
    }
}
