#!/usr/bin/env python3
"""
JARVIS AI - Gesture Recognition Module (Vision Pro Style)
=========================================================
Stable gesture recognition system for cursor control.

Gestures:
POINT        → Move cursor
TWO_FINGER   → Scroll
CLOSED_FIST  → Click
THUMB_UP     → Activate cursor
THUMB_DOWN   → Deactivate cursor
"""

import numpy as np
from typing import Dict, List, Optional, Tuple
from enum import Enum
from dataclasses import dataclass

from utils import Logger, Config
from hand_tracking import HandTracker


# ------------------------------------------------------------
# Gesture Types
# ------------------------------------------------------------

class GestureType(Enum):

    NONE = "none"
    POINT = "point"
    TWO_FINGER = "two_finger"
    CLOSED_FIST = "closed_fist"
    THUMB_UP = "thumb_up"
    THUMB_DOWN = "thumb_down"


# ------------------------------------------------------------
# Gesture Object
# ------------------------------------------------------------

@dataclass
class Gesture:

    type: GestureType
    confidence: float
    hand_idx: int
    position: Optional[Tuple[float, float]] = None
    data: Dict = None

    def __post_init__(self):
        if self.data is None:
            self.data = {}


# ------------------------------------------------------------
# Gesture Recognizer
# ------------------------------------------------------------

class GestureRecognizer:

    def __init__(self):

        self.logger = Logger("GestureRecognizer")
        self.config = Config()

        # Vision Pro style stability engine
        self.last_gesture = GestureType.NONE
        self.locked_gesture = GestureType.NONE

        self.stable_frames = 0
        self.required_frames = 3

        self.logger.info("Gesture Recognizer initialized")

    # ------------------------------------------------------------

    def recognize(self, hand_data: Dict) -> List[Gesture]:

        if hand_data['hands_detected'] == 0:
            self.locked_gesture = GestureType.NONE
            self.stable_frames = 0
            return []

        gestures = []

        for hand_idx in range(hand_data['hands_detected']):

            gesture = self._recognize_single_hand(hand_data, hand_idx)

            if gesture:
                gestures.append(gesture)

        return self._vision_pro_filter(gestures)

    # ------------------------------------------------------------
    # Vision Pro style gesture filter
    # ------------------------------------------------------------

    def _vision_pro_filter(self, gestures: List[Gesture]) -> List[Gesture]:

        if not gestures:
            self.last_gesture = GestureType.NONE
            self.locked_gesture = GestureType.NONE
            self.stable_frames = 0
            return []

        g = gestures[0]

        if g.type == self.last_gesture:
            self.stable_frames += 1
        else:
            self.last_gesture = g.type
            self.stable_frames = 1

        if self.stable_frames >= self.required_frames:
            self.locked_gesture = g.type
            return [g]

        return []

    # ------------------------------------------------------------
    # Single Hand Recognition
    # ------------------------------------------------------------

    def _recognize_single_hand(self, hand_data: Dict, hand_idx: int):

        landmarks = hand_data['landmarks'][hand_idx]
        finger_states = hand_data['finger_states'][hand_idx]

        thumb_tip = landmarks[HandTracker.THUMB_TIP]
        index_tip = landmarks[HandTracker.INDEX_TIP]
        middle_tip = landmarks[HandTracker.MIDDLE_TIP]

        handedness = hand_data['handedness'][hand_idx]

        position = (index_tip[0], index_tip[1])

        # Count extended fingers
        extended = sum(1 for v in finger_states.values() if v)

        # --------------------------------------------------------
        # CLOSED FIST → CLICK
        # --------------------------------------------------------

        if extended == 0:

            return Gesture(
                type=GestureType.CLOSED_FIST,
                confidence=0.95,
                hand_idx=hand_idx,
                position=position,
                data={'hand': handedness}
            )

        # --------------------------------------------------------
        # TWO FINGER → VERTICAL SCROLL
        # --------------------------------------------------------

        if (
            finger_states.get('index')
            and finger_states.get('middle')
            and not finger_states.get('ring')
            and not finger_states.get('pinky')
        ):
            scroll_y = (index_tip[1] + middle_tip[1]) / 2.0
            return Gesture(
                type=GestureType.TWO_FINGER,
                confidence=0.9,
                hand_idx=hand_idx,
                position=position,
                data={
                    'scroll_y': scroll_y,
                    'hand': handedness
                }
            )

        # --------------------------------------------------------
        # POINT → CURSOR MOVE
        # --------------------------------------------------------

        if (
            finger_states.get('index')
            and not finger_states.get('middle')
            and not finger_states.get('ring')
            and not finger_states.get('pinky')
        ):

            return Gesture(
                type=GestureType.POINT,
                confidence=0.9,
                hand_idx=hand_idx,
                position=position,
                data={'hand': handedness}
            )

        # --------------------------------------------------------
        # THUMB UP / DOWN (only when other fingers are curled)
        # --------------------------------------------------------

        if (
            finger_states.get('thumb')
            and not finger_states.get('index')
            and not finger_states.get('middle')
            and not finger_states.get('ring')
            and not finger_states.get('pinky')
        ):
            thumb_state = self._detect_thumb_orientation(landmarks)

            if thumb_state == "up":

                return Gesture(
                    type=GestureType.THUMB_UP,
                    confidence=0.9,
                    hand_idx=hand_idx,
                    position=position
                )

            if thumb_state == "down":

                return Gesture(
                    type=GestureType.THUMB_DOWN,
                    confidence=0.9,
                    hand_idx=hand_idx,
                    position=position
                )

        return None

    # ------------------------------------------------------------
    # Thumb orientation detection
    # ------------------------------------------------------------

    def _detect_thumb_orientation(self, landmarks):

        thumb_tip = landmarks[HandTracker.THUMB_TIP]
        wrist = landmarks[HandTracker.WRIST]

        dy = thumb_tip[1] - wrist[1]

        if dy < -0.1:
            return "up"

        if dy > 0.1:
            return "down"

        return "neutral"

    # ------------------------------------------------------------

    def get_gesture_name(self, gesture: Gesture):

        return gesture.type.value.replace("_", " ").title()