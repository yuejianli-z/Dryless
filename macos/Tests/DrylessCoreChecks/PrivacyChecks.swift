import DrylessCore
import Foundation

func checkStartupAndPrivacy() throws {
    let decoder = JSONDecoder()
    let fresh = AppSettings.default
    try expect(!fresh.shouldStartCamera && fresh.backgroundAtLogin && fresh.keepRunningOnClose &&
               fresh.pauseOnLock && fresh.resumeOnUnlock && !fresh.loginPromptHandled, "Fresh startup defaults")
    var old = try decoder.decode(AppSettings.self, from: Data(#"{"cameraEnabledOnLaunch":true}"#.utf8))
    try expect(old.shouldStartCamera && old.cameraStartup == .remember &&
               old.saveHistory && old.historyRetention == .forever && !old.offlineMode, "Preserve legacy choices")
    old.cameraStartup = .off
    try expect(!old.shouldStartCamera, "Always off overrides the previous session")
    old.cameraEnabledOnLaunch = false
    old.cameraStartup = .on
    try expect(old.shouldStartCamera, "Auto start is independent of the previous session")
    old.setCameraStartup(.remember, active: true)
    try expect(old.shouldStartCamera, "Remember the active camera when leaving Auto start")
    old.setCameraStartup(.off, active: true)
    old.setCameraStartup(.remember, active: false)
    try expect(!old.shouldStartCamera, "Remember the current off state instead of a stale manual choice")
    old.saveHistory = false
    old.historyRetention = .thirtyDays
    old.offlineMode = true
    old.loginPromptHandled = true
    old.keepRunningOnClose = false
    old.backgroundAtLogin = false
    old.pauseOnLock = false
    old.resumeOnUnlock = false
    let saved = try decoder.decode(AppSettings.self, from: JSONEncoder().encode(old))
    try expect(saved == old, "Startup and privacy settings should round trip")
    for manual in [true, false] {
        try expect(!GitHubRelease.canCheck(stable: true, automatic: true, demo: false,
                                           manual: manual, offline: true), "Offline must override update checks")
    }
}

func checkCameraInterruptions() throws {
    var policy = CameraInterruptions()
    var settings = AppSettings.default
    for reason in [CameraInterruptions.Reason.lock, .sleep, .session] {
        try expect(policy.begin(reason, active: false, starting: true, settings: settings),
                   "Cancel an in-flight start on interruption")
        try expect(!policy.restartPending && !policy.end(reason, settings: settings),
                   "An unconfirmed start must never reopen the camera")
    }
    try expect(policy.begin(.lock, active: true, settings: settings), "Lock releases active camera")
    try expect(!policy.begin(.sleep, active: false, settings: settings), "Suspend once")
    try expect(!policy.end(.sleep, settings: settings) && policy.blocked, "Wake must not override lock")
    try expect(policy.end(.lock, settings: settings) && !policy.end(.lock, settings: settings), "Resume at most once")
    _ = policy.begin(.sleep, active: true, settings: settings)
    settings.resumeOnUnlock = false
    try expect(!policy.end(.sleep, settings: settings), "Recheck resume preference before restarting")
    for reason in [CameraInterruptions.Reason.sleep, .session, .lock] {
        try expect(policy.begin(reason, active: true, settings: settings), "Still suspend when resume is off")
        try expect(!policy.end(reason, settings: settings), "No automatic restart after \(reason)")
    }
    _ = policy.begin(.sleep, active: true, settings: settings)
    _ = policy.begin(.lock, active: false, settings: settings)
    _ = policy.begin(.session, active: false, settings: settings)
    try expect(!policy.end(.lock, settings: settings) && !policy.end(.session, settings: settings) &&
               !policy.end(.sleep, settings: settings) && !policy.blocked, "Keep camera off after overlapping interruptions")
    settings.pauseOnLock = false
    try expect(!policy.begin(.lock, active: true, settings: settings) && !policy.blocked, "Optional lock pause")
    try expect(policy.begin(.sleep, active: true, settings: settings), "Sleep always suspends")
    settings.resumeOnUnlock = true
    try expect(!policy.end(.sleep, settings: settings), "Turning resume on later cannot create restart intent")
    try expect(policy.begin(.sleep, active: true, settings: settings) && policy.end(.sleep, settings: settings),
               "Resume after sleep remains independent of lock pause")
    try expect(policy.begin(.session, active: true, settings: settings), "Always stop on user switch")
    policy.cancelRestart()
    try expect(!policy.end(.session, settings: settings), "A user stop wins")
    try expect(!policy.begin(.sleep, active: false, settings: settings) && !policy.end(.sleep, settings: settings),
               "Keep an idle camera off")
}

func checkHistoryRetention() throws {
    let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    defer { try? FileManager.default.removeItem(at: root) }
    let store = HistoryStore(storageDirectory: root)
    var calendar = Calendar(identifier: .gregorian)
    calendar.timeZone = TimeZone(identifier: "America/Los_Angeles")!
    let today = calendar.date(from: DateComponents(year: 2026, month: 3, day: 20, hour: 13))!
    let limit = HistoryRetention.thirtyDays.cutoff(now: today, calendar: calendar)!
    try expect(calendar.component(.hour, from: limit) == 0 &&
               calendar.dateComponents([.day], from: limit, to: today).day == 29, "Count calendar days across DST")
    try expect(HistoryRetention.ninetyDays.isShorter(than: .forever) &&
               HistoryRetention.thirtyDays.isShorter(than: .ninetyDays) &&
               !HistoryRetention.forever.isShorter(than: .thirtyDays), "Only shortening needs confirmation")
    try store.appendMinute(blinks: 2, minuteStart: limit.addingTimeInterval(-1))
    try store.appendMinute(blinks: 3, minuteStart: limit)
    let file = root.appendingPathComponent("blink_data.json")
    let backup = root.appendingPathComponent("blink_data.legacy-backup.json")
    try FileManager.default.copyItem(at: file, to: backup)
    let config = root.appendingPathComponent("config.json")
    try Data("{}".utf8).write(to: config)
    try store.prune(.thirtyDays, now: today, calendar: calendar)
    try store.prune(.forever, now: today, calendar: calendar)
    let remaining = try store.loadRecords()
    let backupData = try Data(contentsOf: backup)
    let fileData = try Data(contentsOf: file)
    try expect(remaining.count == 1 && remaining.first?.blinks == 3 && backupData == fileData, "Prune both copies")
    try store.clear()
    try store.clear()
    try expect(!FileManager.default.fileExists(atPath: backup.path) && !FileManager.default.fileExists(atPath: file.path) &&
               FileManager.default.fileExists(atPath: config.path), "Clear only app-owned history")
    try store.appendMinute(blinks: 5)
    let newRecords = try store.loadRecords()
    try expect(newRecords.count == 1 && newRecords.first?.blinks == 5, "New writes must not revive cleared data")
    try checkCancelledHistoryExport(root: root, store: store)
    try checkLegacyRetention(store: store, file: file, backup: backup, today: today, calendar: calendar)
}

private func checkCancelledHistoryExport(root: URL, store: HistoryStore) throws {
    let target = root.appendingPathComponent("existing.csv")
    let previous = Data("keep this file".utf8)
    try previous.write(to: target)
    try store.appendMinute(MinuteBlinkRecord(bucketStart: Date(), blinks: 6), token: HistoryExportToken())
    let token = HistoryExportToken()
    token.cancel()
    try store.appendMinute(MinuteBlinkRecord(bucketStart: Date(), blinks: 7), token: token)
    let storedCounts = try store.loadRecords().compactMap(\.blinks).sorted()
    try expect(storedCounts == [5, 6], "Queued writes cannot survive cancellation")
    do {
        try store.exportCSV(from: Date(), through: Date(), to: target, token: token)
        throw CheckFailure.failed("A cancelled export must not replace an existing file")
    } catch is CancellationError {}
    let preserved = try Data(contentsOf: target)
    try expect(preserved == previous, "Cancelled export leaves the destination untouched")
    try store.exportCSV(from: Date(), through: Date(), to: target)
    let exported = try Data(contentsOf: target)
    try expect(String(decoding: exported, as: UTF8.self).contains("bucket_start,"), "Allow a fresh export")
    try store.clear()
    let afterClear = try Data(contentsOf: target)
    try expect(afterClear == exported, "Clear must not delete an already completed export")
}

private func checkLegacyRetention(store: HistoryStore, file: URL, backup: URL,
                                  today: Date, calendar: Calendar) throws {
    let old = """
    {"days":{"2026-02-18":[{"blinks":4}],"2026-02-19":[
        {"blinks":0,"time":"11:20","valid_seconds":45,"original":"keep"},
        {"blinks":null,"time":"11:21","valid_seconds":12}]}}
    """
    try Data(old.utf8).write(to: file)
    try Data(#"{"date":"2026-02-18","history":[{"blinks":4}]}"#.utf8).write(to: backup)
    try store.prune(.thirtyDays, now: today, calendar: calendar)
    let text = String(decoding: try Data(contentsOf: file), as: UTF8.self)
    let oldCopy = String(decoding: try Data(contentsOf: backup), as: UTF8.self)
    try expect(!text.contains("2026-02-18") && text.contains("original") && !oldCopy.contains("2026-02-18"),
               "Only expired Windows days are removed from each format")
    let minutes = try store.loadRecords()
    try expect(minutes.count == 2 && minutes[0].blinks == 0 && minutes[0].validSeconds == 45 &&
               minutes[1].blinks == nil && minutes[1].validSeconds == 12, "Preserve true zero and missing minutes")

    let damaged = Data(#"{"days":{"invalid":[{"blinks":6}]}}"#.utf8)
    try damaged.write(to: file)
    let mac = """
    {"records":[{"minuteStart":"2026-02-19T07:59:59Z","blinks":2},
                {"minuteStart":"2026-02-19T08:00:00Z","blinks":3,"original":"keep"}]}
    """
    try Data(mac.utf8).write(to: backup)
    do {
        try store.prune(.thirtyDays, now: today, calendar: calendar)
        throw CheckFailure.failed("An ambiguous legacy date must not authorize deletion")
    } catch is HistoryStoreError {}
    let untouched = try Data(contentsOf: file)
    let prunedCopy = String(decoding: try Data(contentsOf: backup), as: UTF8.self)
    try expect(untouched == damaged && !prunedCopy.contains("07:59:59") &&
               prunedCopy.contains("08:00:00") && prunedCopy.contains("original"),
               "A damaged source must not block expiry of a valid Mac backup")
}
