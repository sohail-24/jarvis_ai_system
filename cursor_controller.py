#!/usr/bin/env python3
"""
JARVIS AI - Cursor Controller Module (Stable + Trackpad Smooth)
"""

import pyautogui
from typing import List, Dict, Tuple

from utils import Logger, Config, clamp, CooldownTimer
from gesture_recognition import GestureType, Gesture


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

        self.scroll_smoothing = 0.7
        self.scroll_velocity = 0

        # Cursor state
        self.cursor_enabled = True
        self.cursor_active = False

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
        self.last_scroll_y = 0

        pyautogui.FAILSAFE = True
        pyautogui.PAUSE = 0

        self.logger.info("Cursor Controller ready")

    # ---------------------------------------------------------

    def update(self, gestures: List[Gesture], hand_data: Dict):

        if not self.cursor_enabled:
            return

        for gesture in gestures:
            self._process_gesture(gesture)

        self._update_cursor_position(gestures)
        self.cursor_x = clamp(self.cursor_x, 5, self.screen_width - 5)
        self.cursor_y = clamp(self.cursor_y, 5, self.screen_height - 5)

    # ---------------------------------------------------------

    def _process_gesture(self, gesture: Gesture):

        gesture_type = gesture.type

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

        # Scroll
        # ---------------------------------------------------------
        # Two Finger Scroll (Smooth + Direction Stable)

        if gesture_type == GestureType.TWO_FINGER:

            if gesture.data and "scroll_y" in gesture.data:

                current_y = gesture.data["scroll_y"]

                # first frame calibration
                if self.last_scroll_y == 0:
                    self.last_scroll_y = current_y
                    return

                delta = current_y - self.last_scroll_y

                # Ignore tiny jitter
                if abs(delta) < 0.003:
                    return

                # Slow smooth scroll
                scroll_speed = 120
                self.scroll_velocity = (self.scroll_velocity * self.scroll_smoothing) + (delta * scroll_speed)
                scroll_amount = int(self.scroll_velocity)

                try:
                    pyautogui.scroll(-scroll_amount)

                except Exception as e:
                    self.logger.error(f"Scroll error: {e}")

                self.last_scroll_y = current_y

        if gesture_type != GestureType.TWO_FINGER:
            self.last_scroll_y = 0

    # ---------------------------------------------------------

    def _update_cursor_position(self, gestures: List[Gesture]):

        if not self.cursor_active:
            return

        point_gesture = None

        for g in gestures:
            if g.type == GestureType.POINT:
                point_gesture = g
                break

        if not point_gesture:
            return

        px, py = point_gesture.position

        # Vision Pro smoothing
        self.gesture_history.append((px, py))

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

        try:
            pyautogui.moveTo(int(self.cursor_x), int(self.cursor_y))
        except Exception as e:
            self.logger.error(f"Cursor move error: {e}")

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