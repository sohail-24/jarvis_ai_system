"""
JARVIS AI GUI Styles
====================
Dark theme styles for PySide6 dashboard.
"""

from PySide6.QtGui import QColor, QPalette

# JARVIS Color Palette (matching OpenCV HUD colors in BGR->RGB conversion)
JARVIS_COLORS = {
    'primary': QColor(0, 229, 255),      # Neon Cyan
    'cyan': QColor(0, 255, 255),         # Electric Cyan
    'secondary': QColor(0, 128, 255),    # Electric Blue
    'accent': QColor(110, 225, 255),     # Ice Cyan
    'dark_blue': QColor(12, 24, 42),     # Deep Navy
    'success': QColor(0, 230, 140),      # Emerald Active
    'warning': QColor(0, 212, 255),      # Cyan Warning
    'error': QColor(255, 75, 95),        # Coral Red
    'purple': QColor(180, 110, 255),     # Accent Purple
    'white': QColor(235, 246, 255),
    'black': QColor(0, 0, 0),
    'dark_bg': QColor(7, 11, 20),        # Deep navy-black background
    'panel_bg': QColor(12, 19, 32),      # Translucent navy panel background
    'border': QColor(28, 58, 86),        # Subtle cyan-slate border
    'highlight': QColor(0, 136, 255),    # Electric blue accent
}

# JARVIS Dark Theme Stylesheet
JARVIS_DARK_THEME = """
QMainWindow, QWidget#centralWidget {
    background-color: #060a13;
    color: #dbeeff;
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
    font-size: 11px;
}

QWidget {
    background-color: #080d18;
    color: #dbeeff;
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
    font-size: 11px;
}

QSplitter::handle {
    background-color: #13253a;
    width: 3px;
    margin: 6px 1px;
    border-radius: 1px;
}

QSplitter::handle:hover {
    background-color: #00e5ff;
}

QPushButton {
    background-color: #101b2d;
    border: 1px solid #224463;
    border-radius: 6px;
    padding: 6px 12px;
    color: #d8efff;
    min-width: 72px;
    min-height: 28px;
    font-weight: 600;
}

QPushButton:hover {
    background-color: #162842;
    border: 1px solid #00d8f0;
    color: #ffffff;
}

QPushButton:pressed {
    background-color: #0b3a4f;
}

QPushButton:checked {
    background-color: #0b3a4c;
    border: 1px solid #00ffff;
    color: #00ffff;
}

QPushButton:disabled {
    background-color: #0c121c;
    color: #516578;
    border: 1px solid #1a2634;
}

QComboBox {
    background-color: #2a2a35;
    border: 1px solid #404050;
    border-radius: 5px;
    padding: 5px;
    color: #e0e0e0;
    min-width: 100px;
}

QComboBox::drop-down {
    border: 0px;
    background-color: transparent;
}

QComboBox::down-arrow {
    border: 0px;
}

QComboBox QAbstractItemView {
    background-color: #2a2a35;
    border: 1px solid #404050;
    selection-background-color: #0078d4;
    selection-color: #ffffff;
}

QLabel {
    color: #e0e0e0;
}

QLabel.title {
    color: #00ffff;
    font-weight: bold;
    font-size: 14px;
}

QFrame {
    border: 1px solid #404050;
}

QGroupBox {
    background-color: #252530;
    border: 1px solid #404050;
    border-radius: 8px;
    margin: 10px;
    padding: 10px;
}

QGroupBox:title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    padding: 0 5px;
    color: #00ffff;
}

QTabBar {
    background-color: #2a2a35;
}

QTabBar::tab {
    background-color: #2a2a35;
    padding: 8px 12px;
    margin: 2px;
    border: 1px solid #404050;
    border-bottom: none;
    border-top-left-radius: 5px;
    border-top-right-radius: 5px;
}

QTabBar::tab:selected {
    background-color: #0f0f14;
    border-bottom: 2px solid #00ffff;
}

QTableWidget {
    background-color: #2a2a35;
    gridline-color: #404050;
    border: 1px solid #404050;
}

QTableWidget::item {
    padding: 4px;
}

QTableWidget::item:selected {
    background-color: #0078d4;
    color: #ffffff;
}

QHeaderView::section {
    background-color: #3a3a45;
    padding: 4px;
    border: 1px solid #404050;
    font-weight: bold;
    color: #00ffff;
}

QProgressBar {
    background-color: #2a2a35;
    border: 1px solid #404050;
    border-radius: 5px;
    text-align: center;
    color: #e0e0e0;
}

QProgressBar::chunk {
    background-color: #0078d4;
    border-radius: 4px;
}

QSlider::groove {
    background-color: #2a2a35;
    border: 1px solid #404050;
    height: 8px;
    border-radius: 4px;
}

QSlider::handle {
    background-color: #00ffff;
    border: 1px solid #404050;
    width: 16px;
    height: 16px;
    border-radius: 8px;
    margin: -4px;
}

QMenuBar {
    background-color: #2a2a35;
}

QMenuBar::item {
    padding: 6px 10px;
    background-color: transparent;
}

QMenuBar::item:selected {
    background-color: #3a3a45;
}

QMenu {
    background-color: #2a2a35;
    border: 1px solid #404050;
}

QMenu::item {
    padding: 6px 20px 6px 10px;
}

QMenu::item:selected {
    background-color: #0078d4;
    color: #ffffff;
}
"""


def get_widget_style(palette='default'):
    """Get widget style with dark JARVIS palette."""
    palette_obj = QPalette()
    palette_obj.setColor(QPalette.Window, JARVIS_COLORS['dark_bg'])
    palette_obj.setColor(QPalette.WindowText, JARVIS_COLORS['white'])
    palette_obj.setColor(QPalette.Base, JARVIS_COLORS['panel_bg'])
    palette_obj.setColor(QPalette.AlternateBase, JARVIS_COLORS['dark_bg'])
    palette_obj.setColor(QPalette.ToolTipBase, JARVIS_COLORS['white'])
    palette_obj.setColor(QPalette.ToolTipText, JARVIS_COLORS['black'])
    palette_obj.setColor(QPalette.Text, JARVIS_COLORS['white'])
    palette_obj.setColor(QPalette.Button, JARVIS_COLORS['panel_bg'])
    palette_obj.setColor(QPalette.ButtonText, JARVIS_COLORS['white'])
    palette_obj.setColor(QPalette.BrightText, JARVIS_COLORS['error'])
    palette_obj.setColor(QPalette.Light, JARVIS_COLORS['highlight'])
    palette_obj.setColor(QPalette.Midlight, JARVIS_COLORS['accent'])
    palette_obj.setColor(QPalette.Dark, JARVIS_COLORS['dark_bg'])
    palette_obj.setColor(QPalette.Mid, JARVIS_COLORS['secondary'])
    palette_obj.setColor(QPalette.Shadow, JARVIS_COLORS['black'])
    palette_obj.setColor(QPalette.Highlight, JARVIS_COLORS['highlight'])
    palette_obj.setColor(QPalette.HighlightedText, JARVIS_COLORS['white'])
    return palette_obj


def apply_cyan_highlight(widget):
    """Apply cyan accent to a widget."""
    widget.setStyleSheet(widget.styleSheet() + """
        QPushButton {
            background-color: #2a2a35;
            border: 1px solid #404050;
            border-radius: 5px;
            padding: 8px 16px;
            color: #e0e0e0;
        }
        QPushButton:hover {
            background-color: #3a3a45;
            border: 1px solid #505060;
        }
        QPushButton:pressed {
            background-color: #00ffff;
            color: #000000;
        }
    """)


def get_panel_style():
    """Get style for a panel/groupbox."""
    return """
    QGroupBox {
        background-color: #252530;
        border: 1px solid #404050;
        border-radius: 8px;
        margin: 10px;
        padding: 10px;
    }
    QGroupBox:title {
        subcontrol-origin: margin;
        subcontrol-position: top left;
        padding: 0 5px;
        color: #00ffff;
        font-weight: bold;
        font-size: 12px;
    }
    """
