"""Opt-in, session-only readings from the current detection sample."""
import math

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout

import config
import theme as T


_QUALITY = {
    "ok": ("眼区清晰", "Eyes clear"),
    "landmarks": ("眼部定位不足", "Eye points missing"),
    "pose": ("角度过大", "Steep angle"),
    "contrast": ("眼区对比不足", "Low contrast"),
    "crop": ("眼区不完整", "Partial eye area"),
    "unavailable": ("眼区未评估", "Eyes unverified"),
}
_DECISION = {
    "open": ("睁眼", "Open"),
    "closed": ("闭合中", "Closing"),
    "opening": ("睁开中", "Opening"),
    "resting": ("双眼已闭合", "Eyes closed"),
    "unknown": ("眼部状态未确认", "Eyes uncertain"),
    "calibrating": ("正在校准", "Calibrating"),
}
_PRESENCE = {
    "person": ("在场，未见正脸", "Present, no face"),
    "away": ("未检测到人", "No person"),
    "checking": ("确认在场状态", "Checking presence"),
}


def readings(state):
    """Keep instantaneous eye decisions separate from the filtered status bar."""
    lang = 0 if config.LANGUAGE == "zh" else 1
    face = state.get("face")
    quality = state.get("eye_quality")
    if face:
        detail = _QUALITY.get(quality, _QUALITY["unavailable"])[lang]
        location = ("人脸已定位 · ", "Face · ")[lang] + detail
    else:
        location = ("未定位到人脸", "No face")[lang] if face is False else "—"
    hz = state.get("mesh_hz")
    rate = f"{hz:.0f} Hz" if hz and math.isfinite(hz) and hz > 0 else "—"
    scores = state.get("eye_scores") if face and quality == "ok" else None
    if scores is not None and len(scores) == 2 and all(0 <= v <= 1 for v in scores):
        left, right = (f"{v:.0%}".rjust(4, "\u2007") for v in scores)
    else:
        left = right = "—"
    pair = (f"左 {left}    右 {right}", f"L {left}    R {right}")[lang]
    eye = state.get("eye_state")
    if eye == "absent":
        decision = _PRESENCE.get(state.get("presence"), _PRESENCE["checking"])[lang]
    elif eye == "open" and state.get("side_view"):
        decision = ("侧视 · 睁眼", "Side gaze · Open")[lang]
    else:
        decision = _DECISION.get(eye, ("—", "—"))[lang]
    total = state.get("total", "—")
    count = (f"本次眨眼 {total} 次", f"{total} blink" if total == 1 else f"{total} blinks")[lang]
    return ((location, rate), (("睁眼分数", "Open score")[lang], pair), (decision, count))


class EyeDiagnostics(QFrame):
    """Three aligned rows below the image, updated on detector events only."""

    def __init__(self, height):
        super().__init__()
        self.setFixedHeight(height)
        self.setObjectName("EyeDiagnostics")
        self.setStyleSheet(f"QFrame#EyeDiagnostics{{background:{T.TIP_BG};border:none;"
                           f"border-radius:{T.R_CARD}px;}}")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 10, 16, 10)
        layout.setSpacing(2)
        self.cells = []
        for source in ("MediaPipe", "Intel", "Dryless"):
            row = []
            line = QHBoxLayout()
            line.setSpacing(10)
            layout.addLayout(line)
            for j, value in enumerate((source, "", "")):
                label = QLabel(value)
                label.setTextFormat(Qt.TextFormat.PlainText)
                label.setFont(T.tabular_font(13, 600 if j == 0 else 500))
                color = (T.BRAND, T.C_TEXT, T.C_TEXT2)[j]
                label.setStyleSheet(f"color:{color};background:transparent;border:none;")
                if j == 0:
                    label.setFixedWidth(label.fontMetrics().horizontalAdvance("MediaPipe") + 2)
                if j == 1:
                    label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
                if j == 2:
                    label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                line.addWidget(label, int(j == 1))
                row.append(label)
            self.cells.append(row)

    def set_readings(self, state):
        for row, values in zip(self.cells, readings(state)):
            for label, value in zip(row[1:], values):
                if label.text() != value:
                    label.setText(value)
