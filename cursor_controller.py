#!/usr/bin/env python3
"""
JARVIS AI - Cursor Controller Module (Stable + Trackpad Smooth)
"""

import sys
import time
import pyautogui
from typing import List, Dict, Tuple, Optional

from utils import Logger, Config, clamp, CooldownTimer
from gesture_recognition import GestureType, Gesture


def check_macos_accessibility_permission() -> Tuple[Optional[bool], str]:
    """Check whether macOS Accessibility / CGEventPost access is granted."""
    if sys.platform != "darwin":
        return True, "non-darwin"
    try:
        import Quartz
        import ApplicationServices

        ax_trusted = bool(ApplicationServices.AXIsProcessTrusted())
        post_access = bool(Quartz.CGPreflightPostEventAccess()) if hasattr(Quartz, "CGPreflightPostEventAccess") else ax_trusted
        granted = ax_trusted or post_access
        return granted, f"AXIsProcessTrusted={ax_trusted}, CGPreflightPostEventAccess={post_access}"
    except Exception as e:
        return None, f"check_failed={e}"


class CursorController:

    def __init__(self):

        self.logger = Logger("CursorController")
        self.config = Config()

        # Screen
        self.screen_width, self.screen_height = pyautogui.size()
        self.logger.info(f"Screen size: {self.screen_width}x{self.screen_height}")
        # Vision Pro gesture smoothing
        self.gesture_history = []
        self.history_size = 5

        self.scroll_smoothing = 0.5
        self.scroll_velocity = 0.0
        self.scroll_dead_zone = 0.012
        self.scroll_speed = 100.0
        self.max_scroll_speed = 10

        # Cursor state
        self.cursor_enabled = True
        self.cursor_active = False
        self.scroll_enabled = True  # Separately gated from cursor movement

        # Cursor position
        self.cursor_x = self.screen_width // 2
        self.cursor_y = self.screen_height // 2

        # Trackpad-style motion smoothing
        self.velocity_x = 0
        self.velocity_y = 0

        self.acceleration = 0.35
        self.friction = 0.80

        # Dead zone to remove jitter
        self.dead_zone = 2

        # Click control
        self.is_clicking = False
        self.click_cooldown = CooldownTimer(0.25)

        # Scroll control
        self.scroll_cooldown = CooldownTimer(0.15)
        self.last_scroll_y: Optional[float] = None

        pyautogui.FAILSAFE = True
        pyautogui.PAUSE = 0

        self._last_diag_log_time = 0.0
        self._permission_warned = False
        self._last_move_executed = False

        granted, perm_detail = check_macos_accessibility_permission()
        if granted is False:
            self._permission_warned = True
            self.logger.warning(
                f"macOS Accessibility/Input permission missing ({perm_detail}). "
                "Grant Accessibility permission to your terminal/Python app in System Settings -> "
                "Privacy & Security -> Accessibility so PyAutoGUI can move the pointer."
            )
        else:
            self.logger.info(f"macOS cursor permission check: {perm_detail}")

        self.logger.info("Cursor Controller ready")

    # ---------------------------------------------------------

    def reset_scroll_state(self):
        """Reset two-finger scroll baseline and momentum."""
        self.last_scroll_y = None
        self.scroll_velocity = 0.0

    # ---------------------------------------------------------

    def update(self, gestures: List[Gesture], hand_data: Dict):

        cursor_on = getattr(self, "cursor_enabled", True)
        scroll_on = getattr(self, "scroll_enabled", False)

        if not cursor_on and not scroll_on:
            self.reset_scroll_state()
            return

        if not scroll_on:
            self.reset_scroll_state()

        if not gestures:
            self.reset_scroll_state()
            self.is_clicking = False
            return

        for gesture in gestures:
            self._process_gesture(gesture)

        moved = False
        if cursor_on:
            moved = self._update_cursor_position(gestures)
            self.cursor_x = clamp(self.cursor_x, 5, self.screen_width - 5)
            self.cursor_y = clamp(self.cursor_y, 5, self.screen_height - 5)

        if not moved and gestures:
            now = time.time()
            if now - getattr(self, "_last_diag_log_time", 0.0) >= 0.5:
                self._last_diag_log_time = now
                gesture_names = [g.type.value for g in gestures]
                self.logger.info(
                    f"[DIAG][Cursor] cursor_enabled={self.cursor_enabled}, "
                    f"cursor_active={self.cursor_active}, scroll_enabled={scroll_on}, "
                    f"gestures={gesture_names}, move_executed=False"
                )

    # ---------------------------------------------------------

    def _process_gesture(self, gesture: Gesture):

        gesture_type = gesture.type
        cursor_on = getattr(self, "cursor_enabled", True)
        scroll_on = getattr(self, "scroll_enabled", False)

        # Two-finger vertical scroll (separately gated from cursor control)
        if gesture_type == GestureType.TWO_FINGER:
            self.is_clicking = False
            if scroll_on:
                self._handle_two_finger_scroll(gesture)
            else:
                self.reset_scroll_state()
            return

        # Any non-scroll gesture resets scroll baseline
        self.reset_scroll_state()

        if not cursor_on:
            return

        # Activate cursor
        if gesture_type == GestureType.THUMB_UP:

            if not self.cursor_active:
                self.cursor_active = True
                self.logger.info("Cursor ACTIVATED")
            return

        # Deactivate cursor
        if gesture_type == GestureType.THUMB_DOWN:

            if self.cursor_active:
                self.cursor_active = False
                self.logger.info("Cursor DEACTIVATED")
            return

        # Ignore unrelated gestures when cursor active
        if self.cursor_active and gesture_type not in [
            GestureType.POINT,
            GestureType.CLOSED_FIST
        ]:
            return

        # Click
        # Click (single click lock)
        if gesture_type == GestureType.CLOSED_FIST and self.cursor_active:

            if not self.is_clicking:

                pyautogui.click()
                self.logger.debug("Mouse Click")

                self.is_clicking = True

            return

        # Reset click when fist opens
        if gesture_type != GestureType.CLOSED_FIST:
            self.is_clicking = False

    # ---------------------------------------------------------

    def _handle_two_finger_scroll(self, gesture: Gesture):
        """Scroll vertically based on relative Y change with dead zone, smoothing, and speed limit."""
        if not gesture.data or "scroll_y" not in gesture.data:
            return

        current_y = float(gesture.data["scroll_y"])
        last_y = getattr(self, "last_scroll_y", None)

        # First frame establishes baseline without scrolling
        if last_y is None or last_y == 0:
            self.last_scroll_y = current_y
            self.scroll_velocity = 0.0
            return

        delta = current_y - last_y
        dead_zone = getattr(self, "scroll_dead_zone", 0.012)

        # Filter stationary hand / camera jitter
        if abs(delta) < dead_zone:
            self.scroll_velocity = 0.0
            return

        smoothing = getattr(self, "scroll_smoothing", 0.5)
        speed = getattr(self, "scroll_speed", 100.0)
        max_step = int(getattr(self, "max_scroll_speed", 10))

        # Upward hand movement (delta < 0) -> positive scroll UP
        # Downward hand movement (delta > 0) -> negative scroll DOWN
        target_velocity = -delta * speed
        self.scroll_velocity = (getattr(self, "scroll_velocity", 0.0) * smoothing) + (target_velocity * (1.0 - smoothing))

        scroll_amount = int(round(self.scroll_velocity))
        if scroll_amount == 0:
            scroll_amount = 1 if target_velocity > 0 else -1
        scroll_amount = int(clamp(scroll_amount, -max_step, max_step))

        scroll_executed = False
        try:
            pyautogui.scroll(scroll_amount)
            scroll_executed = True
        except Exception as e:
            self.logger.error(f"Scroll error: {e}")

        self.last_scroll_y = current_y

        now = time.time()
        if now - getattr(self, "_last_diag_log_time", 0.0) >= 0.5:
            self._last_diag_log_time = now
            self.logger.info(
                f"[DIAG][Scroll] scroll_enabled={self.scroll_enabled}, "
                f"y={current_y:.3f}, delta={delta:.4f}, "
                f"scroll_amount={scroll_amount}, scroll_executed={scroll_executed}"
            )

    # ---------------------------------------------------------

    def _update_cursor_position(self, gestures: List[Gesture]) -> bool:

        if not self.cursor_active:
            return False

        point_gesture = None

        for g in gestures:
            if g.type == GestureType.POINT:
                point_gesture = g
                break

        if not point_gesture:
            return False

        raw_px, raw_py = point_gesture.position

        # Vision Pro smoothing
        self.gesture_history.append((raw_px, raw_py))

        if len(self.gesture_history) > self.history_size:
            self.gesture_history.pop(0)

        px = sum(p[0] for p in self.gesture_history) / len(self.gesture_history)
        py = sum(p[1] for p in self.gesture_history) / len(self.gesture_history)

        # Convert normalized coords → screen coords
        target_x = px * self.screen_width
        target_y = py * self.screen_height

        target_x = clamp(target_x, 10, self.screen_width - 10)
        target_y = clamp(target_y, 10, self.screen_height - 10)

        dx = target_x - self.cursor_x
        dy = target_y - self.cursor_y

        # Remove micro jitter
        if abs(dx) < self.dead_zone:
            dx = 0

        if abs(dy) < self.dead_zone:
            dy = 0

        # Velocity acceleration
        self.velocity_x += dx * self.acceleration
        self.velocity_y += dy * self.acceleration

        # Friction smoothing
        self.velocity_x *= self.friction
        self.velocity_y *= self.friction

        # Update cursor position
        self.cursor_x += self.velocity_x
        self.cursor_y += self.velocity_y

        move_x = int(clamp(self.cursor_x, 5, self.screen_width - 5))
        move_y = int(clamp(self.cursor_y, 5, self.screen_height - 5))
        move_executed = False

        try:
            pyautogui.moveTo(move_x, move_y)
            move_executed = True
        except Exception as e:
            self.logger.error(f"Cursor move error: {e}")

        self._last_move_executed = move_executed

        now = time.time()
        if now - getattr(self, "_last_diag_log_time", 0.0) >= 0.5:
            self._last_diag_log_time = now
            granted, perm_detail = check_macos_accessibility_permission()
            if granted is False and not getattr(self, "_permission_warned", False):
                self._permission_warned = True
                self.logger.warning(
                    f"macOS Accessibility/Input permission missing ({perm_detail}); "
                    "OS may ignore CGEventPost mouse movement."
                )
            self.logger.info(
                f"[DIAG][Cursor] cursor_enabled={self.cursor_enabled}, "
                f"cursor_active={self.cursor_active}, "
                f"hand_coords=({raw_px:.3f}, {raw_py:.3f}), "
                f"screen_coords=({move_x}, {move_y}), "
                f"move_executed={move_executed}, perm=({perm_detail})"
            )

        return move_executed

    # ---------------------------------------------------------

    def _handle_scroll(self, hand_y: float):

        if not self.scroll_cooldown.is_ready():
            return

        if self.last_scroll_y != 0:

            delta = hand_y - self.last_scroll_y

            if abs(delta) > 0.02:

                scroll_amount = int(delta * 400)

                try:
                    pyautogui.scroll(-scroll_amount)
                    self.logger.debug(f"Scrolling {scroll_amount}")

                except Exception as e:
                    self.logger.error(f"Scroll error: {e}")

        self.last_scroll_y = hand_y
        self.scroll_cooldown.trigger()

    # ---------------------------------------------------------

    def get_cursor_position(self) -> Tuple[int, int]:
        return (int(self.cursor_x), int(self.cursor_y))

    # ---------------------------------------------------------

    def cleanup(self):

        self.logger.info("Cleaning up Cursor Controller")

        if self.is_clicking:
            try:
                pyautogui.mouseUp()
            except:
                pass