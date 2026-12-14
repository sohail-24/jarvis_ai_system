"""
JARVIS AI GUI Package
=====================
PySide6 Desktop Dashboard package.

Provides:
- Dashboard: Main PySide6 window with 5-panel layout
- WebcamWidget: OpenCV frame display in Qt widget
- Styles: JARVIS dark theme styles
"""

__all__ = [
    'Dashboard',
    'WebcamWidget',
    'ChatPanel',
    'ChatHistoryWidget',
    'AssistantPromptWidget',
    'JARVIS_DARK_THEME',
    'JARVIS_COLORS',
    'get_widget_style',
]
__version__ = '1.0.0'


def __getattr__(name):
    """Lazy import for main classes to avoid PySide6 initialization on package import."""
    if name == 'Dashboard':
        from .dashboard import Dashboard
        return Dashboard
    elif name == 'WebcamWidget':
        from .webcam_widget import WebcamWidget
        return WebcamWidget
    elif name == 'ChatPanel':
        from .chat_widget import ChatPanel
        return ChatPanel
    elif name == 'ChatHistoryWidget':
        from .chat_widget import ChatHistoryWidget
        return ChatHistoryWidget
    elif name == 'AssistantPromptWidget':
        from .chat_widget import AssistantPromptWidget
        return AssistantPromptWidget
    elif name == 'JARVIS_DARK_THEME':
        from .styles import JARVIS_DARK_THEME
        return JARVIS_DARK_THEME
    elif name == 'JARVIS_COLORS':
        from .styles import JARVIS_COLORS
        return JARVIS_COLORS
    elif name == 'get_widget_style':
        from .styles import get_widget_style
        return get_widget_style
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
