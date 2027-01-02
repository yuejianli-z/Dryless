import AppKit
import SwiftUI

struct SidebarView: View {
    @EnvironmentObject private var controller: AppController
    @Environment(\.openURL) private var openURL
    @Environment(\.controlActiveState) private var controlState
    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.colorScheme) private var colorScheme
    @AppStorage("dryless.didShowStarInvitation") private var didShowInvitation = false
    var selection: Binding<AppSection?>
    var eligibleReport: UUID?
    @State private var isStarHovering = false
    @State private var showsInvitation = false

    private let repositoryURL = URL(string: "https://github.com/yuejianli-z/Dryless")!

    var body: some View {
        VStack(spacing: 0) {
            brandHeader

            List(selection: selection) {
                Section {
                    ForEach(AppSection.allCases) { section in
                        HStack(spacing: 10) {
                            if section == .monitor {
                                BrandEyeImage(state: controller.menuBarEyeState, size: 18, tint: BrandPalette.sage)
                            } else {
                                Image(systemName: section.systemImage)
                                    .foregroundStyle(.secondary)
                                    .frame(width: 18)
                            }

                            VStack(alignment: .leading, spacing: 2) {
                                Text(section.title(language: controller.language))
                                    .lineLimit(1)
                                Text(section.detail(language: controller.language))
                                    .font(.caption)
                                    .foregroundStyle(.secondary)
                                    .lineLimit(1)
                            }
                        }
                        .tag(section)
                    }
                }
            }
            .listStyle(.sidebar)
            .scrollContentBackground(colorScheme == .dark ? .hidden : .automatic)
            .overlay(alignment: .bottom) {
                if showsInvitation, activeReport != nil {
                    invitation.padding(12)
                }
            }

            Divider()

            VStack(alignment: .leading, spacing: 12) {
                HStack(alignment: .top, spacing: 10) {
                    BrandEyeImage(
                        state: controller.menuBarEyeState,
                        size: 26,
                        tint: BrandPalette.sage
                    )

                    VStack(alignment: .leading, spacing: 4) {
                        Text(controller.primaryState.title(language: controller.language))
                            .font(.caption.weight(.semibold))
                            .lineLimit(1)
                        Text(L10n.text("app_subtitle", controller.language))
                            .font(.caption2)
                            .foregroundStyle(.secondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }

                Button {
                    guard !controller.settingsStore.settings.offlineMode, controller.readmeDemo == nil else { return }
                    didShowInvitation = true
                    showsInvitation = false
                    openURL(repositoryURL)
                } label: {
                    HStack(spacing: 9) {
                        GitHubMarkImage(size: 17, tint: BrandPalette.accent)
                        Text("Star on GitHub")
                            .font(.caption.weight(.semibold))
                        Spacer()
                        Image(systemName: "arrow.up.right")
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(BrandPalette.accent)
                    }
                    .padding(.horizontal, 12)
                    .frame(maxWidth: .infinity)
                    .frame(height: 38)
                    .background(
                        BrandPalette.accent.opacity(isStarHovering ? 0.23 : 0.14),
                        in: RoundedRectangle(cornerRadius: 7, style: .continuous)
                    )
                    .contentShape(RoundedRectangle(cornerRadius: 7, style: .continuous))
                }
                .buttonStyle(.plain)
                .disabled(controller.settingsStore.settings.offlineMode)
                .accessibilityAddTraits(.isLink)
                .accessibilityLabel(controller.language == .zh ? "在 GitHub 上为 Dryless 加星" : "Star Dryless on GitHub")
                .onHover { isStarHovering = $0 }
            }
            .padding(14)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .background(BrandPalette.sidebar)
        .task(id: activeReport) { @MainActor in
            showsInvitation = false
            guard activeReport != nil, !didShowInvitation else { return }
            do {
                try await Task.sleep(for: .seconds(4))
                try Task.checkCancellation()
                guard !didShowInvitation, activeReport != nil, NSApp.isActive,
                      let window = NSApp.keyWindow, window.isVisible,
                      window.occlusionState.contains(.visible),
                      window.attachedSheet == nil, NSApp.modalWindow == nil else { return }
                showsInvitation = true
                didShowInvitation = true
                try await Task.sleep(for: .seconds(10))
                showsInvitation = false
            } catch {
                showsInvitation = false
            }
        }
        .onDisappear { showsInvitation = false }
    }

    private var activeReport: UUID? {
        guard !controller.settingsStore.settings.offlineMode, (!didShowInvitation || showsInvitation),
              selection.wrappedValue == .stats, let eligibleReport,
              scenePhase == .active, controlState == .key,
              controller.readmeDemo == nil, case .monitoring = controller.primaryState,
              !controller.isPreviewingSound, controller.audioError == nil,
              controller.historyError == nil, controller.maintenanceError == nil,
              controller.settingsStore.loadError == nil else { return nil }
        return eligibleReport
    }

    private var invitation: some View {
        HStack(alignment: .top, spacing: 6) {
            Image(systemName: "star.fill")
                .foregroundStyle(BrandPalette.accent)
                .accessibilityHidden(true)
            Text(L10n.text("star_prompt", controller.language))
                .font(.callout)
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: .infinity, alignment: .leading)
            Button { showsInvitation = false } label: {
                Image(systemName: "xmark")
                    .font(.caption)
                    .frame(width: 20, height: 20)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(L10n.text("dismiss", controller.language))
        }
        .padding(10)
        .panelSurface(inset: true)
    }

    private var brandHeader: some View {
        HStack(spacing: 10) {
            BrandEyeImage(state: controller.menuBarEyeState, size: 30, tint: BrandPalette.sage)
            HStack(spacing: 0) {
                Text("Dry")
                    .foregroundStyle(.primary)
                Text("less")
                    .foregroundStyle(BrandPalette.sage)
            }
            .font(.system(size: 27, weight: .bold, design: .rounded))
        }
        .padding(.horizontal, 16)
        .padding(.top, 10)
        .padding(.bottom, 6)
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}
