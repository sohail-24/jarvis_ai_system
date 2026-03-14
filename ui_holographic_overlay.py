#!/usr/bin/env python3
"""
JARVIS AI - Holographic UI Overlay Module
==========================================
Creates futuristic holographic user interface overlay.

Features:
- HUD elements and indicators
- Hand tracking visualization
- Gesture display labels
- Circular progress indicators
- FPS counter
- System status display
- Transparent overlay panels
"""

import cv2
import numpy as np
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass

from utils import Logger, Config, ColorPalette, interpolate_color
from gesture_recognition import Gesture


@dataclass
class UIElement:
    """Data class for UI element properties."""
    x: int
    y: int
    width: int
    height: int
    color: Tuple[int, int, int]
    alpha: float = 0.7


class HolographicUI:
    """
    Holographic UI Overlay class for JARVIS AI.
    
    Creates futuristic HUD elements inspired by Iron Man's JARVIS interface:
    - Circular HUD indicators
    - Scanning lines
    - Status panels
    - Gesture labels
    - FPS counter
    """
    
    def __init__(self):
        """Initialize the Holographic UI."""
        self.logger = Logger("HolographicUI")
        self.config = Config()
        
        # UI state
        self.show_hud = True
        self.show_fps = True
        self.frame_count = 0
        
        # Animation state
        self.scan_line_y = 0
        self.scan_direction = 1
        self.pulse_phase = 0
        
        # Colors
        self.primary_color = ColorPalette.HUD_PRIMARY
        self.secondary_color = ColorPalette.HUD_SECONDARY
        self.accent_color = ColorPalette.ORANGE
        
        self.logger.info("Holographic UI initialized")
        
    def create_overlay(self, frame: np.ndarray, hand_data: Dict,
                       gestures: List[Gesture], is_listening: bool,
                       fps: float) -> np.ndarray:
        """
        Create holographic overlay on the frame.
        
        Args:
            frame: Input video frame
            hand_data: Hand tracking data
            gestures: Detected gestures
            is_listening: Whether voice assistant is listening
            fps: Current FPS
            
        Returns:
            Frame with overlay
        """
        self.frame_count += 1
        
        if not self.show_hud:
            return frame
            
        output = frame.copy()
        h, w = output.shape[:2]
        
        # Create transparent overlay layer
        overlay = np.zeros_like(output)
        
        # Draw HUD elements
        self._draw_hud_frame(overlay, w, h)
        self._draw_corner_elements(overlay, w, h)
        self._draw_status_panel(overlay, w, h, hand_data, is_listening)
        self._draw_gesture_panel(overlay, w, h, gestures)
        
        # Draw scanning effect
        self._draw_scanning_effect(overlay, w, h)
        
        # Draw FPS counter
        if self.show_fps:
            self._draw_fps(overlay, fps)
            
        # Draw listening indicator
        if is_listening:
            self._draw_listening_indicator(overlay, w, h)
            
        # Draw hand tracking visualization
        if hand_data['hands_detected'] > 0:
            self._draw_hand_indicators(overlay, hand_data, w, h)
            
        # Blend overlay with original frame
        alpha = 0.3
        output = cv2.addWeighted(output, 1.0, overlay, alpha, 0)
        
        return output
        
    def _draw_hud_frame(self, overlay: np.ndarray, w: int, h: int):
        """Draw main HUD frame elements."""
        # Draw corner brackets
        corner_length = 40
        corner_thickness = 3
        
        corners = [
            # Top-left
            [(0, corner_length), (0, 0), (corner_length, 0)],
            # Top-right
            [(w - corner_length, 0), (w, 0), (w, corner_length)],
            # Bottom-left
            [(0, h - corner_length), (0, h), (corner_length, h)],
            # Bottom-right
            [(w - corner_length, h), (w, h), (w, h - corner_length)]
        ]
        
        for corner in corners:
            for i in range(len(corner) - 1):
                cv2.line(overlay, corner[i], corner[i+1], 
                        self.primary_color, corner_thickness)
                
        # Draw center crosshair (subtle)
        crosshair_size = 20
        crosshair_thickness = 1
        center_x, center_y = w // 2, h // 2
        
        cv2.line(overlay, 
                (center_x - crosshair_size, center_y),
                (center_x + crosshair_size, center_y),
                self.secondary_color, crosshair_thickness)
        cv2.line(overlay,
                (center_x, center_y - crosshair_size),
                (center_x, center_y + crosshair_size),
                self.secondary_color, crosshair_thickness)
        
        # Draw center circle
        cv2.circle(overlay, (center_x, center_y), 5, self.primary_color, 1)
        
    def _draw_corner_elements(self, overlay: np.ndarray, w: int, h: int):
        """Draw corner decorative elements."""
        # Top-left: JARVIS logo area
        self._draw_jarvis_logo(overlay, 60, 40)
        
        # Top-right: System status
        self._draw_system_status(overlay, w - 200, 20)
        
        # Bottom corners: Decorative circles
        circle_radius = 30
        cv2.circle(overlay, (50, h - 50), circle_radius, self.secondary_color, 1)
        cv2.circle(overlay, (w - 50, h - 50), circle_radius, self.secondary_color, 1)
        
    def _draw_jarvis_logo(self, overlay: np.ndarray, x: int, y: int):
        """Draw JARVIS logo/text."""
        font = cv2.FONT_HERSHEY_SIMPLEX
        
        # Main text
        cv2.putText(overlay, "J.A.R.V.I.S.", (x, y), font, 0.8, 
                   self.primary_color, 2)
        
        # Subtitle
        cv2.putText(overlay, "AI INTERFACE", (x, y + 20), font, 0.4,
                   self.secondary_color, 1)
        
        # Decorative line
        cv2.line(overlay, (x, y + 30), (x + 150, y + 30), 
                self.primary_color, 1)
        
    def _draw_system_status(self, overlay: np.ndarray, x: int, y: int):
        """Draw system status indicators."""
        font = cv2.FONT_HERSHEY_SIMPLEX
        
        # Status text
        cv2.putText(overlay, "SYSTEM", (x, y), font, 0.5, 
                   self.secondary_color, 1)
        cv2.putText(overlay, "ONLINE", (x, y + 20), font, 0.6,
                   ColorPalette.GREEN, 2)
                   
        # Status indicator dot
        pulse = abs(np.sin(self.frame_count * 0.1))
        dot_color = interpolate_color(
            ColorPalette.GREEN, 
            ColorPalette.WHITE, 
            pulse
        )
        cv2.circle(overlay, (x + 80, y + 15), 5, dot_color, -1)
        
    def _draw_status_panel(self, overlay: np.ndarray, w: int, h: int,
                           hand_data: Dict, is_listening: bool):
        """Draw status panel with hand and voice info."""
        panel_x = 20
        panel_y = h - 150
        panel_w = 200
        panel_h = 120
        
        # Panel background
        self._draw_panel(overlay, panel_x, panel_y, panel_w, panel_h)
        
        font = cv2.FONT_HERSHEY_SIMPLEX
        y_offset = panel_y + 25
        
        # Hand detection status
        hands_detected = hand_data['hands_detected']
        hand_text = f"Hands: {hands_detected}/2"
        hand_color = ColorPalette.GREEN if hands_detected > 0 else ColorPalette.RED
        cv2.putText(overlay, hand_text, (panel_x + 10, y_offset), 
                   font, 0.5, hand_color, 1)
        y_offset += 25
        
        # Voice status
        voice_text = "Voice: LISTENING" if is_listening else "Voice: IDLE"
        voice_color = ColorPalette.GREEN if is_listening else ColorPalette.YELLOW
        cv2.putText(overlay, voice_text, (panel_x + 10, y_offset),
                   font, 0.5, voice_color, 1)
        y_offset += 25
        
        # Gesture control status
        gesture_text = "Gesture: ACTIVE"
        cv2.putText(overlay, gesture_text, (panel_x + 10, y_offset),
                   font, 0.5, self.primary_color, 1)
        y_offset += 25
        
        # Mode
        cv2.putText(overlay, "Mode: HYBRID", (panel_x + 10, y_offset),
                   font, 0.5, self.secondary_color, 1)
        
    def _draw_gesture_panel(self, overlay: np.ndarray, w: int, h: int,
                            gestures: List[Gesture]):
        """Draw panel showing detected gestures."""
        panel_x = w - 220
        panel_y = h - 100
        panel_w = 200
        panel_h = 80
        
        # Panel background
        self._draw_panel(overlay, panel_x, panel_y, panel_w, panel_h)
        
        font = cv2.FONT_HERSHEY_SIMPLEX
        
        # Title
        cv2.putText(overlay, "GESTURES", (panel_x + 10, panel_y + 20),
                   font, 0.5, self.secondary_color, 1)
        
        # Display gestures
        if gestures:
            y_offset = panel_y + 45
            for gesture in gestures:
                gesture_name = gesture.type.value.replace('_', ' ').upper()
                confidence = int(gesture.confidence * 100)
                text = f"{gesture_name} ({confidence}%)"
                cv2.putText(overlay, text, (panel_x + 10, y_offset),
                           font, 0.4, self.primary_color, 1)
                y_offset += 20
        else:
            cv2.putText(overlay, "No gesture detected", (panel_x + 10, panel_y + 45),
                       font, 0.4, ColorPalette.YELLOW, 1)
                       
    def _draw_panel(self, overlay: np.ndarray, x: int, y: int,
                    w: int, h: int, alpha: float = 0.3):
        """Draw a semi-transparent panel."""
        # Draw panel background
        sub_img = overlay[y:y+h, x:x+w]
        rect = np.zeros_like(sub_img)
        rect[:] = (20, 20, 40)  # Dark blue-gray
        
        # Blend
        blended = cv2.addWeighted(sub_img, 1 - alpha, rect, alpha, 0)
        overlay[y:y+h, x:x+w] = blended
        
        # Draw border
        cv2.rectangle(overlay, (x, y), (x + w, y + h), 
                     self.secondary_color, 1)
        
    def _draw_scanning_effect(self, overlay: np.ndarray, w: int, h: int):
        """Draw animated scanning line effect."""
        # Update scan line position
        self.scan_line_y += self.scan_direction * 3
        
        if self.scan_line_y >= h:
            self.scan_line_y = 0
        elif self.scan_line_y < 0:
            self.scan_line_y = h - 1
            
        # Draw scan line
        scan_color = (*self.primary_color[:2], 100)
        cv2.line(overlay, (0, self.scan_line_y), (w, self.scan_line_y),
                scan_color, 1)
        
        # Draw glow effect around scan line
        for offset in range(1, 5):
            alpha = 0.3 - (offset * 0.05)
            y_pos = self.scan_line_y + offset
            if 0 <= y_pos < h:
                cv2.line(overlay, (0, y_pos), (w, y_pos),
                        self.secondary_color, 1)
                        
    def _draw_fps(self, overlay: np.ndarray, fps: float):
        """Draw FPS counter."""
        fps_text = f"FPS: {int(fps)}"
        
        # Color based on FPS
        if fps >= 25:
            color = ColorPalette.GREEN
        elif fps >= 15:
            color = ColorPalette.YELLOW
        else:
            color = ColorPalette.RED
            
        cv2.putText(overlay, fps_text, (overlay.shape[1] - 100, 30),
                   cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)
                   
    def _draw_listening_indicator(self, overlay: np.ndarray, w: int, h: int):
        """Draw voice listening indicator."""
        center_x = w // 2
        center_y = 60
        
        # Animated circles
        for i in range(3):
            radius = 20 + i * 15
            alpha = abs(np.sin(self.frame_count * 0.1 + i * 0.5))
            thickness = max(1, int(3 * alpha))
            
            color = interpolate_color(
                ColorPalette.GREEN,
                ColorPalette.WHITE,
                alpha
            )
            
            cv2.circle(overlay, (center_x, center_y), radius, color, thickness)
            
        # Text
        cv2.putText(overlay, "LISTENING...", (center_x - 50, center_y + 5),
                   cv2.FONT_HERSHEY_SIMPLEX, 0.5, ColorPalette.GREEN, 1)
                   
    def _draw_hand_indicators(self, overlay: np.ndarray, hand_data: Dict,
                              w: int, h: int):
        """Draw hand tracking indicators."""
        for i, bbox in enumerate(hand_data.get('bounding_boxes', [])):
            x, y, bw, bh = bbox
            
            # Draw bounding box with glow effect
            for offset in range(3):
                color = interpolate_color(
                    self.primary_color,
                    ColorPalette.WHITE,
                    1 - (offset * 0.3)
                )
                cv2.rectangle(overlay,
                            (x - offset, y - offset),
                            (x + bw + offset, y + bh + offset),
                            color, 1)
                            
            # Draw hand label
            handedness = hand_data['handedness'][i] if i < len(hand_data['handedness']) else 'Unknown'
            label = f"Hand {i+1}: {handedness}"
            cv2.putText(overlay, label, (x, y - 10),
                       cv2.FONT_HERSHEY_SIMPLEX, 0.5, self.primary_color, 1)
                       
    def _draw_circular_progress(self, overlay: np.ndarray, center: Tuple[int, int],
                                radius: int, progress: float, color: Tuple[int, int, int]):
        """Draw circular progress indicator."""
        # Background circle
        cv2.circle(overlay, center, radius, (50, 50, 50), 2)
        
        # Progress arc
        angle = int(360 * progress)
        
        for i in range(angle):
            rad = np.radians(i - 90)
            x = int(center[0] + radius * np.cos(rad))
            y = int(center[1] + radius * np.sin(rad))
            cv2.circle(overlay, (x, y), 2, color, -1)
            
    def toggle_hud(self):
        """Toggle HUD display on/off."""
        self.show_hud = not self.show_hud
        self.logger.info(f"HUD {'enabled' if self.show_hud else 'disabled'}")
        return self.show_hud
        
    def set_colors(self, primary: Tuple[int, int, int],
                   secondary: Tuple[int, int, int]):
        """
        Set HUD colors.
        
        Args:
            primary: Primary color (BGR)
            secondary: Secondary color (BGR)
        """
        self.primary_color = primary
        self.secondary_color = secondary


# Test the module if run directly
if __name__ == "__main__":
    print("Testing Holographic UI...")
    
    ui = HolographicUI()
    
    cap = cv2.VideoCapture(0)
    
    while True:
        ret, frame = cap.read()
        if not ret:
            break
            
        frame = cv2.flip(frame, 1)
        
        # Create dummy data
        hand_data = {
            'hands_detected': 1,
            'bounding_boxes': [(100, 100, 200, 200)],
            'handedness': ['Right']
        }
        
        gestures = []
        
        # Create overlay
        output = ui.create_overlay(frame, hand_data, gestures, True, 30.0)
        
        cv2.imshow("Holographic UI Test", output)
        
        if cv2.waitKey(1) & 0xFF == ord('q'):
            break
            
    cap.release()
    cv2.destroyAllWindows()
