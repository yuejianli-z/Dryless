import AppKit
import Combine
import ServiceManagement

@MainActor
final class LoginItem: ObservableObject {
    @Published private(set) var status: SMAppService.Status = .notFound
    @Published private(set) var error: String?

    #if DRYLESS_CAMERA_FREE
    func refresh() {}
    func setEnabled(_ enabled: Bool) {}
    func openSettings() {}
    #else
    func refresh() {
        guard Bundle.main.bundleURL.pathExtension == "app" else { return }
        status = SMAppService.mainApp.status
        error = nil
    }

    func setEnabled(_ enabled: Bool) {
        do {
            if enabled { try SMAppService.mainApp.register() }
            else { try SMAppService.mainApp.unregister() }
            refresh()
        } catch {
            refresh()
            let failed = enabled ? status != .enabled : (status == .enabled || status == .requiresApproval)
            if failed { self.error = error.localizedDescription }
        }
    }

    func openSettings() {
        SMAppService.openSystemSettingsLoginItems()
    }
    #endif
}
