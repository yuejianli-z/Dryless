import DrylessCore
import SwiftUI

struct RateRingView: View {
    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    var rate: Double?
    var language: AppLanguage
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

            // A valid zero has no arc. Keep its start cap visible, unlike missing data.
            if rate == 0 {
                Circle().fill(color)
                    .frame(width: lineWidth, height: lineWidth)
                    .offset(y: -size / 2)
            }

            VStack(spacing: 2) {
                // Anchor the decimal across 9.9 → 10.0 without a visible leading zero.
                Text("00.0")
                    .hidden()
                    .accessibilityHidden(true)
                    .overlay(alignment: rate == nil ? .center : .trailing) {
                        Text(Formatters.optionalRate(rate))
                            .fixedSize()
                    }
                    .font(.system(size: size * 0.22, weight: .bold, design: .rounded).monospacedDigit())
                Text(language == .zh ? "次/分" : "/min")
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
        }
        .frame(width: size, height: size)
        .accessibilityElement(children: .combine)
    }

    private var lineWidth: CGFloat {
        max(5, size * 0.058)
    }

    private var color: Color {
        guard let rate else { return .secondary }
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
            Text(period.averageRate.map { Formatters.rate($0) + (language == .zh ? " 次/分" : " /min") } ?? "-")
            Text(language == .zh ? "\(Formatters.oneDecimal(period.durationMinutes)) 分钟" : "\(Formatters.oneDecimal(period.durationMinutes)) min")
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
                let label = period.start.formatted(Formatters.chartClock(L10n.locale(language)).month().day())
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
            return period.start.formatted(Formatters.chartClock(L10n.locale(language)))
        }
        return period.start.formatted(.dateTime.month(.abbreviated).day().locale(L10n.locale(language)))
    }
}

struct RateLegend: View {
    var language: AppLanguage

    var body: some View {
        let maximum = RateScale.stops.last!
        let stops = RateScale.stops.map { rate in
            Gradient.Stop(color: BrandPalette.rate(rate), location: rate / maximum)
        }
        HStack(spacing: 5) {
            Text("0")
            Capsule()
                .fill(LinearGradient(stops: stops, startPoint: .leading, endPoint: .trailing))
                .frame(maxWidth: 88, maxHeight: 4)
            Text(language == .zh ? "\(Int(maximum))+ 次/分" : "\(Int(maximum))+ /min")
            Spacer(minLength: 3)
            Circle().strokeBorder(.secondary, lineWidth: 1).frame(width: 7, height: 7)
            Text(language == .zh ? "缺失" : "Missing")
        }
        .font(.caption2.monospacedDigit())
        .foregroundStyle(.secondary)
        .accessibilityElement(children: .combine)
    }
}

struct MinuteStripChart: View, Equatable {
    /// The entire recent session supplies a shared vertical scale for every window.
    var records: [MinuteBlinkRecord]
    var language: AppLanguage
    var slotCount: Int = 30
    @State private var selection: Int?
    @State private var hover: Int?
    @FocusState private var focused: Bool
    @Environment(\.colorScheme) private var scheme
    @Environment(\.accessibilityDifferentiateWithoutColor) private var differentiate

    static func == (lhs: Self, rhs: Self) -> Bool {
        lhs.slotCount == rhs.slotCount && lhs.language == rhs.language &&
        lhs.records == rhs.records
    }

    private var plottedRecords: [MinuteBlinkRecord?] {
        let visible = Array(records.suffix(slotCount))
        return Array(repeating: nil, count: slotCount - visible.count) + visible.map(Optional.some)
    }

    var body: some View {
        if records.isEmpty {
            EmptyChartState(
                icon: "chart.xyaxis.line",
                text: language == .zh ? "记录满 1 分钟后显示" : "Appears after one recorded minute"
            )
        } else {
            let slots = plottedRecords
            let rates = slots.map(MinuteStrip.rate)
            let ceiling = MinuteStrip.ceiling(for: records)
            let inspected = hover ?? selection ?? slotCount - 1
            let active = min(slotCount - 1, max(0, inspected))
            VStack(spacing: 5) {
                GeometryReader { proxy in
                    Canvas { context, size in
                        draw(in: &context, width: size.width, rates: rates, ceiling: ceiling, active: active)
                    }
                    .contentShape(Rectangle())
                    .onContinuousHover { phase in
                        if case .active(let point) = phase {
                            hover = MinuteStrip.index(at: point.x, width: proxy.size.width, slots: slotCount)
                        } else {
                            hover = nil
                        }
                    }
                    .gesture(DragGesture(minimumDistance: 0)
                        .onChanged { value in
                            focused = true
                            let index = MinuteStrip.index(at: value.location.x, width: proxy.size.width, slots: slotCount)
                            selection = index
                            hover = nil
                        })
                }
                HStack(spacing: 12) {
                    selectedDetail(record: slots[active], rate: rates[active])
                    Spacer(minLength: 0)
                    RateLegend(language: language).frame(width: 205)
                }
                .frame(height: 18)
            }
            .focusable()
            .focused($focused)
            .focusEffectDisabled()
            .onMoveCommand { direction in
                if direction == .left { step(-1, from: active) }
                if direction == .right { step(1, from: active) }
            }
            .accessibilityElement(children: .ignore)
            .accessibilityLabel(language == .zh ? "眨眼节律，最近 \(slotCount) 分钟" : "Blink rhythm, last \(slotCount) minutes")
            .accessibilityValue(accessibleReading(record: slots[active], rate: rates[active]))
            .accessibilityAdjustableAction { direction in
                step(direction == .increment ? 1 : -1, from: active)
            }
            .onChange(of: slotCount) { _, _ in selection = nil; hover = nil }
        }
    }

    private func step(_ direction: Int, from index: Int) {
        hover = nil
        selection = min(slotCount - 1, max(0, index + direction))
    }

    private func draw(in context: inout GraphicsContext, width: CGFloat,
                      rates: [Double?], ceiling: Double, active: Int) {
        let pitch = width / CGFloat(slotCount)
        let bottom: CGFloat = 68
        let span: CGFloat = 62
        let primary = scheme == .dark ? Color.white : Color.black
        func point(_ i: Int) -> CGPoint {
            let ratio = MinuteStrip.normalizedHeight(rate: rates[i] ?? 0, ceiling: ceiling)
            return CGPoint(x: (CGFloat(i) + 0.5) * pitch, y: bottom - span * ratio)
        }
        func disk(_ p: CGPoint, _ radius: CGFloat) -> Path {
            Path(ellipseIn: CGRect(x: p.x - radius, y: p.y - radius,
                                   width: 2 * radius, height: 2 * radius))
        }
        for division in 0...3 {
            let y = bottom - span * CGFloat(division) / 3
            var guide = Path()
            guide.move(to: CGPoint(x: 0, y: y))
            guide.addLine(to: CGPoint(x: width, y: y))
            context.stroke(guide, with: .color(primary.opacity(division == 0 ? 0.13 : 0.09)),
                           style: StrokeStyle(lineWidth: 0.7, dash: division == 0 ? [] : [2, 4]))
        }

        let thickness = min(15, pitch * 0.60)
        for i in rates.indices where rates[i] != nil {
            let p = point(i)
            let box = CGRect(x: p.x - thickness / 2, y: p.y - 2, width: thickness, height: bottom - p.y + 4)
            context.fill(Path(roundedRect: box, cornerRadius: 2), with: .color(primary.opacity(i == active ? 0.34 : 0.19)))
        }

        let radius: CGFloat = pitch >= 20 ? 3.35 : 2.45
        for i in rates.indices {
            let selected = active == i
            let p = point(i)
            let r = selected ? radius + 0.65 : radius
            let cap = CGRect(x: p.x - thickness / 2, y: p.y - 2, width: thickness, height: 4)
            let barMark = rates[i] != nil
            if selected {
                var rule = Path()
                rule.move(to: CGPoint(x: p.x, y: 0))
                rule.addLine(to: CGPoint(x: p.x, y: bottom + 5))
                context.stroke(rule, with: .color(primary.opacity(0.27)), style: StrokeStyle(lineWidth: 1, dash: [2, 3]))
                let clearance = min(p.x, width - p.x, p.y) - 0.55
                let extensionX = max(0, min(1.6, clearance - thickness / 2))
                let highlight = barMark
                    ? Path(roundedRect: cap.insetBy(dx: -extensionX, dy: -1.6), cornerRadius: 3.6)
                    : disk(p, min(r + 1.8, max(r, clearance)))
                context.stroke(highlight, with: .color(primary.opacity(focused ? 0.95 : 0.65)), lineWidth: 1)
            }
            guard let rate = rates[i] else {
                context.stroke(disk(p, r), with: .color(primary.opacity(0.55)), lineWidth: 1.15)
                continue
            }
            let mark = Path(roundedRect: cap, cornerRadius: 2)
            context.fill(mark, with: .color(BrandPalette.rate(rate)))
            if differentiate || scheme == .light {
                context.stroke(mark, with: .color(primary.opacity(differentiate ? 0.65 : 0.2)), lineWidth: 0.8)
            }

            // Use one baseline at every density, without reducing the height of the plot.
            let dense = pitch < 18
            let ink = primary.opacity(selected ? 1 : (scheme == .dark ? 0.78 : 0.74))
            func resolve(_ text: String) -> GraphicsContext.ResolvedText {
                context.resolve(Text(text)
                    .font(.system(size: dense ? 10 : 11.5, weight: selected ? .bold : .medium).monospacedDigit())
                    .fontWidth(dense ? .condensed : .standard).foregroundColor(ink))
            }
            let available = max(1, pitch - (pitch < 12 ? 1.8 : 2.5))
            let proposed = resolve(MinuteStrip.label(rate: rate, columnWidth: pitch))
            let label = proposed.measure(in: CGSize(width: 200, height: 30)).width <= available
                ? proposed : resolve(MinuteStrip.integerLabel(rate))
            let size = label.measure(in: CGSize(width: 200, height: 30))
            var inkContext = context
            inkContext.translateBy(x: p.x, y: 86)
            inkContext.scaleBy(x: min(1, available / max(1, size.width)), y: 1)
            inkContext.draw(label, at: .zero)
        }
    }

    private func timestamp(_ record: MinuteBlinkRecord) -> String {
        record.bucketStart.formatted(Formatters.chartClock(L10n.locale(language)).minute(.twoDigits))
    }

    private func accessibleReading(record: MinuteBlinkRecord?, rate: Double?) -> String {
        let time = record.map(timestamp) ?? ""
        guard let rate else { return time + (language == .zh ? " 缺失" : " Missing") }
        return time + " " + Formatters.rate(rate) + (language == .zh ? " 次/分" : " per minute")
    }

    private func selectedDetail(record: MinuteBlinkRecord?, rate: Double?) -> some View {
        HStack(spacing: 9) {
            if let record {
                Text(timestamp(record)).foregroundStyle(.secondary)
            }
            Text(rate.map { Formatters.rate($0) + (language == .zh ? " 次/分" : " /min") }
                    ?? (language == .zh ? "缺失" : "Missing"))
                .fontWeight(.semibold)
            if let record, rate != nil, let blinks = record.blinks {
                Text(language == .zh ? "\(blinks) 次" : (blinks == 1 ? "1 blink" : "\(blinks) blinks"))
                    .foregroundStyle(.secondary)
                if let seconds = record.validSeconds {
                    Text(language == .zh ? "\(Int(seconds)) 秒有效" : "\(Int(seconds)) s valid")
                        .foregroundStyle(.secondary)
                }
            }
        }
        .font(.caption.monospacedDigit())
        .lineLimit(1)
        .minimumScaleFactor(0.8)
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
