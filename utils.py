#!/usr/bin/env python3
"""
JARVIS AI - Utilities Module
============================
Common utilities, helper functions, and configuration management.
"""

import logging
import time
import json
import os
from datetime import datetime
from typing import Dict, Any, Optional, List
from dataclasses import dataclass, asdict
import numpy as np


class _ConsoleDiagnosticFilter(logging.Filter):
    """Filter repetitive diagnostic records from console output while keeping them in file logs."""

    def filter(self, record: logging.LogRecord) -> bool:
        if record.levelno >= logging.WARNING:
            return True
        if "[DIAG]" in record.getMessage():
            return False
        return True


class Logger:
    """
    Custom logger for JARVIS AI System with formatted output.
    """
    
    def __init__(self, name: str = "JARVIS"):
        """Initialize the logger."""
        self.name = name
        self.logger = logging.getLogger(name)
        self.logger.setLevel(logging.DEBUG)
        
        # Create console handler
        if not self.logger.handlers:
            console_handler = logging.StreamHandler()
            console_handler.setLevel(logging.INFO)
            console_handler.addFilter(_ConsoleDiagnosticFilter())
            
            # Create formatter
            formatter = logging.Formatter(
                '[%(asctime)s] [%(name)s] [%(levelname)s] %(message)s',
                datefmt='%H:%M:%S'
            )
            console_handler.setFormatter(formatter)
            self.logger.addHandler(console_handler)
            
            # File handler for logs (keeps full DEBUG + [DIAG] details)
            log_dir = "logs"
            os.makedirs(log_dir, exist_ok=True)
            file_handler = logging.FileHandler(
                f"{log_dir}/jarvis_{datetime.now().strftime('%Y%m%d')}.log"
            )
            file_handler.setLevel(logging.DEBUG)
            file_handler.setFormatter(formatter)
            self.logger.addHandler(file_handler)
            
    def debug(self, message: str):
        """Log debug message."""
        self.logger.debug(message)
        
    def info(self, message: str):
        """Log info message."""
        self.logger.info(message)
        
    def warning(self, message: str):
        """Log warning message."""
        self.logger.warning(message)
        
    def error(self, message: str):
        """Log error message."""
        self.logger.error(message)
        
    def critical(self, message: str):
        """Log critical message."""
        self.logger.critical(message)


@dataclass
class Config:
    """
    Configuration class for JARVIS AI System.
    Stores all configurable parameters.
    """
    
    # Voice settings
    voice_rate: int = 175
    voice_volume: float = 1.0
    voice_id: Optional[str] = "com.apple.voice.compact.en-IN.Rishi"
    wake_word: str = "jarvis"

    # AI provider and model selection settings
    primary_ai_provider: str = "ollama"
    fallback_ai_provider: str = "omniroute"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen3.5:latest"
    ollama_devops_model: str = "devops-qwen:v1"
    ollama_think: bool = False
    ollama_num_predict: int = 512
    ollama_voice_num_predict: int = 128
    ollama_typed_num_predict: int = 256
    ollama_detailed_num_predict: int = 512
    ollama_think_num_predict: int = 2048
    ollama_think_timeout: int = 150
    ollama_keep_alive: str = "5m"
    ollama_think_quick_num_predict: int = 1536
    ollama_think_balanced_num_predict: int = 2048
    ollama_think_deep_num_predict: int = 3584
    ollama_history_max_turns: int = 16
    ollama_history_max_chars: int = 6000
    timezone: str = "Asia/Kolkata"
    
    # Hand tracking settings
    hand_detection_confidence: float = 0.7
    hand_tracking_confidence: float = 0.7
    max_num_hands: int = 2
    
    # Gesture settings
    gesture_cooldown: float = 0.3
    pinch_threshold: float = 0.05
    click_cooldown: float = 0.5
    
    # Cursor control settings
    cursor_smoothing: float = 0.5
    cursor_speed: float = 1.5
    cursor_deadzone: float = 0.05
    
    # UI settings
    show_fps: bool = True
    show_hud: bool = True
    hud_color: tuple = (0, 255, 255)  # Cyan
    accent_color: tuple = (0, 150, 255)  # Blue
    
    # Performance settings
    target_fps: int = 30
    frame_skip: int = 0
    
    # System settings
    screenshot_dir: str = "screenshots"
    
    def __init__(self):
        """Initialize config and load from file if exists."""
        self.load()
        
    def load(self, filepath: str = "config.json"):
        """Load configuration from JSON file."""
        if os.path.exists(filepath):
            try:
                with open(filepath, 'r') as f:
                    data = json.load(f)
                    for key, value in data.items():
                        if hasattr(self, key):
                            setattr(self, key, value)
            except Exception as e:
                print(f"Failed to load config: {e}")
                
    def save(self, filepath: str = "config.json"):
        """Save configuration to JSON file."""
        try:
            with open(filepath, 'w') as f:
                json.dump(asdict(self), f, indent=2)
        except Exception as e:
            print(f"Failed to save config: {e}")


class PerformanceMonitor:
    """
    Monitor and track system performance metrics.
    """
    
    def __init__(self, history_size: int = 30):
        """Initialize performance monitor."""
        self.frame_times: List[float] = []
        self.history_size = history_size
        self.fps = 0.0
        self.frame_start_time = 0.0
        
    def start_frame(self):
        """Mark the start of a frame."""
        self.frame_start_time = time.time()
        
    def end_frame(self):
        """Mark the end of a frame and calculate FPS."""
        frame_time = time.time() - self.frame_start_time
        self.frame_times.append(frame_time)
        
        # Keep only recent frames
        if len(self.frame_times) > self.history_size:
            self.frame_times.pop(0)
            
        # Calculate average FPS
        if self.frame_times:
            avg_frame_time = sum(self.frame_times) / len(self.frame_times)
            self.fps = 1.0 / avg_frame_time if avg_frame_time > 0 else 0
            
    def get_stats(self) -> Dict[str, float]:
        """Get performance statistics."""
        if not self.frame_times:
            return {"fps": 0, "avg_frame_time": 0, "min_frame_time": 0, "max_frame_time": 0}
            
        return {
            "fps": self.fps,
            "avg_frame_time": sum(self.frame_times) / len(self.frame_times),
            "min_frame_time": min(self.frame_times),
            "max_frame_time": max(self.frame_times)
        }


class GestureBuffer:
    """
    Buffer for smoothing gesture detection over time.
    Helps reduce noise and false positives.
    """
    
    def __init__(self, size: int = 5):
        """Initialize gesture buffer."""
        self.buffer: List[str] = []
        self.size = size
        
    def add(self, gesture: str):
        """Add a gesture to the buffer."""
        self.buffer.append(gesture)
        if len(self.buffer) > self.size:
            self.buffer.pop(0)
            
    def get_stable_gesture(self) -> Optional[str]:
        """Get the most stable gesture from the buffer."""
        if not self.buffer:
            return None
            
        # Return most common gesture
        from collections import Counter
        counter = Counter(self.buffer)
        most_common = counter.most_common(1)[0]
        
        # Only return if it appears in majority of frames
        if most_common[1] >= self.size // 2:
            return most_common[0]
        return None
        
    def clear(self):
        """Clear the buffer."""
        self.buffer.clear()


class CooldownTimer:
    """
    Simple cooldown timer for gesture actions.
    Prevents rapid-fire triggering of actions.
    """
    
    def __init__(self, cooldown_seconds: float = 0.5):
        """Initialize cooldown timer."""
        self.cooldown = cooldown_seconds
        self.last_trigger = 0.0
        
    def is_ready(self) -> bool:
        """Check if cooldown has elapsed."""
        return time.time() - self.last_trigger >= self.cooldown
        
    def trigger(self):
        """Trigger the cooldown."""
        self.last_trigger = time.time()
        
    def reset(self):
        """Reset the cooldown."""
        self.last_trigger = 0.0


def map_value(value: float, in_min: float, in_max: float, 
              out_min: float, out_max: float) -> float:
    """
    Map a value from one range to another.
    
    Args:
        value: Input value
        in_min: Input range minimum
        in_max: Input range maximum
        out_min: Output range minimum
        out_max: Output range maximum
        
    Returns:
        Mapped value
    """
    return (value - in_min) * (out_max - out_min) / (in_max - in_min) + out_min


def clamp(value: float, min_val: float, max_val: float) -> float:
    """
    Clamp a value between min and max.
    
    Args:
        value: Input value
        min_val: Minimum allowed value
        max_val: Maximum allowed value
        
    Returns:
        Clamped value
    """
    return max(min_val, min(max_val, value))


def smooth_value(current: float, target: float, factor: float) -> float:
    """
    Smoothly interpolate between current and target value.
    
    Args:
        current: Current value
        target: Target value
        factor: Smoothing factor (0-1)
        
    Returns:
        Smoothed value
    """
    return current + (target - current) * factor


def calculate_distance(point1: tuple, point2: tuple) -> float:
    """
    Calculate Euclidean distance between two points.
    
    Args:
        point1: First point (x, y)
        point2: Second point (x, y)
        
    Returns:
        Distance between points
    """
    return np.sqrt((point1[0] - point2[0])**2 + (point1[1] - point2[1])**2)


def calculate_angle(point1: tuple, point2: tuple, point3: tuple) -> float:
    """
    Calculate angle between three points.
    
    Args:
        point1: First point
        point2: Middle point (vertex)
        point3: Third point
        
    Returns:
        Angle in degrees
    """
    a = np.array(point1)
    b = np.array(point2)
    c = np.array(point3)
    
    ba = a - b
    bc = c - b
    
    cosine_angle = np.dot(ba, bc) / (np.linalg.norm(ba) * np.linalg.norm(bc))
    angle = np.arccos(np.clip(cosine_angle, -1.0, 1.0))
    
    return np.degrees(angle)


def create_directory(path: str):
    """Create directory if it doesn't exist."""
    os.makedirs(path, exist_ok=True)


def get_timestamp() -> str:
    """Get current timestamp string."""
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def format_time(seconds: float) -> str:
    """Format seconds into human-readable time."""
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    
    if hours > 0:
        return f"{hours}h {minutes}m {secs}s"
    elif minutes > 0:
        return f"{minutes}m {secs}s"
    else:
        return f"{secs}s"


class ColorPalette:
    """
    Predefined color palette for JARVIS UI.
    All colors in BGR format for OpenCV.
    """
    
    # Primary colors
    CYAN = (255, 255, 0)
    BLUE = (255, 150, 0)
    LIGHT_BLUE = (255, 200, 100)
    DARK_BLUE = (150, 80, 0)
    
    # Accent colors
    ORANGE = (0, 150, 255)
    RED = (0, 0, 255)
    GREEN = (0, 255, 0)
    YELLOW = (0, 255, 255)
    PURPLE = (255, 0, 255)
    WHITE = (255, 255, 255)
    BLACK = (0, 0, 0)
    
    # HUD colors
    HUD_PRIMARY = CYAN
    HUD_SECONDARY = BLUE
    HUD_ALERT = RED
    HUD_SUCCESS = GREEN
    HUD_WARNING = ORANGE
    
    # Transparency levels
    TRANSPARENT_LOW = 0.2
    TRANSPARENT_MED = 0.5
    TRANSPARENT_HIGH = 0.8


def hex_to_bgr(hex_color: str) -> tuple:
    """
    Convert hex color to BGR tuple.
    
    Args:
        hex_color: Hex color string (e.g., '#00FFFF')
        
    Returns:
        BGR tuple
    """
    hex_color = hex_color.lstrip('#')
    rgb = tuple(int(hex_color[i:i+2], 16) for i in (0, 2, 4))
    return (rgb[2], rgb[1], rgb[0])  # Convert to BGR


def interpolate_color(color1: tuple, color2: tuple, factor: float) -> tuple:
    """
    Interpolate between two colors.
    
    Args:
        color1: First color (BGR)
        color2: Second color (BGR)
        factor: Interpolation factor (0-1)
        
    Returns:
        Interpolated color
    """
    return tuple(int(c1 + (c2 - c1) * factor) for c1, c2 in zip(color1, color2))
