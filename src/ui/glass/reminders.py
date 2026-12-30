"""Gives the break reminder and the posture alert the glass look. Behaviour and window flags are unchanged."""
from PyQt5.QtCore import Qt

from system import services
from ui.glass import theme
from ui.glass.theme import css


def break_dialog_style(t) -> str:
    return f"""
QWidget#breakWindow {{ background: {css(t.glass)}; border: 1px solid {css(t.edge)}; border-radius: 20px; }}
QWidget {{ color: {t.ink}; }}
QLabel {{ background: transparent; }}
QLabel#title {{ font-size: 19pt; font-weight: 600; color: {t.ink}; }}
QLabel#countdown {{ font-size: 38pt; font-weight: 600; color: {t.ink}; }}
QLabel#brand {{ font-size: 8pt; color: {t.muted}; }}
QLabel#demoBanner {{ font-weight: bold; padding: 3px; border: 1px solid {t.warm}; color: {t.warm}; background: {css(t.tint)}; border-radius: 6px; }}
QPushButton {{ padding: 8px 16px; border: 1px solid {css(t.edge)}; background: {css(t.tint)}; border-radius: 11px; }}
QPushButton:hover {{ background: {css(t.hover)}; }}
QPushButton#primary {{ background: {t.primary}; color: {t.primary_ink}; font-weight: 600; border: none; }}
QPushButton#primary:hover {{ background: {t.primary_hover}; }}
QProgressBar {{ border: none; background: {css(t.edge)}; height: 6px; border-radius: 3px; }}
QProgressBar::chunk {{ background: {t.positive}; border-radius: 3px; }}
"""


def style_reminders(window) -> None:
    """Apply the current theme to the break dialog and the posture alert card.
    The window calls this again whenever the theme changes."""
    from PyQt5 import sip
    t = theme.current()
    dialog = window._break_controller.dialog
    if not sip.isdeleted(dialog):
        dialog.setStyleSheet(break_dialog_style(t))
        dialog.setAttribute(Qt.WA_TranslucentBackground, True)
    card = window._alert_controller.window.card
    if not sip.isdeleted(card):                 # Deleted once the window has shut down.
        card.set_palette_tokens(t)
