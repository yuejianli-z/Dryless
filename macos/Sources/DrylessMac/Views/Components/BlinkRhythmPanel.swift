import DrylessCore
import SwiftUI

/// The session timeline uses the same control, units and scale on both pages.
struct BlinkRhythmPanel: View {
    let records: [MinuteBlinkRecord]
    let language: AppLanguage
    @Binding var window: SessionWindow

    var body: some View {
        let slots = window.count(for: records.count)
        let visible = Array(records.suffix(slots))
        let mean = MinuteStrip.weightedRate(for: visible)
        let valid = visible.filter { MinuteStrip.rate(for: $0) != nil }.count
        let zh = language == .zh
        AppCard(spacing: 12) {
            HStack(spacing: 12) {
                Text(zh ? "眨眼节律" : "Blink rhythm").font(.headline)
                Divider().frame(height: 13)
                HStack(alignment: .firstTextBaseline, spacing: 5) {
                    Text(zh ? "均值" : "Avg").foregroundStyle(.secondary)
                    Text(Formatters.optionalRate(mean))
                        .fontWeight(.semibold)
                    Text(zh ? "次/分" : "/min").foregroundStyle(.secondary)
                }
                .font(.callout.monospacedDigit())
                .accessibilityElement(children: .combine)
                .accessibilityHint(Text(zh ? "合格分钟的眨眼总数 ÷ 总有效时长（分钟）" : "Total blinks per valid minute of observation"))
                Spacer(minLength: 2)
                if let first = visible.first, let last = visible.last {
                    let clock = Formatters.chartClock(L10n.locale(language)).minute(.twoDigits)
                    ViewThatFits(in: .horizontal) {
                        Text(first.bucketStart.formatted(clock) + " – " + last.bucketStart.formatted(clock))
                            .font(.caption.monospacedDigit())
                            .foregroundStyle(.secondary)
                            .fixedSize()
                        Color.clear.frame(width: 0, height: 0)
                    }
                }
                RhythmWindowPicker(window: $window, language: language)
            }
            .lineLimit(1)
            MinuteStripChart(records: records, language: language, slotCount: slots)
                .equatable()
                .frame(height: 128)
                .accessibilityHint(Text(zh ? "最近 \(slots) 分钟 · 有效 \(valid) · 缺失 \(visible.count - valid)\n移动指针查看，点按选定，左右键切换分钟。"
                         : "Last \(slots) min · \(valid) valid · \(visible.count - valid) missing\nHover to inspect, click to select, or use the arrow keys."))
        }
    }
}

struct RhythmWindowPicker: View {
    @Binding var window: SessionWindow
    let language: AppLanguage

    var body: some View {
        let zh = language == .zh
        Picker(zh ? "显示时长" : "Time window", selection: $window) {
            ForEach(SessionWindow.allCases) { option in
                let title = option.title(language: language)
                Text(option == .automatic ? title : title + (zh ? " 分" : " min")).tag(option)
            }
        }
        .labelsHidden()
        .pickerStyle(.segmented)
        .frame(width: 222)
    }
}
