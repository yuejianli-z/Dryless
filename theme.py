"""Dryless design tokens."""

from PyQt6.QtGui import QColor, QFont

BRAND = "#37695E"
SUCCESS = "#367361"
BRAND_DIM = "rgba(63,108,86,25)"
BRAND_MID = "#37695E"
BRAND_HOVER = "#29594F"
CONTROL_BORDER = "#D3DEDB"
CONTROL_FOCUS = "#56877B"
BRAND_SOFT = "#E3EFEB"

ALERT_LEVELS = [
    {"c": "#876729", "bg": "rgba(212,160,32,36)", "label": "Mild", "sec": "8s"},
    {"c": "#985732", "bg": "rgba(201,104,32,36)", "label": "Moderate", "sec": "13s"},
    {"c": "#A24C42", "bg": "rgba(192,68,40,36)", "label": "Strong", "sec": "18s"},
]


def alert_levels():
    """Return alert level metadata with labels translated to current language."""
    from i18n import t

    keys = ["alert_l0", "alert_l1", "alert_l2"]
    import config
    return [dict(lvl, label=t(keys[i]), sec=f"{config.NO_BLINK_ALERT_SEC + i * config.ALERT_INTERVAL_SEC}s" + ("+" if i == 2 else "")) for i, lvl in enumerate(ALERT_LEVELS)]


S_BG = "#EDF2F0"
S_BORDER = "#E3EBE7"
S_TEXT = "#294B43"
S_TEXT_DIM = "#556761"
S_HOVER = "#E5ECE9"
S_ACTIVE = "#DCE9E4"

C_BG = "#F4F7F5"
C_SURFACE = "#EFF4F2"
C_BORDER = "#E3EBE8"
C_TEXT = "#202C2A"
C_TEXT2 = "#53635F"
C_TEXT3 = "#5B6C67"
C_CARD = "#FDFEFD"
C_TITLEBAR = "#F4F7F5"

WARN = "#88622D"
DANGER = "#A04F44"

R_WINDOW = 18
R_CARD = 16
R_SM = 8
R_XS = 6

FONT_UI = "Dryless Sans"
FONT_FB = ["Microsoft YaHei UI", "Dryless CJK", "PingFang SC", "Segoe UI", "sans-serif"]
FONT_MONO = "Consolas"


def qc(hex_str: str) -> QColor:
    return QColor(hex_str)


def qc_alpha(hex_str: str, alpha: int) -> QColor:
    c = QColor(hex_str)
    c.setAlpha(alpha)
    return c


def rgba(hex_str: str, alpha_f: float) -> str:
    h = hex_str.lstrip("#")
    r = int(h[0:2], 16)
    g = int(h[2:4], 16)
    b = int(h[4:6], 16)
    a = max(0.0, min(1.0, float(alpha_f)))
    return f"rgba({r},{g},{b},{a:.3f})"

ICON_BG = "#E8F1ED"
ICON_FG = "#517369"

MATTE_TOP = "#F0F5F2"
MATTE_BOTTOM = "#E9F0ED"
CARD_FILL = C_CARD


# Desktop reading hierarchy, in logical pixels. Keep the shared font metrics
# and natural tracking; display/brand typography is deliberately independent.
TYPE_NAV = 16
TYPE_SECTION = 16
TYPE_BODY = 14
TYPE_CONTROL = 14
TYPE_CAPTION = 13

def ui_font(size=13, weight=400):
    """Use one type policy for widgets and charts, retaining fractional advances."""
    font = QFont(FONT_UI)
    font.setFamilies([FONT_UI] + FONT_FB)
    font.setPixelSize(int(size))
    font.setWeight(QFont.Weight(int(weight)))
    # Full hinting rounds horizontal glyph metrics differently at each size.
    # Light vertical hinting retains clear strokes and the designed spacing.
    font.setHintingPreference(QFont.HintingPreference.PreferVerticalHinting)
    return font


def tabular_font(size=13, weight=400):
    """Keep the UI typeface and give every digit the same advance."""
    font = ui_font(size, weight)
    if hasattr(font, "setFeature"):
        font.setFeature(QFont.Tag.fromString("tnum"), 1)
    else:  # Qt 6.5/6.6 cannot request OpenType features.
        font.setFamilies(["Segoe UI", "DejaVu Sans", "Arial"] + FONT_FB)
    return font



# Keep token aliases paired across appearances, including widget-level QSS.
DARK = False
CHART_BAND = "#F0F6F3"
CHART_GUIDE = "#CBDFD7"
TOOL_GLYPH = "#577B71"
TIP_BG = "#EAF3F0"
WAITING = "#526D76"
# Active controls need their own contrast against both elevated and inset surfaces.
CHOICE = "#FCFDFC"
NAV_CURRENT = "#FCFDFB"
SLASH = "#AD6059"
SWITCH_KNOB = "#FFFEFD"

_DARK = {
    "BRAND": "#E9CBA8", "BRAND_SOFT": "#4B4036", "BRAND_HOVER": "#FBE3C9",
    "CONTROL_BORDER": "#59534D", "CONTROL_FOCUS": "#C7A781",
    "S_BG": "#1B1918", "S_BORDER": "#302D2B", "S_TEXT": "#F4EEE6",
    "S_TEXT_DIM": "#BEB6AD", "S_HOVER": "#302D2A", "S_ACTIVE": "#413A34",
    "C_BG": "#201E1C", "C_CARD": "#2A2825", "C_SURFACE": "#373431",
    "C_BORDER": "#423F3B", "C_TEXT": "#F5F1EB", "C_TEXT2": "#CDC5BD",
    "C_TEXT3": "#B3ABA3", "ICON_BG": "#393530", "ICON_FG": "#D2C4B6",
    "TOOL_GLYPH": "#D2C7BB", "MATTE_TOP": "#1D1B19", "MATTE_BOTTOM": "#191817",
    "TIP_BG": "#302D29", "CHART_BAND": "#303934", "CHART_GUIDE": "#4B5A52",
    "CHOICE": "#51463D", "NAV_CURRENT": "#38322D", "SLASH": "#E7A19A",
    "SUCCESS": "#9DCCB5", "WARN": "#E4BB83", "DANGER": "#F1A096",
    "WAITING": "#A2BFD7", "SWITCH_KNOB": "#292522",
}
_DARK.update(BRAND_MID=_DARK["BRAND"], CARD_FILL=_DARK["C_CARD"], C_TITLEBAR=_DARK["C_BG"])

APPEARANCE = "light"
_LIGHT = {key: globals()[key] for key in _DARK}
_LIGHT_ALERTS = tuple(level["c"] for level in ALERT_LEVELS)
_DARK_ALERTS = ("#DFC38D", "#EAB28F", "#EC9F99")


def eye_ink(closed):
    if not DARK:
        return BRAND
    return "#A0CBB7" if closed else "#8FBFA9"


def segment_style():
    """Shared states and typography for appearance, camera and history controls."""
    return (
        f"QPushButton{{background:transparent;color:{C_TEXT2};border:1px solid transparent;"
        f"border-radius:{R_SM}px;padding:3px 7px;font-size:{TYPE_CONTROL}px;font-weight:500;}}"
        f"QPushButton:hover{{background:{S_HOVER};color:{C_TEXT};}}"
        f"QPushButton:checked{{background:{CHOICE};color:{BRAND};font-weight:600;}}"
        f"QPushButton:pressed{{background:{S_ACTIVE};}}"
        f"QPushButton:focus{{border-color:{CONTROL_FOCUS};}}"
        f"QPushButton:disabled{{color:{C_TEXT3};}}"
    )


def set_appearance(mode, app, window=None):
    """Recolor live controls, keeping camera, selection and scroll state intact."""
    import re
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QPalette, QTextCharFormat
    from PyQt6.QtWidgets import QWidget, QCalendarWidget
    global DARK, APPEARANCE
    dark = mode == "dark" or (
        mode == "system" and app.styleHints().colorScheme() == Qt.ColorScheme.Dark)
    target = "warm" if dark else "light"
    if window is not None and APPEARANCE == target:
        return False
    old = _DARK if DARK else _LIGHT
    new = _DARK if dark else _LIGHT
    APPEARANCE = target
    color_map = {old[k].lower(): v for k, v in new.items()}
    for level, ink in zip(ALERT_LEVELS, _DARK_ALERTS if dark else _LIGHT_ALERTS):
        color_map[level["c"].lower()] = ink
        level["c"] = ink
    DARK = dark
    globals().update(new)
    palette = app.palette()
    for role, value in (
        ("Window", C_BG), ("Base", C_CARD), ("AlternateBase", C_SURFACE),
        ("Button", C_CARD), ("Text", C_TEXT), ("WindowText", C_TEXT),
        ("ButtonText", C_TEXT), ("Highlight", BRAND_SOFT), ("HighlightedText", C_TEXT),
        ("PlaceholderText", C_TEXT3), ("Link", BRAND),
        ("Mid", CONTROL_BORDER), ("Dark", C_TEXT3), ("Light", C_SURFACE),
    ):
        palette.setColor(getattr(QPalette.ColorRole, role), QColor(value))
    app.setPalette(palette)
    # Translate only known token values. New widgets use the active palette directly.
    def translate(match):
        return color_map.get(match[0].lower(), match[0])

    def restyle(obj):
        current = obj.styleSheet()
        changed = re.sub(r"#[0-9a-fA-F]{6}\b", translate, current)
        if changed != current:
            obj.setStyleSheet(changed)

    restyle(app)
    if window is not None:
        for child in window.findChildren(QWidget):
            restyle(child)
            if isinstance(child, QCalendarWidget):
                fmt = QTextCharFormat()
                fmt.setForeground(QColor(C_TEXT))
                for day in (Qt.DayOfWeek.Saturday, Qt.DayOfWeek.Sunday):
                    child.setWeekdayTextFormat(day, fmt)
                fmt.setBackground(QColor(C_SURFACE))
                child.setHeaderTextFormat(fmt)
        window.update()
    return True
