import DrylessCore
import Foundation

func checkHistoryPrivacyLifecycle() throws {
    let files = FileManager.default
    let root = files.temporaryDirectory.appendingPathComponent(UUID().uuidString, isDirectory: true)
    try files.createDirectory(at: root, withIntermediateDirectories: true)
    defer { try? files.removeItem(at: root) }
    let main = root.appendingPathComponent("blink_data.json")
    let backup = root.appendingPathComponent("blink_data.legacy-backup.json")
    let csv = root.appendingPathComponent("export.csv")
    let config = root.appendingPathComponent("config.json")
    let settings = Data(#"{"saveHistory":false,"historyRetention":30}"#.utf8)
    try settings.write(to: config)
    let store = HistoryStore(storageDirectory: root)

    // The first local hour is skipped in Santiago on this date. Earlier days
    // with a normal midnight must still retain their first hour.
    var calendar = Calendar(identifier: .gregorian)
    calendar.timeZone = TimeZone(identifier: "America/Santiago")!
    let jump = calendar.date(from: DateComponents(year: 2024, month: 9, day: 8, hour: 13))!
    let august = calendar.date(from: DateComponents(year: 2024, month: 8, day: 10))!
    let following = calendar.date(from: DateComponents(year: 2024, month: 9, day: 9))!
    try store.appendMinute(blinks: 7, minuteStart: following.addingTimeInterval(-60))
    try store.appendMinute(blinks: 8, minuteStart: following)
    let report = try store.report(from: jump, through: jump, grain: .hour, calendar: calendar)
    let daily = try store.loadDailyStats(days: 2, now: following, calendar: calendar)
    let dayCSV = try store.csv(from: jump, through: jump, calendar: calendar)
    try expect(report.periods.count == 23 && report.summary.totalBlinks == 7 &&
               report.periods.last?.end == following && daily.map(\.totalBlinks) == [7, 8] &&
               !dayCSV.contains("2024-09-09,00:00"), "Midnight DST must not leak the next day into a report or CSV")
    try expect(HistoryRetention.thirtyDays.cutoff(now: jump, calendar: calendar) == august,
               "A skipped midnight today must not shift the retention boundary to 01:00")

    calendar.timeZone = TimeZone(identifier: "America/New_York")!
    let today = calendar.date(from: DateComponents(year: 2026, month: 11, day: 20, hour: 17))!
    let ninety = calendar.date(from: DateComponents(year: 2026, month: 8, day: 23))!
    let thirty = calendar.date(from: DateComponents(year: 2026, month: 10, day: 22))!
    try expect(HistoryRetention.ninetyDays.cutoff(now: today, calendar: calendar) == ninety &&
               HistoryRetention.thirtyDays.cutoff(now: today, calendar: calendar) == thirty,
               "Both retention periods include today and count the repeated-hour day once")
    let legacy = Data("""
    {"records":[{"minuteStart":"2026-08-23T03:59:00Z","blinks":1},
                {"minuteStart":"2026-08-23T04:00:00Z","blinks":2},
                {"minuteStart":"2026-10-22T03:59:00Z","blinks":3},
                {"minuteStart":"2026-10-22T04:00:00Z","blinks":0,"note":"keep"}]}
    """.utf8)
    try legacy.write(to: main)
    let cancelled = HistoryExportToken()
    cancelled.cancel()
    let missing = MinuteBlinkRecord(bucketStart: today, blinks: nil, validSeconds: 10,
                                    missingReason: "insufficient_tracking")
    try store.appendMinute(missing, token: cancelled)
    let unchanged = try Data(contentsOf: main)
    try expect(unchanged == legacy && !files.fileExists(atPath: backup.path),
               "Cancelled writes must not migrate or copy existing history")
    try store.appendMinute(missing, token: HistoryExportToken())
    let migrated = try Data(contentsOf: backup)
    try expect(migrated == legacy, "Migration without expiry must preserve the original bytes")
    try store.prune(.ninetyDays, now: today, calendar: calendar)
    let intermediate = try HistoryStore(storageDirectory: root).loadRecords()
    try expect(intermediate.compactMap(\.blinks) == [2, 3, 0] && intermediate.count == 4,
               "90-day pruning keeps the entire first local day and missing minutes")
    try store.prune(.thirtyDays, now: today, calendar: calendar)
    let retained = try HistoryStore(storageDirectory: root).loadRecords()
    let backupData = try Data(contentsOf: backup)
    let backupObject = try JSONSerialization.jsonObject(with: backupData) as? [String: Any]
    let copied = backupObject?["records"] as? [[String: Any]]
    try expect(retained.count == 2 && retained.first?.blinks == 0 && retained.last?.blinks == nil &&
               copied?.count == 1 && copied?.first?["note"] as? String == "keep",
               "Shortening retention must prune the backup without rewriting its surviving fields")
    try store.exportCSV(from: ninety, through: today, to: csv, calendar: calendar)
    let exported = try Data(contentsOf: csv)
    let lines = String(decoding: exported, as: UTF8.self).split(separator: "\n")
    try expect(exported.starts(with: [0xef, 0xbb, 0xbf]) && lines.count == 3 &&
               lines[1].contains(",2026-10-22,00:00,0,") &&
               lines[2].contains(",2026-11-20,17:00,,10.000,,insufficient_tracking"),
               "The retained CSV distinguishes true zero at midnight from missing data")

    try store.clear()
    let reopened = HistoryStore(storageDirectory: root)
    let empty = try reopened.loadRecords()
    let settingsAfter = try Data(contentsOf: config)
    let csvAfter = try Data(contentsOf: csv)
    try expect(empty.isEmpty && !files.fileExists(atPath: backup.path) &&
               settingsAfter == settings && csvAfter == exported,
               "A restart after clearing keeps only the preferences and user export")
    try reopened.appendMinute(blinks: 6, minuteStart: today)
    let newRecords = try HistoryStore(storageDirectory: root).loadRecords()
    try expect(newRecords.count == 1 && newRecords.first?.blinks == 6,
               "Writing after reset must not restore pre-clear records")
}
