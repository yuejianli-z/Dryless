import DrylessCore
import SwiftUI

struct StatsView: View {
    @ObservedObject var controller: AppController
    @Binding var eligibleReport: UUID?

    @State private var range: StatsRange = .last30Days
    @State private var requestedGrain: HistoryGrain = .automatic
    @State private var startDate = Calendar.current.date(byAdding: .day, value: -29, to: Date()) ?? Date()
    @State private var endDate = Date()
    @State private var reloadTask: Task<Void, Never>?
    @State private var report: HistoryReport?

    var body: some View {
        HiddenScrollerScrollView {
            VStack(alignment: .leading, spacing: 16) {
                if !controller.settingsStore.settings.saveHistory {
                    Label(copy(zh: "历史保存已关闭，本次监测继续计数。",
                               en: "History saving is off. Live counts continue."), systemImage: "eye")
                        .font(.callout)
                        .foregroundStyle(.secondary)
                }
                if controller.cameraFree {
                    Label(copy(zh: "模拟数据 · 每次启动重新生成，不读取个人历史。", en: "New sample data on every launch. Personal history is never read."), systemImage: "chart.bar")
                        .font(.callout).foregroundStyle(.secondary)
                }
                rangeControls
                summaryGrid
                trendPanel
                BlinkRhythmPanel(records: controller.snapshot.recentMinutes, language: controller.language,
                                 window: $controller.rhythmWindow)
                alertSummary
            }
            .padding(16)
            .tint(BrandPalette.accent)
            .environment(\.locale, L10n.locale(controller.language))
            .frame(maxWidth: 1180, alignment: .topLeading)
            .frame(maxWidth: .infinity, alignment: .top)
        }
        .onAppear {
            applyRange(range)
            reload()
        }
        .onDisappear {
            reloadTask?.cancel()
            reloadTask = nil
            eligibleReport = nil
        }
        .onChange(of: range) { _, newValue in
            applyRange(newValue)
            reload()
        }
        .onChange(of: requestedGrain) { _, _ in reload() }
        .onChange(of: controller.historyRevision) { _, _ in reload() }
        .onChange(of: startDate) { _, _ in if range == .custom { reload() } }
        .onChange(of: endDate) { _, _ in if range == .custom { reload() } }
        // The rolling history is capped at 60 records. Its count then stops changing.
        .onChange(of: controller.snapshot.recentMinutes.last?.bucketStart) { _, _ in reload() }
    }

    // Keep the chart visible during a refresh, but never export its previous date range.
    private var exportRange: ClosedRange<Date>? {
        report?.exportRange(isReloading: reloadTask != nil)
    }

    private var rangeControls: some View {
        AppCard(spacing: 12) {
            HStack(spacing: 8) {
                Picker(copy(zh: "时间范围", en: "Range"), selection: $range) {
                    ForEach(StatsRange.allCases) { item in
                        Text(item.title(language: controller.language)).tag(item)
                    }
                }
                .pickerStyle(.segmented)
                .labelsHidden()
                .frame(maxWidth: 430)

                Divider().frame(height: 22)

                Picker(copy(zh: "粒度", en: "Grain"), selection: $requestedGrain) {
                    ForEach(HistoryGrain.allCases) { grain in
                        Text(grainTitle(grain)).tag(grain)
                    }
                }
                .frame(width: 150)

                Spacer(minLength: 0)

                Button {
                    guard let bounds = exportRange else { return }
                    controller.exportHistory(from: bounds.lowerBound, through: bounds.upperBound)
                } label: {
                    Label(L10n.text("export_csv", controller.language), systemImage: "square.and.arrow.up")
                }
                .disabled(controller.exporting || exportRange == nil)
            }

            if range == .custom {
                HStack(spacing: 12) {
                    DatePicker(copy(zh: "开始", en: "From"), selection: $startDate, displayedComponents: .date)
                    DatePicker(copy(zh: "结束", en: "Through"), selection: $endDate, displayedComponents: .date)
                    Spacer()
                }
            }

            switch controller.exportResult {
            case .saved(let name):
                Label(copy(zh: "已导出到 \(name)", en: "Exported to \(name)"), systemImage: "checkmark.circle")
                    .font(.caption)
                    .foregroundStyle(.secondary)
            case .failed(let reason):
                Label(copy(zh: "导出失败。\(reason)", en: "Export failed. \(reason)"), systemImage: "exclamationmark.triangle")
                    .font(.caption)
                    .foregroundStyle(BrandPalette.danger)
            case nil:
                EmptyView()
            }
            if let error = controller.maintenanceError ?? controller.historyError {
                Label(error, systemImage: "exclamationmark.triangle")
                    .font(.caption)
                    .foregroundStyle(BrandPalette.danger)
            }
        }
    }

    private var summaryGrid: some View {
        let summary = report?.summary ?? .empty
        return LazyVGrid(
            columns: Array(repeating: GridItem(.flexible(), spacing: 12), count: 4),
            spacing: 12
        ) {
            StatusTile(
                title: copy(zh: "加权平均", en: "Weighted average"),
                value: Formatters.optionalRate(summary.averageRate),
                unit: copy(zh: "次/分", en: "/min"),
                systemImage: "speedometer",
                tint: BrandPalette.sage
            )
            StatusTile(
                title: copy(zh: "眨眼总数", en: "Total blinks"),
                value: "\(summary.totalBlinks)",
                unit: "",
                systemImage: "eye",
                brandEyeState: controller.menuBarEyeState,
                tint: .primary
            )
            StatusTile(
                title: copy(zh: "记录时长", en: "Recorded time"),
                value: Formatters.oneDecimal(summary.durationMinutes),
                unit: copy(zh: "分钟", en: "min"),
                systemImage: "clock",
                tint: .primary
            )
            StatusTile(
                title: copy(zh: "记录天数", en: "Recorded days"),
                value: "\(summary.recordedDays)",
                unit: copy(zh: "天", en: "days"),
                systemImage: "calendar",
                tint: .primary
            )
        }
        .frame(height: 102)
    }

    private var trendPanel: some View {
        AppCard(spacing: 14) {
            HStack(alignment: .firstTextBaseline) {
                SectionHeader(
                    title: copy(zh: "眨眼频率趋势", en: "Blink-rate trend"),
                    subtitle: trendSubtitle
                )
                Spacer()
                if let grain = report?.grain {
                    Text(copy(zh: "按\(grainTitle(grain))汇总", en: "Grouped by \(grainTitle(grain).lowercased())"))
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }
            }

            HistoryTrendChart(periods: report?.periods ?? [], language: controller.language,
                              average: report?.summary.averageRate) { period in
                guard let grain = report?.grain, grain != .hour else { return }
                startDate = period.start
                endDate = period.end.addingTimeInterval(-1)
                range = .custom
                requestedGrain = grain == .day ? .hour : .day
                reload()
            }
            .equatable()
            .allowsHitTesting(reloadTask == nil)
            .frame(height: 232)
        }
    }

    private var alertSummary: some View {
        AppCard(spacing: 12) {
            HStack {
                SectionHeader(title: L10n.text("alerts_title", controller.language),
                              subtitle: copy(zh: "静音时仍会记录触发事件", en: "Events are counted even when sound is muted"))
                Spacer()
                let recent = controller.snapshot.recentMinutes
                let visible = recent.suffix(controller.rhythmWindow.count(for: recent.count))
                let valid = visible.filter { MinuteStrip.rate(for: $0) != nil }.count
                Text(copy(zh: "有效 \(valid) · 缺失 \(visible.count - valid) 分钟",
                          en: "\(valid) valid · \(visible.count - valid) missing min"))
                    .font(.caption).foregroundStyle(.secondary)
            }
            HStack(spacing: 12) {
                ForEach(AlertLevel.allCases) { level in
                    HStack(spacing: 8) {
                        Image(systemName: level.systemImage)
                            .foregroundStyle(level == .strong ? BrandPalette.warning : .secondary)
                        Text(level.description(for: controller.language)).lineLimit(1)
                        Spacer(minLength: 3)
                        Text("\(controller.alertCounts[level, default: 0])")
                            .fontWeight(.semibold).monospacedDigit()
                    }
                    .font(.subheadline)
                    .padding(.horizontal, 11)
                    .frame(maxWidth: .infinity, minHeight: 36)
                    .background(Color.secondary.opacity(0.055), in: RoundedRectangle(cornerRadius: 7))
                }
            }
        }
    }

    private var trendSubtitle: String {
        guard let report else { return L10n.text("stats_empty", controller.language) }
        let dateStyle = Date.FormatStyle().year().month().day().locale(L10n.locale(controller.language))
        let start = report.startDate.formatted(dateStyle)
        let end = report.endDate.formatted(dateStyle)
        let missing = report.missingRecords
        let recorded = report.summary.recordedMinutes
        return copy(
            zh: "\(start) – \(end) · 有记录 \(recorded) 分钟 · 缺测 \(missing) 分钟",
            en: "\(start) – \(end) · \(recorded) recorded minutes · \(missing) missing"
        )
    }

    private func applyRange(_ range: StatsRange) {
        let calendar = Calendar.current
        let today = calendar.startOfDay(for: Date())
        switch range {
        case .last30Days:
            startDate = calendar.date(byAdding: .day, value: -29, to: today) ?? today
            endDate = today
        case .currentYear:
            startDate = calendar.date(from: calendar.dateComponents([.year], from: today)) ?? today
            let nextYear = calendar.date(byAdding: .year, value: 1, to: startDate) ?? today
            endDate = calendar.date(byAdding: .day, value: -1, to: nextYear) ?? today
        case .all, .custom:
            break
        }
    }

    private func reload() {
        reloadTask?.cancel()
        eligibleReport = nil
        let all = range == .all
        let (start, end, grain) = (startDate, endDate, requestedGrain)
        reloadTask = Task { @MainActor in
            guard !Task.isCancelled else { return }
            // A cancelled request must not enable export while its successor is running.
            defer { if !Task.isCancelled { reloadTask = nil } }
            do {
                let result = try await controller.readHistory { store in
                    let bounds = all ? try store.dateBounds() : nil
                    return try store.report(from: bounds?.lowerBound ?? start,
                                            through: bounds?.upperBound ?? end, grain: grain)
                }
                guard !Task.isCancelled else { return }
                if all {
                    startDate = result.startDate
                    endDate = result.endDate
                }
                report = result
                controller.historyError = nil
                eligibleReport = result.summary.validSeconds >= 20 * 60 ? UUID() : nil
            } catch {
                guard !Task.isCancelled else { return }
                report = nil
                controller.historyError = error.localizedDescription
            }
        }
    }

    private func grainTitle(_ grain: HistoryGrain) -> String {
        switch (grain, controller.language) {
        case (.automatic, .en): return "Automatic"
        case (.hour, .en): return "Hour"
        case (.day, .en): return "Day"
        case (.week, .en): return "Week"
        case (.month, .en): return "Month"
        case (.automatic, .zh): return "自动"
        case (.hour, .zh): return "小时"
        case (.day, .zh): return "天"
        case (.week, .zh): return "周"
        case (.month, .zh): return "月"
        }
    }

    private func copy(zh: String, en: String) -> String {
        controller.language == .zh ? zh : en
    }
}

private enum StatsRange: String, CaseIterable, Identifiable {
    case last30Days
    case currentYear
    case all
    case custom

    var id: String { rawValue }

    func title(language: AppLanguage) -> String {
        switch (self, language) {
        case (.last30Days, .en): return "30 Days"
        case (.currentYear, .en): return "This Year"
        case (.all, .en): return "All"
        case (.custom, .en): return "Custom"
        case (.last30Days, .zh): return "30 天"
        case (.currentYear, .zh): return "今年"
        case (.all, .zh): return "全部"
        case (.custom, .zh): return "自定义"
        }
    }
}
