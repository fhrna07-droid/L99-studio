"""White & blue design system: light and dark palettes, blue accent shades, density."""

from __future__ import annotations

from dataclasses import dataclass

ACCENTS = {
    "azure": ("Azure", "#2f7bff"),
    "sky": ("Sky", "#0ea5e9"),
    "royal": ("Royal", "#2747d6"),
    "cobalt": ("Cobalt", "#1d5fd1"),
    "ice": ("Ice", "#4aa3ff"),
    "indigo": ("Indigo", "#4f5bea"),
    "steel": ("Steel", "#3d6a9e"),
}


@dataclass
class Palette:
    name: str
    bg: str
    sidebar: str
    card: str
    card_hi: str
    border: str
    text: str
    muted: str
    faint: str
    case: str        # keyboard body in the preview
    keycap: str
    good: str = "#16a37a"
    warn: str = "#e59a16"
    bad: str = "#e5484d"


LIGHT = Palette("light", bg="#f3f6fb", sidebar="#ffffff", card="#ffffff", card_hi="#f6f9ff",
                border="#e1e8f3", text="#0f1d33", muted="#60708a", faint="#a7b4c8",
                case="#e9eef7", keycap="#fbfcff")
DARK = Palette("dark", bg="#0a1222", sidebar="#0d1830", card="#111f3a", card_hi="#162847",
               border="#1e3156", text="#e9f0fb", muted="#8fa3c2", faint="#4f6488",
               case="#0d1a33", keycap="#1a2b4d")

# Current values; widgets read these when they paint.
P: Palette = LIGHT
ACCENT = ACCENTS["azure"][1]
COMPACT = False


def rgba(hex_color: str, alpha: int) -> str:
    """Qt reads 8-digit hex as #AARRGGBB, so transparency is written as rgba()."""
    h = hex_color.lstrip("#")
    return f"rgba({int(h[0:2], 16)}, {int(h[2:4], 16)}, {int(h[4:6], 16)}, {alpha})"


def mix(a: str, b: str, t: float) -> str:
    a, b = a.lstrip("#"), b.lstrip("#")
    ca = [int(a[i:i + 2], 16) for i in (0, 2, 4)]
    cb = [int(b[i:i + 2], 16) for i in (0, 2, 4)]
    return "#" + "".join(f"{int(x + (y - x) * t):02x}" for x, y in zip(ca, cb))


def configure(mode: str, accent_key: str, density: str, system_dark: bool = False) -> None:
    global P, ACCENT, COMPACT
    dark = mode == "dark" or (mode == "system" and system_dark)
    P = DARK if dark else LIGHT
    ACCENT = ACCENTS.get(accent_key, ACCENTS["azure"])[1]
    COMPACT = density == "compact"


def stylesheet() -> str:
    p, a = P, ACCENT
    pad = "6px 12px" if COMPACT else "9px 16px"
    field_pad = "5px 8px" if COMPACT else "8px 10px"
    soft = rgba(a, 26 if p.name == "light" else 46)
    softer = rgba(a, 14 if p.name == "light" else 28)
    return f"""
* {{ font-family: "Inter", "Noto Sans", "Cantarell", sans-serif; font-size: 13px; color: {p.text}; }}
QMainWindow, #root {{ background: {p.bg}; }}
#sidebar {{ background: {p.sidebar}; border-right: 1px solid {p.border}; }}
#brand {{ font-size: 18px; font-weight: 800; letter-spacing: 0.3px; }}
#brandDot {{ background: {a}; border-radius: 5px; }}
#brandSub {{ color: {p.muted}; font-size: 11px; }}
#navButton {{ text-align: left; padding: {"8px 12px" if COMPACT else "11px 14px"}; border: none;
    border-radius: 10px; background: transparent; color: {p.muted}; font-size: 14px; }}
#navButton:hover {{ color: {p.text}; background: {softer}; }}
#navButton:checked {{ color: {a}; font-weight: 700; }}
#navIndicator {{ background: {soft}; border-radius: 10px; }}
#pageTitle {{ font-size: {22 if COMPACT else 26}px; font-weight: 800; }}
#pageSub {{ color: {p.muted}; font-size: 13px; }}
#card {{ background: {p.card}; border: 1px solid {p.border}; border-radius: 16px; }}
#cardTitle {{ color: {p.muted}; font-size: 11px; font-weight: 700; letter-spacing: 1.1px; }}
#heroCard {{ border: none; border-radius: 20px;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {a}, stop:1 {mix(a, "#0b1f4d", 0.45)}); }}
#heroCard QLabel {{ color: white; }}
#heroTitle {{ font-size: 24px; font-weight: 800; }}
#heroSub {{ color: rgba(255,255,255,200); }}
#pill {{ background: {softer}; color: {a}; border-radius: 11px; padding: 3px 10px; font-weight: 600; font-size: 12px; }}
#pillWhite {{ background: rgba(255,255,255,40); color: white; border-radius: 11px; padding: 3px 10px; font-weight: 600; font-size: 12px; }}
#bigValue {{ font-size: {26 if COMPACT else 30}px; font-weight: 800; }}
#midValue {{ font-size: 17px; font-weight: 700; }}
#muted {{ color: {p.muted}; }}
#hint {{ color: {p.muted}; font-size: 12px; }}
#badge {{ color: {a}; font-size: 10px; font-weight: 700; }}
QPushButton {{ background: {p.card}; border: 1px solid {p.border}; border-radius: 10px; padding: {pad}; font-weight: 600; }}
QPushButton:hover {{ border-color: {a}; color: {a}; }}
QPushButton:pressed {{ background: {softer}; }}
QPushButton:disabled {{ color: {p.faint}; border-color: {p.border}; }}
QPushButton#primary {{ background: {a}; border: 1px solid {a}; color: white; }}
QPushButton#primary:hover {{ background: {mix(a, "#000000", 0.12)}; color: white; }}
QPushButton#primary:disabled {{ background: {rgba(a, 90)}; border-color: transparent; color: rgba(255,255,255,190); }}
QPushButton#ghost {{ background: transparent; border: none; color: {a}; padding: 4px 6px; }}
QPushButton#danger {{ color: {p.bad}; }}
QPushButton#round {{ border-radius: 22px; min-width: 44px; min-height: 44px; padding: 0; font-size: 16px; }}
QPushButton#roundBig {{ border-radius: 28px; min-width: 56px; min-height: 56px; padding: 0; font-size: 20px;
    background: {a}; border-color: {a}; color: white; }}
QPushButton#chip {{ border-radius: 15px; padding: 5px 14px; font-weight: 600; }}
QPushButton#chip:checked {{ background: {a}; border-color: {a}; color: white; }}
QPushButton#effectCard {{ text-align: left; padding: 12px 14px; border-radius: 14px; }}
QPushButton#effectCard:checked {{ background: {soft}; border: 2px solid {a}; }}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit {{ background: {p.card_hi}; border: 1px solid {p.border};
    border-radius: 9px; padding: {field_pad}; selection-background-color: {a}; selection-color: white; }}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus {{ border-color: {a}; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox QAbstractItemView {{ background: {p.card}; border: 1px solid {p.border}; selection-background-color: {soft};
    selection-color: {p.text}; outline: none; }}
QCheckBox {{ spacing: 9px; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 6px; border: 1.5px solid {p.faint}; background: {p.card}; }}
QCheckBox::indicator:checked {{ background: {a}; border-color: {a}; }}
QSlider::groove:horizontal {{ height: 6px; background: {p.border}; border-radius: 3px; }}
QSlider::sub-page:horizontal {{ background: {a}; border-radius: 3px; }}
QSlider::handle:horizontal {{ background: white; border: 2px solid {a}; width: 14px; height: 14px; margin: -6px 0; border-radius: 9px; }}
QProgressBar {{ background: {p.border}; border: none; border-radius: 3px; max-height: 6px; }}
QProgressBar::chunk {{ background: {a}; border-radius: 3px; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {p.border}; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {p.faint}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QListWidget {{ background: {p.card_hi}; border: 1px solid {p.border}; border-radius: 9px; padding: 4px; }}
QListWidget::item {{ padding: 6px; border-radius: 6px; }}
QListWidget::item:selected {{ background: {soft}; color: {p.text}; }}
QToolTip {{ background: {p.card}; color: {p.text}; border: 1px solid {p.border}; padding: 6px; border-radius: 6px; }}
QMenu {{ background: {p.card}; border: 1px solid {p.border}; padding: 4px; }}
QMenu::item {{ padding: 6px 18px; border-radius: 6px; }}
QMenu::item:selected {{ background: {soft}; }}
QDialog, QMessageBox {{ background: {p.bg}; }}
#segment {{ background: {p.card_hi}; border: 1px solid {p.border}; border-radius: 11px; }}
#segment QPushButton {{ border: none; border-radius: 8px; background: transparent; padding: 7px 14px; color: {p.muted}; }}
#segment QPushButton:checked {{ background: {p.card}; color: {a}; border: 1px solid {p.border}; }}
#toast {{ background: {p.card}; border: 1px solid {p.border}; border-radius: 12px; }}
#swatch {{ border-radius: 9px; border: 2px solid {p.border}; min-width: 22px; min-height: 22px; padding: 0; }}
#swatch:checked {{ border: 2px solid {p.text}; }}
"""
