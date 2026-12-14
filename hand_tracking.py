#!/usr/bin/env python3
"""
JARVIS AI - Hand Tracking Module
=================================
Real-time hand tracking using MediaPipe Hands.

Features:
- 21 hand landmark detection
- Multi-hand tracking (up to 2 hands)
- Landmark visualization
- Hand bounding box calculation
- Finger state detection
"""

import cv2
import numpy as np
import mediapipe as mp
from typing import List, Dict, Tuple, Optional, Any
from dataclasses import dataclass

from utils import Logger, Config


@dataclass
class HandLandmarks:
    """Data class for storing hand landmark information."""
    landmarks: List[Tuple[float, float, float]]  # x, y, z coordinates
    handedness: str  # 'Left' or 'Right'
    confidence: float
    
    
class HandTracker:
    """
    Hand tracking class using MediaPipe Hands.
    
    Detects and tracks 21 hand landmarks in real-time.
    Supports multi-hand tracking with confidence filtering.
    """
    
    # MediaPipe hand landmark indices
    WRIST = 0
    THUMB_CMC = 1
    THUMB_MCP = 2
    THUMB_IP = 3
    THUMB_TIP = 4
    INDEX_MCP = 5
    INDEX_PIP = 6
    INDEX_DIP = 7
    INDEX_TIP = 8
    MIDDLE_MCP = 9
    MIDDLE_PIP = 10
    MIDDLE_DIP = 11
    MIDDLE_TIP = 12
    RING_MCP = 13
    RING_PIP = 14
    RING_DIP = 15
    RING_TIP = 16
    PINKY_MCP = 17
    PINKY_PIP = 18
    PINKY_DIP = 19
    PINKY_TIP = 20
    
    # Finger tip indices
    FINGER_TIPS = [THUMB_TIP, INDEX_TIP, MIDDLE_TIP, RING_TIP, PINKY_TIP]
    
    def __init__(self):
        """Initialize the Hand Tracker."""
        self.logger = Logger("HandTracker")
        self.config = Config()
        
        # Initialize MediaPipe Hands
        self.mp_hands = mp.solutions.hands
        self.hands = self.mp_hands.Hands(
            static_image_mode=False,
            max_num_hands=self.config.max_num_hands,
            min_detection_confidence=self.config.hand_detection_confidence,
            min_tracking_confidence=self.config.hand_tracking_confidence
        )
        
        # Drawing utilities
        self.mp_drawing = mp.solutions.drawing_utils
        self.mp_drawing_styles = mp.solutions.drawing_styles
        
        # Tracking state
        self.detected_hands: List[HandLandmarks] = []
        self.frame_count = 0
        
        self.logger.info("Hand Tracker initialized")
        
    def process_frame(self, frame: np.ndarray) -> Dict[str, Any]:
        """
        Process a video frame to detect and track hands.
        
        Args:
            frame: Input video frame (BGR format)
            
        Returns:
            Dictionary containing hand tracking data
        """
        self.frame_count += 1
        
        # Convert BGR to RGB
        small = cv2.resize(frame, (640, 480))
        rgb_frame = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
        
        # Process with MediaPipe
        results = self.hands.process(rgb_frame)
        
        # Clear previous detections
        self.detected_hands.clear()
        
        hand_data = {
            'hands_detected': 0,
            'landmarks': [],
            'handedness': [],
            'bounding_boxes': [],
            'finger_states': []
        }
        
        if results.multi_hand_landmarks:
            hand_data['hands_detected'] = len(results.multi_hand_landmarks)
            
            for idx, (hand_landmarks, handedness) in enumerate(
                zip(results.multi_hand_landmarks, results.multi_handedness)
            ):
                # Extract landmark coordinates
                landmarks = []
                for lm in hand_landmarks.landmark:
                    landmarks.append((lm.x, lm.y, lm.z))

                # ---- Hand smoothing ----
                alpha = 0.7

                if len(self.detected_hands) > idx:
                    prev_landmarks = self.detected_hands[idx].landmarks

                    smoothed = []
                    for i in range(len(landmarks)):
                        x = alpha * prev_landmarks[i][0] + (1 - alpha) * landmarks[i][0]
                        y = alpha * prev_landmarks[i][1] + (1 - alpha) * landmarks[i][1]
                        z = alpha * prev_landmarks[i][2] + (1 - alpha) * landmarks[i][2]
                        smoothed.append((x, y, z))

                    landmarks = smoothed
                    


                # Get handedness
                hand_label = handedness.classification[0].label
                confidence = handedness.classification[0].score
                
                # Store hand data
                hand_obj = HandLandmarks(
                    landmarks=landmarks,
                    handedness=hand_label,
                    confidence=confidence
                )
                self.detected_hands.append(hand_obj)
                
                hand_data['landmarks'].append(landmarks)
                hand_data['handedness'].append(hand_label)
                
                # Calculate bounding box
                bbox = self._calculate_bounding_box(landmarks, frame.shape)
                hand_data['bounding_boxes'].append(bbox)
                
                # Detect finger states
                finger_states = self._detect_finger_states(landmarks)
                hand_data['finger_states'].append(finger_states)
                
        return hand_data
        
    def _calculate_bounding_box(self, landmarks: List[Tuple[float, float, float]], 
                                frame_shape: Tuple[int, ...]) -> Tuple[int, int, int, int]:
        """
        Calculate bounding box for hand landmarks.
        
        Args:
            landmarks: List of landmark coordinates
            frame_shape: Shape of the video frame
            
        Returns:
            Bounding box (x, y, width, height)
        """
        h, w = frame_shape[:2]
        
        x_coords = [lm[0] * w for lm in landmarks]
        y_coords = [lm[1] * h for lm in landmarks]
        
        x_min = int(min(x_coords))
        x_max = int(max(x_coords))
        y_min = int(min(y_coords))
        y_max = int(max(y_coords))
        
        # Add padding
        padding = 20
        x_min = max(0, x_min - padding)
        y_min = max(0, y_min - padding)
        x_max = min(w, x_max + padding)
        y_max = min(h, y_max + padding)
        
        return (x_min, y_min, x_max - x_min, y_max - y_min)
        
    def _detect_finger_states(self, landmarks: List[Tuple[float, float, float]]) -> Dict[str, bool]:
        """
        Detect whether fingers are extended or curled.
        
        Args:
            landmarks: List of landmark coordinates
            
        Returns:
            Dictionary of finger states
        """
        finger_states = {}
        
        # Check each finger (except thumb)
        fingers = ['index', 'middle', 'ring', 'pinky']
        finger_indices = [
            (self.INDEX_PIP, self.INDEX_TIP),
            (self.MIDDLE_PIP, self.MIDDLE_TIP),
            (self.RING_PIP, self.RING_TIP),
            (self.PINKY_PIP, self.PINKY_TIP)
        ]
        
        for finger, (pip_idx, tip_idx) in zip(fingers, finger_indices):
            # Finger is extended if tip is above PIP joint (y is smaller)
            # Note: y increases downward in image coordinates
            is_extended = landmarks[tip_idx][1] < landmarks[pip_idx][1]
            finger_states[finger] = is_extended
            
        # Thumb detection (different logic)
        # Thumb is extended if tip is far from pinky base
        thumb_tip = landmarks[self.THUMB_TIP]
        pinky_base = landmarks[self.PINKY_MCP]
        thumb_distance = np.sqrt(
            (thumb_tip[0] - pinky_base[0])**2 + 
            (thumb_tip[1] - pinky_base[1])**2
        )
        finger_states['thumb'] = thumb_distance > 0.15
        
        return finger_states
        
    def get_finger_tip(self, hand_idx: int = 0, finger: str = 'index') -> Optional[Tuple[float, float]]:
        """
        Get the position of a specific finger tip.
        
        Args:
            hand_idx: Index of the hand
            finger: Finger name ('thumb', 'index', 'middle', 'ring', 'pinky')
            
        Returns:
            (x, y) coordinates or None
        """
        if hand_idx >= len(self.detected_hands):
            return None
            
        finger_map = {
            'thumb': self.THUMB_TIP,
            'index': self.INDEX_TIP,
            'middle': self.MIDDLE_TIP,
            'ring': self.RING_TIP,
            'pinky': self.PINKY_TIP
        }
        
        tip_idx = finger_map.get(finger)
        if tip_idx is None:
            return None
            
        landmark = self.detected_hands[hand_idx].landmarks[tip_idx]
        return (landmark[0], landmark[1])
        
    def get_palm_center(self, hand_idx: int = 0) -> Optional[Tuple[float, float]]:
        """
        Get the center of the palm.
        
        Args:
            hand_idx: Index of the hand
            
        Returns:
            (x, y) coordinates or None
        """
        if hand_idx >= len(self.detected_hands):
            return None
            
        landmarks = self.detected_hands[hand_idx].landmarks
        
        # Use wrist and middle finger MCP as palm center reference
        wrist = landmarks[self.WRIST]
        middle_mcp = landmarks[self.MIDDLE_MCP]
        
        center_x = (wrist[0] + middle_mcp[0]) / 2
        center_y = (wrist[1] + middle_mcp[1]) / 2
        
        return (center_x, center_y)
        
    def get_hand_size(self, hand_idx: int = 0) -> float:
        """
        Get the approximate size of the hand.
        
        Args:
            hand_idx: Index of the hand
            
        Returns:
            Hand size (distance from wrist to middle finger tip)
        """
        if hand_idx >= len(self.detected_hands):
            return 0.0
            
        landmarks = self.detected_hands[hand_idx].landmarks
        
        wrist = landmarks[self.WRIST]
        middle_tip = landmarks[self.MIDDLE_TIP]
        
        distance = np.sqrt(
            (wrist[0] - middle_tip[0])**2 +
            (wrist[1] - middle_tip[1])**2
        )
        
        return distance
        
    def is_finger_extended(self, hand_idx: int, finger: str) -> bool:
        """
        Check if a specific finger is extended.
        
        Args:
            hand_idx: Index of the hand
            finger: Finger name
            
        Returns:
            True if finger is extended
        """
        if hand_idx >= len(self.detected_hands):
            return False
            
        finger_states = self._detect_finger_states(
            self.detected_hands[hand_idx].landmarks
        )
        
        return finger_states.get(finger, False)
        
    def draw_landmarks(self, frame: np.ndarray, hand_data: Dict[str, Any],
                       color: Tuple[int, int, int] = (255, 255, 0)) -> np.ndarray:
        """
        Draw all 21 hand landmarks and finger/palm connections on the frame.

        Args:
            frame: Input frame
            hand_data: Hand tracking data
            color: Connection line color (BGR)

        Returns:
            Frame with full hand skeleton landmarks drawn
        """
        output = frame.copy()

        if 'landmarks' not in hand_data or not hand_data['landmarks']:
            return output

        h, w = frame.shape[:2]
        mp_hands = getattr(self, "mp_hands", None) or mp.solutions.hands
        connections = mp_hands.HAND_CONNECTIONS
        finger_tips = set(getattr(self, "FINGER_TIPS", self.FINGER_TIPS))

        connection_color = color
        joint_color = (0, 165, 255)   # Orange (BGR) for wrist & joints
        tip_color = (0, 255, 0)       # Bright Green (BGR) for fingertips

        for landmarks in hand_data['landmarks']:
            points = [(int(lm[0] * w), int(lm[1] * h)) for lm in landmarks]

            # Draw all MediaPipe finger & palm connections
            for start_idx, end_idx in connections:
                if 0 <= start_idx < len(points) and 0 <= end_idx < len(points):
                    cv2.line(
                        output,
                        points[start_idx],
                        points[end_idx],
                        connection_color,
                        2,
                        cv2.LINE_AA,
                    )

            # Draw all 21 landmarks, distinguishing fingertips from joints
            for i, pt in enumerate(points):
                if i in finger_tips:
                    cv2.circle(output, pt, 7, tip_color, -1, cv2.LINE_AA)
                else:
                    cv2.circle(output, pt, 5, joint_color, -1, cv2.LINE_AA)

        return output
        
    def get_distance_between_landmarks(self, hand_idx: int, 
                                       landmark1: int, landmark2: int) -> float:
        """
        Calculate distance between two landmarks.
        
        Args:
            hand_idx: Index of the hand
            landmark1: First landmark index
            landmark2: Second landmark index
            
        Returns:
            Distance between landmarks
        """
        if hand_idx >= len(self.detected_hands):
            return 0.0
            
        landmarks = self.detected_hands[hand_idx].landmarks
        
        if landmark1 >= len(landmarks) or landmark2 >= len(landmarks):
            return 0.0
            
        lm1 = landmarks[landmark1]
        lm2 = landmarks[landmark2]
        
        return np.sqrt(
            (lm1[0] - lm2[0])**2 +
            (lm1[1] - lm2[1])**2
        )
        
    def cleanup(self):
        """Clean up resources."""
        self.logger.info("Cleaning up Hand Tracker...")
        if self.hands:
            self.hands.close()


# Test the module if run directly
if __name__ == "__main__":
    print("Testing Hand Tracker...")
    
    tracker = HandTracker()
    
    cap = cv2.VideoCapture(0)
    
    while True:
        ret, frame = cap.read()
        if not ret:
            break
            
        frame = cv2.flip(frame, 1)
        
        # Process frame
        hand_data = tracker.process_frame(frame)
        alpha = 0.7

        if self.detected_hands:
            prev = self.detected_hands[-1].landmarks
            for i in range(len(landmarks)):
                x = alpha * prev[i][0] + (1-alpha) * landmarks[i][0]
                y = alpha * prev[i][1] + (1-alpha) * landmarks[i][1]
                z = alpha * prev[i][2] + (1-alpha) * landmarks[i][2]
                landmarks[i] = (x,y,z)
        
        # Draw landmarks
        output = tracker.draw_landmarks(frame, hand_data)
        
        # Display info
        cv2.putText(output, f"Hands: {hand_data['hands_detected']}", 
                    (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 2)
        
        cv2.imshow("Hand Tracking Test", output)
        
        if cv2.waitKey(1) & 0xFF == ord('q'):
            break
            
    cap.release()
    cv2.destroyAllWindows()
    tracker.cleanup()
