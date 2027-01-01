import DrylessCore
import SwiftUI

struct RateRingView: View {
    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    var rate: Double?
    var alertLevel: AlertLevel?
    var size: CGFloat = 128
    var visible = true

    private var progress: Double {
        min(1, max(0, (rate ?? 0) / 40.0))
    }

    var body: some View {
        ZStack {
            Circle()
                .stroke(.quaternary, lineWidth: lineWidth)
            Circle()
                .trim(from: 0, to: progress)
                .stroke(color, style: StrokeStyle(lineWidth: lineWidth, lineCap: .round))
                .rotationEffect(.degrees(-90))
                .animation(visible && scenePhase == .active && !reduceMotion && rate != nil ? .easeOut(duration: 0.2) : nil, value: progress)

            VStack(spacing: 2) {
                Text(Formatters.optionalRate(rate))
                    .monospacedDigit()
                    .font(.system(size: size * 0.22, weight: .bold, design: .rounded))
                Text("/min")
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
        }
        .frame(width: size, height: size)
        .accessibilityElement(children: .combine)
    }

    private var lineWidth: CGFloat {
        max(8, size * 0.09)
    }

    private var color: Color {
        guard let rate else { return .secondary }
        if alertLevel != nil { return BrandPalette.warning }
        return BrandPalette.rate(rate)
    }
}

struct HistoryTrendChart: View, Equatable {
    var periods: [HistoryPeriod]
    var language: AppLanguage
    var average: Double?
    var expand: (HistoryPeriod) -> Void
    @State private var selection: Int?

    static func == (lhs: Self, rhs: Self) -> Bool {
        lhs.language == rhs.language && lhs.periods == rhs.periods && lhs.average == rhs.average
    }

    var body: some View {
        if periods.allSatisfy({ $0.averageRate == nil }) {
            EmptyChartState(
                icon: "chart.xyaxis.line",
                text: language == .zh ? "所选范围暂无有效记录" : "No valid records in this range"
            )
        } else {
            VStack(spacing: 8) {
                selectedSummary
                GeometryReader { proxy in
                    chart(size: proxy.size)
                        .contentShape(Rectangle())
                        .gesture(
                            DragGesture(minimumDistance: 0).onEnded { value in
                                let fraction = min(0.999, max(0, value.location.x / max(1, proxy.size.width)))
                                selection = min(periods.count - 1, Int(fraction * CGFloat(periods.count)))
                            }
                        )
                }
                labels
            }
            .onChange(of: periods) { _, _ in selection = nil }
            .focusable()
            .focusEffectDisabled()
            .onMoveCommand { direction in
                switch direction {
                case .left: selection = max(0, selectedIndex - 1)
                case .right: selection = min(periods.count - 1, selectedIndex + 1)
                default: break
                }
            }
        }
    }

    private func chart(size: CGSize) -> some View {
        let plot = CGRect(x: 12, y: 12, width: max(1, size.width - 24), height: max(1, size.height - 24))
        let maximum = max(1, periods.map { $0.durationMinutes }.max() ?? 1)
        let radius = min(12, max(2.5, plot.width / CGFloat(periods.count) * 0.45))
        let ceiling = max(30, periods.lazy.compactMap { $0.averageRate }.max() ?? 30)

        return Canvas { context, _ in
            let bandTop = plot.maxY - CGFloat(20 / ceiling) * plot.height
            let bandBottom = plot.maxY - CGFloat(15 / ceiling) * plot.height
            context.fill(
                Path(CGRect(x: plot.minX, y: bandTop, width: plot.width, height: max(1, bandBottom - bandTop))),
                with: .color(BrandPalette.sage.opacity(0.10))
            )

            for rate in [10.0, 20.0, 30.0] where rate <= ceiling {
                let y = plot.maxY - CGFloat(rate / ceiling) * plot.height
                var grid = Path()
                grid.move(to: CGPoint(x: plot.minX, y: y))
                grid.addLine(to: CGPoint(x: plot.maxX, y: y))
                context.stroke(grid, with: .color(.secondary.opacity(0.18)), style: StrokeStyle(lineWidth: 1, dash: [3, 4]))
            }

            if let average {
                let y = plot.maxY - CGFloat(average / ceiling) * plot.height
                var line = Path()
                line.move(to: CGPoint(x: plot.minX, y: y))
                line.addLine(to: CGPoint(x: plot.maxX, y: y))
                context.stroke(line, with: .color(.secondary), style: StrokeStyle(lineWidth: 1, dash: [5, 4]))
            }
            for (index, period) in periods.enumerated() {
                let x = plot.minX + (CGFloat(index) + 0.5) / CGFloat(periods.count) * plot.width
                let y = plot.maxY - CGFloat((period.averageRate ?? 0) / ceiling) * plot.height
                let r = max(2, radius * sqrt(period.durationMinutes / maximum))
                let bounds = CGRect(x: x - r, y: y - r, width: r * 2, height: r * 2)
                let bubble = Path(ellipseIn: bounds)
                if let rate = period.averageRate {
                    context.fill(bubble, with: .color(BrandPalette.rate(rate)))
                } else {
                    context.stroke(bubble, with: .color(.secondary), lineWidth: 1)
                }
                if index == selectedIndex {
                    context.stroke(Path(ellipseIn: bounds.insetBy(dx: -2, dy: -2)),
                                   with: .color(BrandPalette.accent), lineWidth: 1.5)
                }
            }
        }
    }

    private var labels: some View {
        HStack {
            Text(periodLabel(periods.first))
            Spacer()
            Text(language == .zh ? "气泡大小表示时长 · 虚线表示平均值" : "Bubble size shows time · Dashed line shows average")
            Spacer()
            Text(periodLabel(periods.last))
        }
        .font(.caption2)
        .foregroundStyle(.secondary)
    }

    private var selectedIndex: Int {
        if let selection {
            return min(periods.count - 1, max(0, selection))
        }
        return periods.lastIndex(where: { $0.averageRate != nil }) ?? 0
    }

    private var selectedSummary: some View {
        let period = periods[selectedIndex]
        return HStack(spacing: 12) {
            Text(detailPeriodLabel(period))
                .fontWeight(.medium)
            if period.isPartial {
                Text(language == .zh ? "部分周期" : "Partial period")
                    .foregroundStyle(.secondary)
            }
            Spacer()
            Text(period.averageRate.map { "\(Formatters.rate($0)) /min" } ?? "-")
            Text(language == .zh ? "\(Formatters.rate(period.durationMinutes)) 分钟" : "\(Formatters.rate(period.durationMinutes)) min")
            if let blinks = period.totalBlinks {
                Text(language == .zh ? "\(blinks) 次" : (blinks == 1 ? "1 blink" : "\(blinks) blinks"))
            } else {
                Text(language == .zh ? "无记录" : "No record")
            }
            Text(language == .zh ? "\(period.recordedDays) 天" : (period.recordedDays == 1 ? "1 day" : "\(period.recordedDays) days"))
            if period.end.timeIntervalSince(period.start) > 3600 {
                Button(language == .zh ? "展开" : "Explore") { expand(period) }
                    .controlSize(.small)
            }
        }
        .font(.caption.monospacedDigit())
        .foregroundStyle(period.averageRate == nil ? .secondary : .primary)
        .padding(.horizontal, 10)
        .frame(height: 30)
        .background(Color.secondary.opacity(0.055), in: RoundedRectangle(cornerRadius: 6, style: .continuous))
    }

    private func detailPeriodLabel(_ period: HistoryPeriod) -> String {
        if Calendar.current.isDate(period.start, inSameDayAs: period.end.addingTimeInterval(-1)) {
            if Calendar.current.component(.hour, from: period.start) != 0 || period.end.timeIntervalSince(period.start) <= 3_600 {
                let label = period.start.formatted(.dateTime.month().day().hour(.twoDigits(amPM: .omitted)).locale(L10n.locale(language)))
                guard periods.count == 25 else { return label }
                let offset = Calendar.current.timeZone.secondsFromGMT(for: period.start) / 60
                let sign = offset < 0 ? "-" : "+"
                return label + String(format: " (UTC%@%02d:%02d)", sign, abs(offset) / 60, abs(offset) % 60)
            }
            return period.start.formatted(.dateTime.year().month().day().locale(L10n.locale(language)))
        }
        let start = period.start.formatted(.dateTime.month().day().locale(L10n.locale(language)))
        let end = period.end.addingTimeInterval(-1).formatted(.dateTime.month().day().locale(L10n.locale(language)))
        return "\(start) – \(end)"
    }

    private func periodLabel(_ period: HistoryPeriod?) -> String {
        guard let period else { return "" }
        let first = periods.first?.start ?? period.start
        let last = periods.last?.end ?? period.end
        if period.end.timeIntervalSince(period.start) <= 3600 &&
            Calendar.current.isDate(first, inSameDayAs: last.addingTimeInterval(-1)) {
            return period.start.formatted(.dateTime.hour(.twoDigits(amPM: .omitted)).locale(L10n.locale(language)))
        }
        return period.start.formatted(.dateTime.month(.abbreviated).day().locale(L10n.locale(language)))
    }
}

struct MinuteStripChart: View, Equatable {
    var records: [MinuteBlinkRecord]
    var language: AppLanguage
    var showsValidityDetail = true
    var emptyText: String? = nil
    var slotCount: Int = 30
    @State private var selection: Int?

    static func == (lhs: Self, rhs: Self) -> Bool {
        lhs.slotCount == rhs.slotCount && lhs.language == rhs.language &&
        lhs.showsValidityDetail == rhs.showsValidityDetail && lhs.emptyText == rhs.emptyText &&
        lhs.records == rhs.records
    }

    private var plottedRecords: [MinuteBlinkRecord?] {
        let visible = Array(records.suffix(slotCount))
        return Array(repeating: nil, count: slotCount - visible.count) + visible.map(Optional.some)
    }

    private func rate(for record: MinuteBlinkRecord?) -> Double? {
        guard let record, let blinks = record.blinks else { return nil }
        let validSeconds = max(LiveBlinkWindow.minimumValidSeconds, record.validSeconds ?? 60)
        return Double(blinks) * 60 / validSeconds
    }

    var body: some View {
        if records.isEmpty {
            EmptyChartState(
                icon: "chart.bar.xaxis",
                text: emptyText ?? (language == .zh ? "完成首个有效分钟后显示" : "Appears after the first valid minute")
            )
        } else {
            let slots = plottedRecords
            let rates = slots.map { rate(for: $0) }
            let ceiling = max(30, rates.compactMap { $0 }.max() ?? 30)
            VStack(spacing: 8) {
                GeometryReader { proxy in
                    let slotWidth = proxy.size.width / CGFloat(slotCount)
                    let gap = min(3, slotWidth * 0.3)
                    let barWidth = max(0, slotWidth - gap + gap / CGFloat(slotCount))
                    HStack(alignment: .bottom, spacing: gap) {
                        ForEach(slots.indices, id: \.self) { index in
                            RoundedRectangle(cornerRadius: min(2, barWidth / 2))
                                .fill(rates[index].map(BrandPalette.rate) ?? Color.secondary.opacity(0.16))
                                .frame(
                                    width: barWidth,
                                    height: barHeight(rate: rates[index], ceiling: ceiling, available: proxy.size.height)
                                )
                                .overlay(alignment: .bottom) {
                                    if selectedIndex == index {
                                        Rectangle()
                                            .fill(Color.primary.opacity(0.8))
                                            .frame(height: 2)
                                    }
                                }
                        }
                    }
                    .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .bottomLeading)
                    .contentShape(Rectangle())
                    .gesture(
                        DragGesture(minimumDistance: 0).onEnded { value in
                            let fraction = min(0.999, max(0, value.location.x / max(1, proxy.size.width)))
                            selection = min(slotCount - 1, Int(fraction * CGFloat(slotCount)))
                        }
                    )
                }

                selectedDetail(record: slots[selectedIndex], rate: rates[selectedIndex])
            }
            .focusable()
            .onMoveCommand { direction in
                if direction == .left { selection = max(0, selectedIndex - 1) }
                if direction == .right { selection = min(slotCount - 1, selectedIndex + 1) }
            }
            .onChange(of: slotCount) { _, _ in selection = nil }
        }
    }

    private var selectedIndex: Int {
        min(slotCount - 1, max(0, selection ?? (slotCount - 1)))
    }

    @ViewBuilder
    private func selectedDetail(record: MinuteBlinkRecord?, rate: Double?) -> some View {
        Group {
            if let record {
                HStack(spacing: 10) {
                    Text(record.bucketStart.formatted(.dateTime.hour(.twoDigits(amPM: .omitted)).minute(.twoDigits).locale(L10n.locale(language))))
                    Spacer()
                    Text(rate.map { "\(Formatters.rate($0)) /min" } ?? (language == .zh ? "缺失" : "Missing"))
                    if let blinks = record.blinks {
                        Text(language == .zh ? "\(blinks) 次" : (blinks == 1 ? "1 blink" : "\(blinks) blinks"))
                    }
                    if showsValidityDetail, let validSeconds = record.validSeconds {
                        Text(language == .zh
                            ? "\(Int(validSeconds)) 秒有效"
                            : "\(Int(validSeconds)) s valid")
                    }
                }
            } else {
                HStack {
                    Text(language == .zh ? "过去 \(slotCount) 分钟" : "Past \(slotCount) minutes")
                    Spacer()
                    Text(language == .zh ? "该分钟无记录" : "No record for this minute")
                }
            }
        }
        .font(.caption2.monospacedDigit())
        .foregroundStyle(.secondary)
    }

    private func barHeight(rate: Double?, ceiling: Double, available: CGFloat) -> CGFloat {
        guard let rate else { return 4 }
        return max(5, CGFloat(max(0, rate) / ceiling) * available)
    }

}

struct EmptyChartState: View {
    var icon: String
    var text: String

    var body: some View {
        VStack(spacing: 8) {
            Image(systemName: icon)
                .font(.title3)
                .foregroundStyle(.tertiary)
            Text(text)
                .font(.caption)
                .foregroundStyle(.secondary)
                .multilineTextAlignment(.center)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(Color.secondary.opacity(0.045), in: RoundedRectangle(cornerRadius: 7, style: .continuous))
    }
}
