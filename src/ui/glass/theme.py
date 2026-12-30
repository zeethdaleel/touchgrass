"""Design tokens from the Figma export (its CSS variables) and the stylesheet built from them.

Colours are CSS-style #rrggbbaa strings, exactly as in the export, so they can be compared with it.
``current()`` is the active theme. Widgets that paint themselves read it and repaint on ``changed``.
"""
from dataclasses import dataclass

from PyQt5.QtCore import QObject, pyqtSignal
from PyQt5.QtGui import QColor


def qcolor(token: str) -> QColor:
    """'#rrggbb' or '#rrggbbaa' (CSS order, alpha last) to a QColor."""
    value = token.lstrip("#")
    r, g, b = (int(value[i:i + 2], 16) for i in (0, 2, 4))
    a = int(value[6:8], 16) if len(value) >= 8 else 255
    return QColor(r, g, b, a)


def solid(token: str) -> str:
    """The colour without its transparency, for surfaces that must be opaque (dialogs)."""
    return "#" + token.lstrip("#")[:6]


def css(token: str) -> str:
    c = qcolor(token)
    return f"rgba({c.red()},{c.green()},{c.blue()},{c.alpha()})"


@dataclass(frozen=True)
class Theme:
    name: str
    ink: str
    muted: str
    edge: str
    panel: str
    glass: str
    window: str
    sidebar: str
    toolbar: str
    tint: str
    hover: str
    selected: str
    positive: str
    blue: str
    violet: str
    warm: str
    backdrop: str       # What a translucent window sits on when the platform gives no blur.
    primary: str = "#c4e9a2"
    primary_hover: str = "#daf5c3"
    primary_ink: str = "#142516"
    caution: str = "#e8aa80"


DARK = Theme("dark", ink="#f1f3f6", muted="#b3bdca", edge="#d5e4ff24", panel="#202830ed", glass="#28323eea",
             window="#171e28d9", sidebar="#778ea018", toolbar="#a4bcd914", tint="#c9dbfa12", hover="#c9dbfa24",
             selected="#acc6dc25", positive="#bce497", blue="#accce9", violet="#c6b8ee", warm="#eace9d",
             backdrop="#101728")
LIGHT = Theme("light", ink="#1b2530", muted="#435160", edge="#253d582a", panel="#f0f4f7f5", glass="#eef3f7ed",
              window="#e5ebf1ea", sidebar="#c2d0e666", toolbar="#f3f6fb7a", tint="#32496310", hover="#32496320",
              selected="#32496317", positive="#355f2e", blue="#31577d", violet="#654788", warm="#765021",
              backdrop="#dfe7ee", primary="#3f7a31", primary_hover="#356a29", primary_ink="#ffffff",
              caution="#a65a2a")
THEMES = {"dark": DARK, "light": LIGHT}


class _Manager(QObject):
    changed = pyqtSignal()

    def __init__(self) -> None:
        super().__init__()
        self.theme = DARK

    def set(self, name: str) -> None:
        theme = THEMES.get(name, DARK)
        if theme is not self.theme:
            self.theme = theme
            self.changed.emit()


_manager = _Manager()


def current() -> Theme:
    return _manager.theme


def set_theme(name: str) -> None:
    _manager.set(name)


def on_change(callback) -> None:
    _manager.changed.connect(callback)


def stylesheet(t: Theme) -> str:
    """Qt style sheet for the window. Cards, rings and charts paint themselves from the same tokens."""
    return f"""
QWidget {{ color: {t.ink}; font-size: 13px; }}
QDialog, QMessageBox {{ background-color: {solid(t.panel)}; }}
QLabel {{ background: transparent; }}
QLabel[muted="true"] {{ color: {t.muted}; }}
QLabel[kicker="true"] {{ color: {t.muted}; font-size: 11px; font-weight: 600; letter-spacing: 1px; }}
QLabel[h1="true"] {{ font-size: 30px; font-weight: 600; }}
QLabel[h2="true"] {{ font-size: 15px; font-weight: 600; }}
QLabel[big="true"] {{ font-size: 24px; font-weight: 600; }}
QLabel[positive="true"] {{ color: {t.positive}; }}
QPushButton {{ min-height: 30px; padding: 0 14px; border-radius: 11px; border: 1px solid {css(t.edge)};
    background: {css(t.tint)}; font-weight: 500; }}
QPushButton:hover {{ background: {css(t.hover)}; }}
QPushButton:disabled {{ color: {css(t.muted)}; }}
QPushButton[primary="true"] {{ background: {t.primary}; color: {t.primary_ink}; border: none; font-weight: 600; }}
QPushButton[primary="true"]:hover {{ background: {t.primary_hover}; }}
QPushButton[primary="true"]:disabled {{ background: {css(t.hover)}; color: {css(t.muted)}; }}
QPushButton[link="true"] {{ background: transparent; border: none; color: {t.positive}; padding: 0 2px; }}
QPushButton[link="true"]:hover {{ text-decoration: underline; background: transparent; }}
QPushButton[nav="true"] {{ text-align: left; padding: 0 12px; border: 1px solid transparent; background: transparent;
    color: {t.muted}; min-height: 36px; border-radius: 10px; }}
QPushButton[nav="true"]:hover {{ background: {css(t.tint)}; color: {t.ink}; }}
QPushButton[nav="true"][current="true"] {{ background: {css(t.selected)}; border: 1px solid {css(t.edge)}; color: {t.ink}; }}
QComboBox {{ min-height: 30px; padding: 0 10px; border-radius: 11px; border: 1px solid {css(t.edge)}; background: {css(t.tint)}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: {t.panel}; color: {t.ink}; selection-background-color: {css(t.selected)}; border: 1px solid {css(t.edge)}; }}
QSlider::groove:horizontal {{ height: 4px; background: {css(t.edge)}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {t.positive}; border-radius: 2px; }}
QSlider::handle:horizontal {{ width: 16px; margin: -6px 0; border-radius: 8px; background: {t.ink}; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ width: 10px; background: transparent; }}
QScrollBar::handle:vertical {{ background: {css(t.hover)}; border-radius: 4px; min-height: 30px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QToolTip {{ background: {t.panel}; color: {t.ink}; border: 1px solid {css(t.edge)}; }}
"""
