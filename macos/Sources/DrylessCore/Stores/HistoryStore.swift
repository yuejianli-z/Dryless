import CoreFoundation
import Foundation

private extension MinuteBlinkRecord {
    // Legacy records have no exposure metadata and represent whole minutes.
    // Do not infer actual viewing time for the optional GitHub invitation.
    var rateSeconds: Double {
        guard blinks != nil else { return 0 }
        guard let validSeconds else { return 60 }
        return (LiveBlinkWindow.minimumValidSeconds...60).contains(validSeconds) ? validSeconds : 0
    }
}

public enum HistoryStoreError: LocalizedError {
    case unrecognizedFormat

    public var errorDescription: String? {
        "The history file has an unrecognized format. The original file was left unchanged."
    }
}

/// History and export writes run on a dispatch queue, outside the caller's Swift task.
/// Serialize cancellation with only the final rename, never the data write.
public final class HistoryExportToken: @unchecked Sendable {
    private let lock = NSLock()
    private var cancelled = false

    public init() {}
    public var isCancelled: Bool { lock.withLock { cancelled } }
    public func cancel() { lock.withLock { cancelled = true } }

    fileprivate func publish(_ rename: () throws -> Void) throws {
        try lock.withLock {
            guard !cancelled else { throw CancellationError() }
            try rename()
        }
    }
}

public final class HistoryStore {
    private struct Payload: Codable {
        var version = 2
        var records: [MinuteBlinkRecord]

        private enum CodingKeys: String, CodingKey {
            case version
            case records
        }

        init(version: Int = 2, records: [MinuteBlinkRecord]) {
            self.version = version
            self.records = records
        }

        init(from decoder: Decoder) throws {
            let container = try decoder.container(keyedBy: CodingKeys.self)
            version = (try? container.decode(Int.self, forKey: .version)) ?? 1
            records = try container.decode([MinuteBlinkRecord].self, forKey: .records)
        }
    }

    private struct DecodedHistory {
        var records: [MinuteBlinkRecord]
        var isLegacy: Bool
    }

    public var storageDirectory: URL { fileURL.deletingLastPathComponent() }
    private let fileURL: URL
    private var backupURL: URL { fileURL.deletingPathExtension().appendingPathExtension("legacy-backup.json") }
    private let encoder: JSONEncoder
    private let decoder: JSONDecoder

    public init(storageDirectory: URL = applicationSupportDirectory()) {
        fileURL = storageDirectory.appendingPathComponent("blink_data.json")
        encoder = JSONEncoder()
        decoder = JSONDecoder()
        encoder.outputFormatting = [.prettyPrinted, .sortedKeys]
        encoder.dateEncodingStrategy = .iso8601
        decoder.dateDecodingStrategy = .iso8601
    }

    public func appendMinute(_ record: MinuteBlinkRecord, retention: HistoryRetention = .forever,
                             token: HistoryExportToken? = nil) throws {
        guard token?.isCancelled != true else { return }
        let cutoff = retention.cutoff(now: Date(), calendar: .current)
        if let cutoff, record.bucketStart < cutoff { return }
        var decoded = try loadDecoded()
        if decoded.isLegacy {
            if let cutoff { try pruneFile(fileURL, before: cutoff, calendar: .current) }
            try backupLegacyFileIfNeeded()
        }
        if let cutoff { decoded.records.removeAll { $0.bucketStart < cutoff } }
        decoded.records.append(record)
        let data = try encoder.encode(Payload(records: decoded.records))
        guard token?.isCancelled != true else { return }
        try FileManager.default.createDirectory(at: storageDirectory, withIntermediateDirectories: true)
        if let token {
            do { try publish(data, to: fileURL, token: token) }
            catch is CancellationError where token.isCancelled { return }
        } else {
            try data.write(to: fileURL, options: .atomic)
        }
    }

    // Apply the same policy to migration backups. Never scan the user's export folder.
    public func prune(_ retention: HistoryRetention, now: Date = Date(), calendar: Calendar = .current) throws {
        guard let cutoff = retention.cutoff(now: now, calendar: calendar) else { return }
        try forEachHistoryFile { try pruneFile($0, before: cutoff, calendar: calendar) }
    }

    // A damaged main file must not prevent cleanup of an independent backup.
    private func forEachHistoryFile(_ action: (URL) throws -> Void) throws {
        var failure: Error?
        for url in [fileURL, backupURL] {
            do { try action(url) }
            catch { failure = error }
        }
        if let failure { throw failure }
    }

    // Filter the original JSON structure. The display decoder normalizes legacy
    // minutes and cannot round-trip unknown fields or unparseable observations.
    private func pruneFile(_ url: URL, before cutoff: Date, calendar: Calendar) throws {
        guard FileManager.default.fileExists(atPath: url.path) else { return }
        let data = try Data(contentsOf: url)
        let payload = try? decoder.decode(Payload.self, from: data)
        if let payload, !payload.records.contains(where: { $0.bucketStart < cutoff }) { return }
        guard var root = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] else {
            throw HistoryStoreError.unrecognizedFormat
        }
        if let rows = root["records"] as? [Any] {
            guard let payload, payload.records.count == rows.count else { throw HistoryStoreError.unrecognizedFormat }
            let kept = rows.indices.filter { payload.records[$0].bucketStart >= cutoff }
            root["records"] = kept.map { rows[$0] }
        } else {
            let formatter = Self.legacyFormatter(timeZone: calendar.timeZone)
            func expired(_ key: String) throws -> Bool {
                guard let day = formatter.date(from: key), formatter.string(from: day) == key else {
                    throw HistoryStoreError.unrecognizedFormat
                }
                return day < cutoff
            }
            if var days = root["days"] as? [String: Any] {
                let obsolete = try days.keys.filter { try expired($0) }
                guard !obsolete.isEmpty else { return }
                for key in obsolete { days.removeValue(forKey: key) }
                root["days"] = days
            } else if let key = root["date"] as? String, root["history"] is [Any] {
                guard try expired(key) else { return }
                root.removeValue(forKey: "date")
                root.removeValue(forKey: "history")
                root["days"] = [String: Any]()
            } else {
                throw HistoryStoreError.unrecognizedFormat
            }
        }
        try JSONSerialization.data(withJSONObject: root, options: [.sortedKeys, .prettyPrinted])
            .write(to: url, options: .atomic)
    }

    public func clear() throws {
        try forEachHistoryFile { url in
            var directory: ObjCBool = false
            guard FileManager.default.fileExists(atPath: url.path, isDirectory: &directory) else { return }
            guard !directory.boolValue else { throw CocoaError(.fileWriteInvalidFileName) }
            try FileManager.default.removeItem(at: url)
        }
    }

    public func appendMinute(blinks: Int, minuteStart: Date = Date()) throws {
        try appendMinute(MinuteBlinkRecord(bucketStart: minuteStart, blinks: blinks))
    }

    public func loadRecords() throws -> [MinuteBlinkRecord] {
        try loadDecoded().records.sorted { $0.bucketStart < $1.bucketStart }
    }

    public func dateBounds(calendar: Calendar = .current) throws -> ClosedRange<Date>? {
        let records = try loadRecords()
        guard let first = records.first?.bucketStart, let last = records.last?.bucketStart else { return nil }
        return calendar.startOfDay(for: first)...calendar.startOfDay(for: last)
    }

    public func report(
        from startDate: Date,
        through endDate: Date,
        grain requestedGrain: HistoryGrain,
        calendar: Calendar = .current
    ) throws -> HistoryReport {
        let start = calendar.startOfDay(for: min(startDate, endDate))
        let end = calendar.startOfDay(for: max(startDate, endDate))
        let dayAfterEnd = nextDay(after: end, calendar: calendar)
        let selected = try loadRecords().filter { $0.bucketStart >= start && $0.bucketStart < dayAfterEnd }
        let valid = selected.filter { $0.rateSeconds > 0 }
        let total = valid.compactMap(\.blinks).reduce(0, +)
        let validDays = Set(valid.map { calendar.startOfDay(for: $0.bucketStart) })
        let summary = HistorySummary(
            durationMinutes: valid.reduce(0.0) { $0 + $1.rateSeconds } / 60,
            totalBlinks: total,
            recordedMinutes: valid.count,
            recordedDays: validDays.count,
            averageRate: weightedRate(total: total, records: valid),
            validSeconds: valid.reduce(0.0) { $0 + ($1.validSeconds ?? 0) }
        )
        let grain = resolvedGrain(requestedGrain, start: start, end: end, calendar: calendar)
        let periods = aggregate(valid, from: start, through: end, grain: grain, calendar: calendar)
        return HistoryReport(
            startDate: start,
            endDate: end,
            grain: grain,
            summary: summary,
            periods: periods,
            missingRecords: selected.count - valid.count
        )
    }

    private func weightedRate(total: Int, records: [MinuteBlinkRecord]) -> Double? {
        let seconds = records.reduce(0.0) { $0 + $1.rateSeconds }
        return seconds > 0 ? Double(total) * 60 / seconds : nil
    }

    public func loadDailyStats(
        days: Int = 30,
        now: Date = Date(),
        calendar: Calendar = .current
    ) throws -> [DailyBlinkStats] {
        let end = calendar.startOfDay(for: now)
        let start = calendar.startOfDay(for: calendar.date(byAdding: .day, value: -(max(1, days) - 1), to: end) ?? end)
        let afterEnd = nextDay(after: end, calendar: calendar)
        let records = try loadRecords().filter { $0.bucketStart >= start && $0.bucketStart < afterEnd && $0.rateSeconds > 0 }
        let grouped = Dictionary(grouping: records) { calendar.startOfDay(for: $0.bucketStart) }
        return dates(from: start, through: end, calendar: calendar).compactMap { day in
            let samples = grouped[day, default: []]
            let values = samples.compactMap(\.blinks)
            guard !values.isEmpty else { return nil }
            let total = values.reduce(0, +)
            let rates = samples.map { Double($0.blinks ?? 0) * 60 / $0.rateSeconds }
            return DailyBlinkStats(
                date: day,
                averageRate: weightedRate(total: total, records: samples) ?? 0,
                minimumRate: rates.min() ?? 0,
                maximumRate: rates.max() ?? 0,
                totalBlinks: total,
                recordedMinutes: values.count,
                minuteRates: rates
            )
        }
    }

    public func todayHourly(now: Date = Date(), calendar: Calendar = .current) throws -> [HourlyBlinkStats] {
        let day = try report(from: now, through: now, grain: .hour, calendar: calendar)
        return day.periods.enumerated().compactMap { slot, period in
            guard let total = period.totalBlinks, let rate = period.averageRate else { return nil }
            return HourlyBlinkStats(
                hour: calendar.component(.hour, from: period.start),
                averageRate: rate,
                totalBlinks: total,
                recordedMinutes: period.recordedMinutes,
                slot: slot
            )
        }
    }

    public func csv(from startDate: Date, through endDate: Date, calendar: Calendar = .current,
                    token: HistoryExportToken? = nil) throws -> String {
        let start = calendar.startOfDay(for: min(startDate, endDate))
        let end = nextDay(after: max(startDate, endDate), calendar: calendar)
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        let local = DateFormatter()
        local.locale = Locale(identifier: "en_US_POSIX")
        local.calendar = calendar
        local.timeZone = calendar.timeZone
        local.dateFormat = "yyyy-MM-dd,HH:mm"
        var rows = ["bucket_start,local_date,local_time,blinks,valid_seconds,session_id,missing_reason"]
        for record in try loadRecords().filter({ $0.bucketStart >= start && $0.bucketStart < end }) {
            if token?.isCancelled == true { throw CancellationError() }
            rows.append([
                formatter.string(from: record.bucketStart),
                local.string(from: record.bucketStart),
                record.rateSeconds > 0 ? (record.blinks.map(String.init) ?? "") : "",
                record.validSeconds.map { String(format: "%.3f", locale: Locale(identifier: "en_US_POSIX"), $0) } ?? "",
                escapeCSV(record.sessionID ?? ""),
                escapeCSV(record.missingReason ?? (record.rateSeconds == 0 ? "insufficient_tracking" : ""))
            ].joined(separator: ","))
        }
        return rows.joined(separator: "\n") + "\n"
    }

    private func resolvedGrain(
        _ requested: HistoryGrain,
        start: Date,
        end: Date,
        calendar: Calendar
    ) -> HistoryGrain {
        let days = (calendar.dateComponents([.day], from: start, to: end).day ?? 0) + 1
        if requested == .hour, days != 1 { return .day }
        guard requested == .automatic else { return requested }
        if days == 1 { return .hour }
        if days <= 45 { return .day }
        if days <= 210 { return .week }
        return .month
    }

    private func aggregate(
        _ records: [MinuteBlinkRecord],
        from start: Date,
        through end: Date,
        grain: HistoryGrain,
        calendar: Calendar
    ) -> [HistoryPeriod] {
        // report() supplies chronological records. Walk them once even for
        // long, fine-grained reports instead of rescanning for each period.
        var cursor = 0
        func recordsBefore(_ endDate: Date) -> [MinuteBlinkRecord] {
            let first = cursor
            while cursor < records.count && records[cursor].bucketStart < endDate { cursor += 1 }
            return Array(records[first..<cursor])
        }
        let rangeEnd = nextDay(after: end, calendar: calendar)
        var naturalStart = periodStart(containing: start, grain: grain, calendar: calendar)
        var periods: [HistoryPeriod] = []
        while naturalStart < rangeEnd {
            let naturalEnd = nextPeriod(after: naturalStart, grain: grain, calendar: calendar)
            let visibleStart = max(start, naturalStart)
            let visibleEnd = min(rangeEnd, naturalEnd)
            let matching = recordsBefore(visibleEnd)
            periods.append(makePeriod(matching, start: visibleStart, end: visibleEnd, naturalStart: naturalStart, isPartial: visibleStart != naturalStart || visibleEnd != naturalEnd, calendar: calendar))
            naturalStart = naturalEnd
        }
        return periods
    }

    private func makePeriod(
        _ records: [MinuteBlinkRecord],
        start: Date,
        end: Date,
        naturalStart: Date,
        isPartial: Bool,
        calendar: Calendar
    ) -> HistoryPeriod {
        let values = records.compactMap(\.blinks)
        let total = values.isEmpty ? nil : values.reduce(0, +)
        var period = HistoryPeriod(
            start: start,
            end: end,
            naturalStart: naturalStart,
            isPartial: isPartial,
            recordedMinutes: values.count,
            totalBlinks: total,
            averageRate: total.flatMap { weightedRate(total: $0, records: records) },
            recordedDays: Set(records.map { calendar.startOfDay(for: $0.bucketStart) }).count
        )
        period.durationMinutes = records.reduce(0.0) { $0 + $1.rateSeconds } / 60
        return period
    }

    private func periodStart(containing date: Date, grain: HistoryGrain, calendar: Calendar) -> Date {
        switch grain {
        case .week:
            let weekday = calendar.component(.weekday, from: date)
            let daysFromMonday = (weekday + 5) % 7
            return calendar.date(byAdding: .day, value: -daysFromMonday, to: calendar.startOfDay(for: date)) ?? date
        case .month:
            return calendar.date(from: calendar.dateComponents([.year, .month], from: date)) ?? date
        default:
            return calendar.startOfDay(for: date)
        }
    }

    // Some regions skip midnight. Adding one day to 01:00 would include
    // the first hour of the next date in reports and exports.
    private func nextDay(after date: Date, calendar: Calendar) -> Date {
        calendar.dateInterval(of: .day, for: date)?.end ?? calendar.startOfDay(for: date).addingTimeInterval(86_400)
    }

    private func nextPeriod(after date: Date, grain: HistoryGrain, calendar: Calendar) -> Date {
        let component: Calendar.Component
        switch grain {
        case .hour: component = .hour
        case .week: component = .weekOfYear
        case .month: component = .month
        default: return nextDay(after: date, calendar: calendar)
        }
        let next = calendar.date(byAdding: component, value: 1, to: date) ?? date.addingTimeInterval(86_400)
        return grain == .hour ? next : calendar.startOfDay(for: next)
    }

    private func dates(from start: Date, through end: Date, calendar: Calendar) -> [Date] {
        var result: [Date] = []
        var cursor = start
        while cursor <= end {
            result.append(cursor)
            let next = nextDay(after: cursor, calendar: calendar)
            guard next > cursor else { break }
            cursor = next
        }
        return result
    }

    private func loadDecoded() throws -> DecodedHistory {
        guard FileManager.default.fileExists(atPath: fileURL.path) else {
            return DecodedHistory(records: [], isLegacy: false)
        }
        let data = try Data(contentsOf: fileURL)
        if let payload = try? decoder.decode(Payload.self, from: data) {
            return DecodedHistory(records: payload.records, isLegacy: payload.version < 2)
        }
        if let records = decodeWindowsLegacy(data) {
            return DecodedHistory(records: records, isLegacy: true)
        }
        throw HistoryStoreError.unrecognizedFormat
    }

    private static func legacyFormatter(timeZone: TimeZone) -> DateFormatter {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.calendar = Calendar(identifier: .gregorian)
        formatter.timeZone = timeZone
        formatter.dateFormat = "yyyy-MM-dd"
        return formatter
    }

    private func decodeWindowsLegacy(_ data: Data) -> [MinuteBlinkRecord]? {
        guard let value = try? JSONSerialization.jsonObject(with: data),
              let root = value as? [String: Any] else { return nil }
        let days: [String: Any]
        if let value = root["days"] as? [String: Any] {
            days = value
        } else if let date = root["date"] as? String, let history = root["history"] {
            days = [date: history]
        } else {
            return nil
        }

        let dayFormatter = Self.legacyFormatter(timeZone: .current)
        var records: [MinuteBlinkRecord] = []
        for (dayText, rawEntries) in days {
            guard let day = dayFormatter.date(from: dayText), let entries = rawEntries as? [Any] else { continue }
            for (index, raw) in entries.enumerated() {
                guard let entry = raw as? [String: Any] else { continue }
                var seconds: Double?
                if let value = entry["valid_seconds"], !(value is NSNull) {
                    guard let n = value as? NSNumber, CFGetTypeID(n) != CFBooleanGetTypeID(),
                          (0...60).contains(n.doubleValue) else { continue }
                    seconds = LiveBlinkWindow.normalizedExposure(n.doubleValue)
                }
                let missing = (seconds ?? 60) < LiveBlinkWindow.minimumValidSeconds
                var blinks: Int?
                if !missing {
                    guard let n = entry["blinks"] as? NSNumber, CFGetTypeID(n) != CFBooleanGetTypeID(),
                          let count = Int(exactly: n.doubleValue), count >= 0 else { continue }
                    blinks = count
                }
                var minute = min(index, 1439)
                if let time = entry["time"] as? String {
                    let parts = time.split(separator: ":")
                    if parts.count >= 2, let hour = Int(parts[0]), let m = Int(parts[1]),
                       (0..<24).contains(hour), (0..<60).contains(m) { minute = hour * 60 + m }
                } else if let m = entry["minute"] as? NSNumber, (0..<1440).contains(m.intValue) {
                    minute = m.intValue
                }
                let stamp = Calendar.current.date(bySettingHour: minute / 60, minute: minute % 60, second: 0, of: day)
                records.append(MinuteBlinkRecord(bucketStart: stamp ?? day, blinks: blinks,
                                                 validSeconds: seconds, sessionID: "windows-legacy",
                                                 missingReason: missing ? "insufficient_tracking" : nil))
            }
        }
        return records
    }

    private func backupLegacyFileIfNeeded() throws {
        guard !FileManager.default.fileExists(atPath: backupURL.path) else { return }
        try FileManager.default.copyItem(at: fileURL, to: backupURL)
    }

    public func exportCSV(from start: Date, through end: Date, to target: URL,
                          calendar: Calendar = .current, token: HistoryExportToken = HistoryExportToken()) throws {
        guard target.isFileURL, target.pathExtension.lowercased() == "csv",
              target.standardizedFileURL != fileURL.standardizedFileURL else {
            throw CocoaError(.fileWriteInvalidFileName)
        }
        guard !token.isCancelled else { throw CancellationError() }
        let data = try csv(from: start, through: end, calendar: calendar, token: token)
        try publish(Data(("\u{feff}" + data).utf8), to: target, token: token)
    }

    private func publish(_ data: Data, to target: URL, token: HistoryExportToken) throws {
        try Task.checkCancellation()
        guard !token.isCancelled else { throw CancellationError() }
        let files = FileManager.default
        let staging = try files.url(for: .itemReplacementDirectory, in: .userDomainMask,
                                    appropriateFor: target.deletingLastPathComponent(), create: true)
        defer { try? files.removeItem(at: staging) }
        let temporary = staging.appendingPathComponent(target.lastPathComponent)
        try data.write(to: temporary, options: .withoutOverwriting)
        try token.publish {
            try Task.checkCancellation()
            var directory: ObjCBool = false
            if files.fileExists(atPath: target.path, isDirectory: &directory) {
                guard !directory.boolValue else { throw CocoaError(.fileWriteInvalidFileName) }
                _ = try files.replaceItemAt(target, withItemAt: temporary)
            } else {
                try files.moveItem(at: temporary, to: target)
            }
        }
    }

    public func exportSnapshot() -> HistoryStore {
        HistoryStore(storageDirectory: fileURL.deletingLastPathComponent())
    }

    private func escapeCSV(_ original: String) -> String {
        let first = original.drop(while: { $0.isWhitespace }).first
        let value = first.map { "=+-@".contains($0) } == true ? "'" + original : original
        guard value.contains(",") || value.contains("\"") || value.contains("\n") || value.contains("\r") else { return value }
        return "\"\(value.replacingOccurrences(of: "\"", with: "\"\""))\""
    }
}
