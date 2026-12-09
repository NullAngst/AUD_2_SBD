"""Light and Dark themes. System follows the desktop's light or dark setting."""
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QPalette


def _palette(dark):
    p = QPalette()
    if dark:
        c = {"window": "#1f2226", "base": "#16181b", "alt": "#24272c", "text": "#e6e6e6", "button": "#2b2f35",
             "highlight": "#3d7ff2", "hl_text": "#ffffff", "disabled": "#6b7078", "tooltip": "#2b2f35"}
    else:
        c = {"window": "#f3f4f6", "base": "#ffffff", "alt": "#eef0f3", "text": "#1d1f22", "button": "#e7e9ed",
             "highlight": "#2f6fe0", "hl_text": "#ffffff", "disabled": "#9aa0a8", "tooltip": "#ffffff"}
    roles = {
        QPalette.ColorRole.Window: c["window"], QPalette.ColorRole.WindowText: c["text"],
        QPalette.ColorRole.Base: c["base"], QPalette.ColorRole.AlternateBase: c["alt"],
        QPalette.ColorRole.Text: c["text"], QPalette.ColorRole.Button: c["button"],
        QPalette.ColorRole.ButtonText: c["text"], QPalette.ColorRole.Highlight: c["highlight"],
        QPalette.ColorRole.HighlightedText: c["hl_text"], QPalette.ColorRole.ToolTipBase: c["tooltip"],
        QPalette.ColorRole.ToolTipText: c["text"], QPalette.ColorRole.PlaceholderText: c["disabled"],
    }
    for role, color in roles.items():
        p.setColor(role, QColor(color))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText, QPalette.ColorRole.WindowText):
        p.setColor(QPalette.ColorGroup.Disabled, role, QColor(c["disabled"]))
    return p


def is_dark(app, theme):
    if theme == "Dark":
        return True
    if theme == "Light":
        return False
    try:
        return app.styleHints().colorScheme() == Qt.ColorScheme.Dark
    except AttributeError:
        return False


def apply(app, theme):
    app.setStyle("Fusion")
    dark = is_dark(app, theme)
    app.setPalette(_palette(dark))
    return dark


def colors(dark):
    """Colors the custom-drawn views use."""
    if dark:
        return {"bg": QColor("#16181b"), "grid": QColor("#2c3036"), "wave": QColor("#6fa8ff"), "wave2": QColor("#3a5a8f"),
                "text": QColor("#c8ccd2"), "playhead": QColor("#ff6b5b"), "loop": QColor(80, 140, 255, 50),
                "select": QColor(255, 200, 60, 60), "clip": QColor("#ff4d4d"), "marker": QColor("#f2c14e"),
                "orig": QColor("#8a8f98"), "proc": QColor("#6fa8ff"), "target": QColor("#58c48b"),
                "lane": QColor("#24272c"), "file": QColor("#3d7ff2"), "pin": QColor("#f2c14e")}
    return {"bg": QColor("#ffffff"), "grid": QColor("#e2e5ea"), "wave": QColor("#2f6fe0"), "wave2": QColor("#9cbcf5"),
            "text": QColor("#3a3f46"), "playhead": QColor("#d9412f"), "loop": QColor(47, 111, 224, 40),
            "select": QColor(240, 170, 20, 60), "clip": QColor("#d62828"), "marker": QColor("#c98a00"),
            "orig": QColor("#9aa0a8"), "proc": QColor("#2f6fe0"), "target": QColor("#1f9d5c"),
            "lane": QColor("#eef0f3"), "file": QColor("#2f6fe0"), "pin": QColor("#c98a00")}
