#!/usr/bin/env python3
"""
JARVIS AI Operating System Interface
=====================================
Main orchestrator module that initializes and coordinates all subsystems.

Author: JARVIS AI Team
Version: 1.0.0
"""

import sys
import threading
import time
import signal
from typing import Optional, Dict, List
import cv2
import numpy as np
import speech_recognition as sr

# Import JARVIS modules
from voice_assistant import VoiceAssistant
from hand_tracking import HandTracker
from gesture_recognition import GestureRecognizer
from cursor_controller import CursorController
from system_controller import SystemController
from ai_chat_module import AIChatModule
from ai_core import ModeManager, OperatingMode, register_system_intelligence_tools
from agent_pipeline import AgentPipeline
from system_tools import (
    LocalToolGateway,
    ToolAuditLogger,
    register_default_foundation_tools,
    register_terminal_tools,
)
from ui_holographic_overlay import HolographicUI
from jarvis_visuals import JarvisVisuals
from utils import Logger, Config, PerformanceMonitor

# Optional Qt signal bridge for Dashboard integration
try:
    from PySide6.QtCore import QObject, Signal
    HAS_QT = True

    class JARVISSignals(QObject):
        """Thread-safe Qt signal bridge for delivering live frames, chat updates, and mode changes to the Dashboard."""
        frame_ready = Signal(object)  # np.ndarray (BGR frame)
        chat_entry_added = Signal(str, str, str)  # (role, text, source)
        mode_changed = Signal(str)  # active mode string ('chat' | 'think' | 'agent')
except ImportError:
    HAS_QT = False
    JARVISSignals = None


class JARVISAISystem:
    """
    Main JARVIS AI System class that orchestrates all modules.

    This class initializes and manages:
    - Voice Assistant (speech recognition & synthesis)
    - Hand Tracking & Gesture Recognition
    - Cursor Control (gesture-based mouse)
    - System Control (app launching, volume, etc.)
    - AI Chat Module
    - Holographic UI Overlay
    """

    def __init__(self):
        """Initialize the JARVIS AI System."""
        self.logger = Logger("JARVIS")
        self.config = Config()
        self.running = False
        self.mode = "hybrid"  # "voice", "gesture", or "hybrid"

        # Chat Mode state (initialized for Phase 2 compatibility, but not used in Phase 3B)
        self.chat_mode_active = False
        self.chat_mode_history = []  # Track chat mode conversation history
        self._last_command_time = 0.0
        self._command_cooldown = 0.5

        # Audio feedback loop prevention
        self._tts_active = threading.Event()  # Set when TTS is playing
        self._microphone_paused = threading.Event()  # Set when microphone capture should wait
        self._audio_settling_seconds = 0.3  # Time for speaker audio to disappear
        self._tts_post_discard_seconds = 0.3  # Time to discard captured audio after TTS
        self._tts_last_completion_time = 0.0  # Timestamp when TTS finished
        self._tts_discard_window_active = False  # Flag to discard audio after TTS

        # Interruption state for barge-in support
        self._interrupted = False  # Flag set when interruption command is detected

        # Performance monitoring
        self.perf_monitor = PerformanceMonitor()

        # Qt signal bridge (used when Dashboard is active)
        self.signals = JARVISSignals() if HAS_QT else None
        self._video_thread: Optional[threading.Thread] = None
        self._gesture_thread: Optional[threading.Thread] = None
        self._voice_thread: Optional[threading.Thread] = None
        self._greeting_thread: Optional[threading.Thread] = None

        # Subsystem enable flags (CLI OpenCV mode defaults to ON; Dashboard mode syncs to OFF)
        self._subsystem_lock = threading.RLock()
        self._hand_tracking_enabled = True
        self._gesture_recognition_enabled = True
        self._cursor_control_enabled = True
        self._scroll_control_enabled = True
        self._clear_tracking_pending = False
        self._voice_lock = threading.RLock()
        self._voice_enabled = True
        self._voice_generation = 0
        self._ai_chat_lock = threading.RLock()
        self._camera_open_error = False
        self._camera_stream_active = False

        # Initialize modules
        self.logger.info("Initializing JARVIS AI System...")
        self._init_modules()

        # Setup signal handlers for graceful shutdown
        signal.signal(signal.SIGINT, self._signal_handler)
        signal.signal(signal.SIGTERM, self._signal_handler)

        self.logger.info("JARVIS AI System initialized successfully!")

    def _init_modules(self):
        """Initialize all JARVIS subsystems."""
        try:
            # Voice Assistant
            self.logger.info("Loading Voice Assistant module...")
            self.voice_assistant = VoiceAssistant()

            # Hand Tracking
            self.logger.info("Loading Hand Tracking module...")
            self.hand_tracker = HandTracker()

            # Gesture Recognition
            self.logger.info("Loading Gesture Recognition module...")
            self.gesture_recognizer = GestureRecognizer()

            # Cursor Controller
            self.logger.info("Loading Cursor Controller module...")
            self.cursor_controller = CursorController()

            # System Controller
            self.logger.info("Loading System Controller module...")
            self.system_controller = SystemController()

            # AI Chat Module, Local Tool Gateway, & Independent Mode Manager (Chat / Think / Agent)
            self.logger.info("Loading AI Chat Module...")
            self.ai_chat = AIChatModule()
            self.tool_gateway = register_system_intelligence_tools(
                register_terminal_tools(
                    register_default_foundation_tools(
                        LocalToolGateway(audit_logger=ToolAuditLogger(logger=self.logger))
                    )
                )
            )
            self.agent_pipeline = AgentPipeline(logger=self.logger, tool_gateway=self.tool_gateway)
            self.mode_manager = ModeManager(
                ai_chat=self.ai_chat,
                agent_pipeline=self.agent_pipeline,
                tool_gateway=self.tool_gateway,
                default_mode=OperatingMode.CHAT,
                logger=self.logger,
            )
            self.mode_manager.add_listener(self._on_mode_changed)

            # Holographic UI
            self.logger.info("Loading Holographic UI...")
            self.holo_ui = HolographicUI()

            # Jarvis Visuals
            self.logger.info("Loading Jarvis Visuals...")
            self.visuals = JarvisVisuals()

        except Exception as e:
            self.logger.error(f"Failed to initialize modules: {e}")
            raise

    def _signal_handler(self, signum, frame):
        """Handle shutdown signals gracefully."""
        self.logger.info("Shutdown signal received. Stopping JARVIS...")
        self.shutdown()
        sys.exit(0)

    def _enable_chat_mode(self):
        """Enable Chat Mode with conversation history."""
        self.chat_mode_active = True
        self.logger.info("Chat Mode enabled")
        # Clear histories to prevent history leakage from previous sessions
        if hasattr(self, 'ai_chat') and hasattr(self.ai_chat, 'conversation_history'):
            self.ai_chat.conversation_history = []
        # Clear chat_mode_history as well
        if hasattr(self, 'chat_mode_history'):
            self.chat_mode_history = []

    def _disable_chat_mode(self):
        """Disable Chat Mode and clear history."""
        self.chat_mode_active = False
        history_count = len(self.ai_chat.conversation_history) if hasattr(self, 'ai_chat') else 0
        # Clear AIChatModule history
        if hasattr(self, 'ai_chat') and hasattr(self.ai_chat, 'conversation_history'):
            self.ai_chat.conversation_history = []
        # Clear chat_mode_history as well
        if hasattr(self, 'chat_mode_history'):
            self.chat_mode_history = []
        self.logger.info(f"Chat Mode disabled, cleared {history_count} session entries")

    @property
    def voice_enabled(self) -> bool:
        """Whether voice listening, command processing, and TTS output are active."""
        return getattr(self, "_voice_enabled", True)

    @voice_enabled.setter
    def voice_enabled(self, enabled: bool):
        enabled = bool(enabled)
        lock = getattr(self, "_voice_lock", None)
        if lock is None:
            lock = threading.RLock()
            self._voice_lock = lock
        with lock:
            previous = getattr(self, "_voice_enabled", True)
            self._voice_enabled = enabled
            if enabled != previous:
                self._voice_generation = getattr(self, "_voice_generation", 0) + 1
            va = getattr(self, "voice_assistant", None)
            if va is not None:
                va.enabled = enabled
            if not enabled:
                tts_active = getattr(self, "_tts_active", None)
                if tts_active is not None:
                    tts_active.clear()
                self._tts_discard_window_active = False
                if va is not None:
                    va.stop_speaking()
            logger = getattr(self, "logger", None)
            if logger is not None:
                logger.info(
                    f"Voice control {'enabled' if enabled else 'disabled'} "
                    f"(generation={getattr(self, '_voice_generation', 0)})"
                )

    def _speak_and_wait(self, text: str, settling_time: float = None):
        """
        Speak text while the continuous microphone capture remains available for barge-in.

        This method:
        1. Signals that TTS is active (normal command routing pauses; barge-in remains active)
        2. Speaks the text synchronously
        3. Waits for speech processing completion + settling period
        4. Restores listening state with post-TTS discard window
        5. Returns True on success, False on failure (or interruption)

        Args:
            text: Text to speak
            settling_time: Seconds to wait after speech ends (default: 0.3)

        Returns:
            True if speech completed successfully, False if interrupted or failed
        """
        if settling_time is None:
            settling_time = self._audio_settling_seconds

        if not text or not text.strip() or not self.voice_enabled:
            return False

        entry_generation = getattr(self, "_voice_generation", 0)

        # Signal TTS is active. VoiceAssistant keeps capturing for barge-in while
        # the normal command consumer stays paused.
        self._tts_active.set()

        try:
            self.logger.info("TTS active: normal commands paused; barge-in capture remains active")
            tts_success = self.voice_assistant.speak(text, block=True)

            # Check if speech was interrupted (barge-in) or Voice was disabled
            if not tts_success or not self.voice_enabled or getattr(self, "_voice_generation", 0) != entry_generation:
                self.logger.info("TTS was interrupted by barge-in command or Voice disable")
                # Speech process was terminated by interrupt_speech()/stop_speaking()
                if self.voice_enabled:
                    self._tts_last_completion_time = time.time()
                    self._tts_discard_window_active = True
                return False

            self.logger.debug("TTS synthesis completed successfully")

            # Use configured speech rate to estimate actual playback duration
            # Rishi voice rate is approximately 2.5 words per second for natural pace
            estimated_duration = (len(text.split()) / 2.5) + settling_time
            self.logger.debug(f"Estimated TTS duration: {estimated_duration:.2f}s (settling: {settling_time}s)")

            self.logger.debug(f"Waiting {estimated_duration:.2f}s for audio to settle")

            # Wait in short slices so Voice OFF or shutdown interrupts immediately
            wait_deadline = time.monotonic() + max(0.0, estimated_duration)
            while getattr(self, "running", True) and self.voice_enabled:
                if getattr(self, "_voice_generation", 0) != entry_generation:
                    return False
                remaining = wait_deadline - time.monotonic()
                if remaining <= 0:
                    break
                time.sleep(min(0.05, remaining))

            if not self.voice_enabled or not getattr(self, "running", True):
                return False

            self.logger.debug("TTS playback and settling period completed")
            return True

        except Exception as e:
            self.logger.error(f"TTS error: {e}")
            return False

        finally:
            self._tts_active.clear()
            if self.voice_enabled and getattr(self, "running", True):
                # Record TTS completion time for post-discard window
                self._tts_last_completion_time = time.time()
                # Enable post-TTS discard window to prevent capturing own speech
                self._tts_discard_window_active = True
                if hasattr(self.voice_assistant, "_listening_announced"):
                    self.voice_assistant._listening_announced = False
                self.logger.info("Microphone listening resumed with post-TTS discard window")
            else:
                self._tts_discard_window_active = False
                self.logger.debug("TTS stopped; microphone listening remains disabled (Voice OFF)")

    @staticmethod
    def _empty_hand_data() -> Dict:
        """Return empty hand-tracking data structure."""
        return {
            'hands_detected': 0,
            'landmarks': [],
            'handedness': [],
            'bounding_boxes': [],
            'finger_states': [],
        }

    def _clear_hand_tracking_state(self):
        """Clear stale hand-tracking detections and visual trails."""
        hand_tracker = getattr(self, "hand_tracker", None)
        if hand_tracker is not None and hasattr(hand_tracker, "detected_hands"):
            hand_tracker.detected_hands.clear()
        visuals = getattr(self, "visuals", None)
        if visuals is not None and hasattr(visuals, "clear_trails"):
            visuals.clear_trails()
        cursor = getattr(self, "cursor_controller", None)
        if cursor is not None and hasattr(cursor, "reset_scroll_state"):
            cursor.reset_scroll_state()

    def _reset_gesture_state(self):
        """Clear stale gesture recognizer lock/stability state."""
        recognizer = getattr(self, "gesture_recognizer", None)
        if recognizer is not None:
            if hasattr(recognizer, "stable_frames"):
                recognizer.stable_frames = 0
            if hasattr(recognizer, "last_gesture"):
                from gesture_recognition import GestureType
                recognizer.last_gesture = GestureType.NONE
            if hasattr(recognizer, "locked_gesture"):
                from gesture_recognition import GestureType
                recognizer.locked_gesture = GestureType.NONE

    @property
    def hand_tracking_enabled(self) -> bool:
        lock = getattr(self, "_subsystem_lock", None)
        if lock is not None:
            with lock:
                return getattr(self, "_hand_tracking_enabled", True)
        return getattr(self, "_hand_tracking_enabled", True)

    @hand_tracking_enabled.setter
    def hand_tracking_enabled(self, value: bool):
        enabled = bool(value)
        vt = getattr(self, "_video_thread", None)
        vt_alive = vt is not None and vt.is_alive()
        lock = getattr(self, "_subsystem_lock", None)
        if lock is not None:
            with lock:
                self._hand_tracking_enabled = enabled
                if not enabled:
                    self._clear_tracking_pending = vt_alive
        else:
            self._hand_tracking_enabled = enabled
            if not enabled:
                self._clear_tracking_pending = vt_alive

        if not enabled and not vt_alive:
            self._clear_hand_tracking_state()

    @property
    def gesture_recognition_enabled(self) -> bool:
        lock = getattr(self, "_subsystem_lock", None)
        if lock is not None:
            with lock:
                return getattr(self, "_gesture_recognition_enabled", True)
        return getattr(self, "_gesture_recognition_enabled", True)

    @gesture_recognition_enabled.setter
    def gesture_recognition_enabled(self, value: bool):
        enabled = bool(value)
        lock = getattr(self, "_subsystem_lock", None)
        if lock is not None:
            with lock:
                self._gesture_recognition_enabled = enabled
        else:
            self._gesture_recognition_enabled = enabled
        if not enabled:
            self._reset_gesture_state()

    @property
    def cursor_control_enabled(self) -> bool:
        lock = getattr(self, "_subsystem_lock", None)
        if lock is not None:
            with lock:
                return getattr(self, "_cursor_control_enabled", True)
        return getattr(self, "_cursor_control_enabled", True)

    @cursor_control_enabled.setter
    def cursor_control_enabled(self, value: bool):
        enabled = bool(value)
        lock = getattr(self, "_subsystem_lock", None)
        if lock is not None:
            with lock:
                self._cursor_control_enabled = enabled
        else:
            self._cursor_control_enabled = enabled
        cursor = getattr(self, "cursor_controller", None)
        if cursor is not None:
            if hasattr(cursor, "cursor_enabled"):
                cursor.cursor_enabled = enabled
            if hasattr(cursor, "cursor_active"):
                cursor.cursor_active = enabled
            if not enabled:
                if hasattr(cursor, "velocity_x"):
                    cursor.velocity_x = 0
                if hasattr(cursor, "velocity_y"):
                    cursor.velocity_y = 0
                if hasattr(cursor, "gesture_history"):
                    cursor.gesture_history.clear()

    @property
    def scroll_control_enabled(self) -> bool:
        lock = getattr(self, "_subsystem_lock", None)
        if lock is not None:
            with lock:
                return getattr(self, "_scroll_control_enabled", True)
        return getattr(self, "_scroll_control_enabled", True)

    @scroll_control_enabled.setter
    def scroll_control_enabled(self, value: bool):
        enabled = bool(value)
        lock = getattr(self, "_subsystem_lock", None)
        if lock is not None:
            with lock:
                self._scroll_control_enabled = enabled
        else:
            self._scroll_control_enabled = enabled
        cursor = getattr(self, "cursor_controller", None)
        if cursor is not None:
            if hasattr(cursor, "scroll_enabled"):
                cursor.scroll_enabled = enabled
            if not enabled and hasattr(cursor, "reset_scroll_state"):
                cursor.reset_scroll_state()

    def start(self):
        """Start the JARVIS AI System."""
        self.logger.info("Starting JARVIS AI System...")
        self.running = True

        # Welcome message - use coordinated speech to prevent feedback loop
        self._speak_and_wait("JARVIS online. Systems operational. How may I assist you, Sir?")

        # Start voice assistant in separate thread
        voice_thread = threading.Thread(target=self._voice_loop, daemon=True)
        voice_thread.start()

        # Start gesture control in separate thread
        gesture_thread = threading.Thread(target=self._gesture_loop, daemon=True)
        gesture_thread.start()

        # Main UI loop (runs in main thread for OpenCV)
        self._main_loop(show_opencv_window=True)

    def start_background(self, speak_greeting: bool = True):
        """Start JARVIS loops in background threads for PySide6 Dashboard mode."""
        if self.running:
            return
        self.logger.info("Starting JARVIS AI System (dashboard mode)...")
        self.running = True

        def _start_voice_with_greeting():
            if speak_greeting and self.voice_enabled:
                self._speak_and_wait("JARVIS online. Systems operational. How may I assist you, Sir?")
            if self.running:
                vt = getattr(self, "_voice_thread", None)
                if vt is None or not vt.is_alive():
                    self._voice_thread = threading.Thread(target=self._voice_loop, daemon=True)
                    self._voice_thread.start()

        gt = getattr(self, "_greeting_thread", None)
        if gt is None or not gt.is_alive():
            self._greeting_thread = threading.Thread(target=_start_voice_with_greeting, daemon=True)
            self._greeting_thread.start()

        if self.gesture_recognition_enabled:
            gesture_thread = getattr(self, "_gesture_thread", None)
            if gesture_thread is None or not gesture_thread.is_alive():
                self._gesture_thread = threading.Thread(target=self._gesture_loop, daemon=True)
                self._gesture_thread.start()

        if self._video_thread is None or not self._video_thread.is_alive():
            self._video_thread = threading.Thread(
                target=self._main_loop,
                kwargs={"show_opencv_window": False},
                daemon=True,
            )
            self._video_thread.start()

    def _voice_loop(self):
        """Background thread for voice command processing with barge-in support."""
        self.logger.info("Voice assistant thread started")

        # Track last error time to prevent rapid retry loops
        last_error_time = 0.0
        error_cooldown = 1.0  # Wait 1 second after an error before retrying

        while self.running:
            try:
                # Check if we're enabled and have speech recognition available
                if not self.voice_enabled or not self.voice_assistant.enabled:
                    self.voice_assistant.is_listening = False
                    self._tts_active.clear()
                    self._tts_discard_window_active = False
                    time.sleep(0.2)
                    continue

                if not self.voice_assistant.recognizer or not self.voice_assistant.microphone:
                    self.logger.warning("Voice assistant not properly initialized")
                    time.sleep(1.0)
                    continue

                # Barge-in recognition is handled inside VoiceAssistant from the
                # single continuous capture stream.  Do not enter the microphone
                # here: this thread may be blocked waiting for synchronous TTS.
                if self._tts_active.is_set():
                    time.sleep(0.05)
                    continue

                # Listen for a voice command when not in TTS
                command = self.voice_assistant.listen_for_command(timeout=3.0)

                if not self.voice_enabled or not self.voice_assistant.enabled:
                    if command:
                        self.logger.info("Voice disabled during listen; discarding recognized command")
                    continue

                if command:
                    current_time = time.time()

                    # Check if we're in post-TTS discard window - discard non-interruption audio
                    if self._tts_discard_window_active:
                        time_since_tts = current_time - self._tts_last_completion_time
                        if time_since_tts < self._tts_post_discard_seconds:
                            self.logger.debug(f"Discarding captured audio during post-TTS discard window ({time_since_tts:.2f}s since TTS)")
                            continue
                        else:
                            # Discard window expired - clear flag
                            self._tts_discard_window_active = False

                    # Simple cooldown to prevent rapid reprocessing of same command
                    if current_time - self._last_command_time < self._command_cooldown:
                        continue
                    self._last_command_time = current_time

                    if not self.voice_enabled or not self.voice_assistant.enabled:
                        continue

                    self.logger.info(f"Voice command received: {command}")
                    self._process_voice_command(command)

            except sr.WaitTimeoutError:
                # Normal timeout - continue listening
                pass
            except sr.RequestError as e:
                # API/network error - implement backoff
                current_time = time.time()
                if current_time - last_error_time > error_cooldown:
                    self.logger.error(f"STT API error: {e}")
                    last_error_time = current_time
            except Exception as e:
                # Other errors - implement backoff to prevent rapid retry
                current_time = time.time()
                if current_time - last_error_time > error_cooldown:
                    self.logger.error(f"Voice loop error: {e}")
                    last_error_time = current_time

            time.sleep(0.05)

    def _gesture_loop(self):
        """Background thread for gesture processing."""
        self.logger.info("Gesture control thread started")

        while self.running:
            try:
                # Process gestures (actual frame processing happens in main loop)
                time.sleep(0.016)  # ~60 FPS target

            except Exception as e:
                self.logger.error(f"Gesture loop error: {e}")

    def _main_loop(self, show_opencv_window: bool = True):
        """Main loop for video processing and UI rendering."""
        self.logger.info("Entering main processing loop...")

        # Initialize webcam
        cap = cv2.VideoCapture(0)
        if not cap.isOpened():
            self._camera_open_error = True
            self._camera_stream_active = False
            self.logger.error("Failed to open webcam!")
            return
        self._camera_open_error = False
        self._camera_stream_active = True

        # Set camera properties for optimal performance
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        cap.set(cv2.CAP_PROP_FPS, 30)

        prev_ht_enabled = self.hand_tracking_enabled
        prev_gesture_names: List[str] = []
        last_diag_log_time = 0.0
        first_diag_logged = False

        try:
            while self.running:
                # Start frame timing
                self.perf_monitor.start_frame()

                # Capture frame
                ret, frame = cap.read()
                if not ret:
                    self.logger.warning("Failed to capture frame")
                    if not show_opencv_window:
                        time.sleep(0.01)
                    continue

                # Flip frame for mirror effect
                frame = cv2.flip(frame, 1)

                ht_enabled = self.hand_tracking_enabled
                gr_enabled = ht_enabled and self.gesture_recognition_enabled
                cc_enabled = gr_enabled and self.cursor_control_enabled
                sc_enabled = gr_enabled and self.scroll_control_enabled

                # Process hand tracking only when enabled
                process_frame_called = False
                if ht_enabled:
                    process_frame_called = True
                    try:
                        hand_data = self.hand_tracker.process_frame(frame)
                    except Exception as e:
                        self.logger.error(f"Hand tracking process_frame error: {e}")
                        hand_data = self._empty_hand_data()
                else:
                    if prev_ht_enabled or getattr(self, "_clear_tracking_pending", False):
                        self._clear_hand_tracking_state()
                        self._clear_tracking_pending = False
                    hand_data = self._empty_hand_data()

                # Recognize gestures only when Hand Tracking and Gesture Recognition are enabled
                if gr_enabled:
                    gestures = self.gesture_recognizer.recognize(hand_data)
                    for g in gestures:
                        self.logger.debug(f"GESTURE: {g.type} {g.data}")
                else:
                    gestures = []

                # Update cursor/scroll controller when Gesture Recognition and either Cursor or Scroll is enabled
                if cc_enabled or sc_enabled:
                    self.cursor_controller.update(gestures, hand_data)
                else:
                    if hasattr(self.cursor_controller, "reset_scroll_state"):
                        self.cursor_controller.reset_scroll_state()

                # Draw detected hand landmarks when Hand Tracking is ON
                display_frame = frame
                drew_landmarks = False
                if (
                    ht_enabled
                    and hand_data.get('hands_detected', 0) > 0
                    and hasattr(self.hand_tracker, 'draw_landmarks')
                ):
                    display_frame = self.hand_tracker.draw_landmarks(frame, hand_data)
                    drew_landmarks = True

                # Create holographic overlay
                overlay = self.holo_ui.create_overlay(
                    display_frame,
                    hand_data,
                    gestures,
                    self.voice_assistant.is_listening,
                    self.perf_monitor.fps
                )

                # Add Jarvis visual effects
                overlay = self.visuals.apply_effects(overlay, hand_data)

                # Emit processed frame to Qt Dashboard bridge if available
                signals = getattr(self, "signals", None)
                if signals is not None:
                    signals.frame_ready.emit(overlay.copy())

                # Rate-limited diagnostic logging (state/gesture transitions or once per second)
                now = time.time()
                gesture_names = [g.type.value for g in gestures]
                if (
                    (not first_diag_logged)
                    or (ht_enabled != prev_ht_enabled)
                    or (gesture_names != prev_gesture_names)
                    or (now - last_diag_log_time >= 1.0)
                ):
                    first_diag_logged = True
                    last_diag_log_time = now
                    landmarks_list = hand_data.get('landmarks', []) if isinstance(hand_data, dict) else []
                    first_lm_len = len(landmarks_list[0]) if landmarks_list else 0
                    point_positions = [
                        (round(g.position[0], 3), round(g.position[1], 3))
                        for g in gestures
                        if g.type.value == "point" and g.position is not None
                    ]
                    cursor_active = getattr(self.cursor_controller, "cursor_active", False)
                    self.logger.info(
                        f"[DIAG][Loop] ht_enabled={ht_enabled}, gr_enabled={gr_enabled}, cc_enabled={cc_enabled}, "
                        f"process_frame_called={process_frame_called}, "
                        f"hands_detected={hand_data.get('hands_detected', 0)}, "
                        f"gestures={gesture_names}, point_coords={point_positions}, cursor_active={cursor_active}, "
                        f"hand_data_keys={sorted(hand_data.keys())}, "
                        f"landmarks_count={len(landmarks_list)}, first_lm_len={first_lm_len}, "
                        f"drew_landmarks={drew_landmarks}, "
                        f"same_pipeline_frame={overlay is not None and (not drew_landmarks or display_frame is not frame)}"
                    )

                prev_ht_enabled = ht_enabled
                prev_gesture_names = gesture_names

                if show_opencv_window:
                    # Display the result
                    cv2.imshow("JARVIS AI Interface", overlay)

                    # Check for keyboard input
                    key = cv2.waitKey(1) & 0xFF
                    if key == ord('q'):
                        break
                    elif key == ord('v'):
                        self.voice_assistant.toggle_listening()
                    elif key == ord('g'):
                        self.cursor_controller.toggle_enabled()
                    elif key == ord('h'):
                        self.holo_ui.toggle_hud()
                    elif key == ord('s'):
                        self.system_controller.take_screenshot()
                        self.voice_assistant.speak("Screenshot captured, Sir.")
                else:
                    time.sleep(0.001)

                # End frame timing
                self.perf_monitor.end_frame()

        finally:
            self._camera_stream_active = False
            cap.release()
            if show_opencv_window:
                cv2.destroyAllWindows()

    def _emit_chat_entry(self, role: str, text: str, source: str = "voice"):
        """Emit a chat entry to the Dashboard via Qt signals without blocking."""
        signals = getattr(self, "signals", None)
        cleaned = (text or "").strip()
        if signals is not None and cleaned and hasattr(signals, "chat_entry_added"):
            try:
                signals.chat_entry_added.emit(role, cleaned, source)
            except RuntimeError:
                pass

    def _on_mode_changed(self, mode: OperatingMode):
        """Broadcast active operating mode change to connected Dashboard UI safely."""
        signals = getattr(self, "signals", None)
        if signals is not None and hasattr(signals, "mode_changed"):
            try:
                signals.mode_changed.emit(mode.value)
            except RuntimeError:
                pass

    def _query_ai_chat(self, query: str, history=None, source: str = "voice") -> str:
        """Query the active mode pipeline safely across voice and dashboard workers."""
        lock = getattr(self, "_ai_chat_lock", None)
        mode_mgr = getattr(self, "mode_manager", None)

        def _dispatch():
            if mode_mgr is not None:
                return mode_mgr.process_request(query, source=source, history=history)
            return self.ai_chat.process_query(query, history=history)

        if lock is not None:
            with lock:
                return _dispatch()
        return _dispatch()

    def _process_voice_command(self, command: str):
        """
        Process voice commands and execute appropriate actions.

        Args:
            command: The recognized voice command string
        """
        if not self.voice_enabled:
            self.logger.info("Voice disabled; ignoring voice command")
            return

        entry_generation = getattr(self, "_voice_generation", 0)
        command = command.lower().strip()
        has_wake_word = "jarvis" in command

        self.logger.info(f"Processing voice command (wake word: {has_wake_word}): {command}")

        # Strip wake word if present for processing
        if has_wake_word:
            command = command.replace("jarvis", "").strip()

        # Handle empty command (wake word only or just whitespace)
        if not command:
            self.logger.info("Empty command after wake word removal - responding locally")
            self._speak_and_wait("Yes, I'm listening.")
            return

        # Helper to speak responses with logging and TTS coordination
        def speak_response(text, settling_time=None):
            """Speak a response with microphone pause coordination."""
            if not self.voice_enabled or getattr(self, "_voice_generation", 0) != entry_generation:
                self.logger.info("Voice disabled mid-processing; discarding delayed response")
                return
            if text and text.strip():
                self.logger.info(f"Speaking response: {text[:80]}{'...' if len(text) > 80 else ''}")
                self._speak_and_wait(text, settling_time)
            else:
                self.logger.warning("TTS response empty or None")
                self._speak_and_wait("I did not receive a response. Please try again.", settling_time)

        # Open applications
        if "open youtube" in command:
            self.system_controller.open_browser("https://youtube.com")
            self._speak_and_wait("Opening YouTube for you, Sir.")

        elif "open google" in command:
            self.system_controller.open_browser("https://google.com")
            self._speak_and_wait("Opening Google, Sir.")

        elif "open vs code" in command or "open code" in command:
            self.system_controller.open_application("code")
            self._speak_and_wait("Opening Visual Studio Code, Sir.")

        elif "open browser" in command or "open chrome" in command:
            self.system_controller.open_browser()
            self._speak_and_wait("Opening browser, Sir.")

        # Media control
        elif "play music" in command or "play song" in command:
            self.system_controller.media_play()
            self._speak_and_wait("Playing music, Sir.")

        elif "pause" in command or "stop music" in command:
            self.system_controller.media_pause()
            self._speak_and_wait("Music paused.")

        elif "next song" in command or "next track" in command:
            self.system_controller.media_next()
            self._speak_and_wait("Playing next track.")

        # Volume control
        elif "increase volume" in command or "volume up" in command:
            self.system_controller.volume_up()
            self._speak_and_wait("Volume increased.")

        elif "decrease volume" in command or "volume down" in command:
            self.system_controller.volume_down()
            self._speak_and_wait("Volume decreased.")

        elif "mute" in command:
            self.system_controller.volume_mute()
            self._speak_and_wait("Audio muted.")

        # System control
        elif "take screenshot" in command or "capture screen" in command:
            self.system_controller.take_screenshot()
            self._speak_and_wait("Screenshot captured, Sir.")

        elif "switch window" in command or "alt tab" in command:
            self.system_controller.switch_window()
            self._speak_and_wait("Switching window.")

        elif "minimize" in command:
            self.system_controller.minimize_window()
            self._speak_and_wait("Window minimized.")

        elif "maximize" in command:
            self.system_controller.maximize_window()
            self._speak_and_wait("Window maximized.")

        # AI Chat queries
        elif "what is" in command or "explain" in command or "tell me" in command:
            self.logger.info(f"AI query received: {command}")
            if not self.voice_enabled or getattr(self, "_voice_generation", 0) != entry_generation:
                return
            user_prompt = command.replace("jarvis", "").strip()
            # Use Chat Mode history for context-aware responses
            # In Chat Mode, use the ai_chat module's internal history for context
            history = self.ai_chat.conversation_history if self.chat_mode_active else []
            self._emit_chat_entry("user", user_prompt, "voice")
            response = self._query_ai_chat(user_prompt, history=history)
            if not self.voice_enabled or getattr(self, "_voice_generation", 0) != entry_generation:
                self.logger.info("Voice disabled while AI query was pending; discarding response")
                return
            self._emit_chat_entry("assistant", response, "voice")
            speak_response(response)

        # Weather query (placeholder)
        elif "weather" in command:
            if not self.voice_enabled or getattr(self, "_voice_generation", 0) != entry_generation:
                return
            response = self.ai_chat.get_weather()
            speak_response(response)

        # Time query
        elif "time" in command:
            from datetime import datetime
            current_time = datetime.now().strftime("%I:%M %p")
            speak_response(f"The current time is {current_time}, Sir.")

        # Chat Mode control (works with or without wake word)
        elif "chat mode on" in command or "enable chat mode" in command or "start chat" in command:
            if self.chat_mode_active:
                speak_response("Chat Mode is already active.")
            else:
                self._enable_chat_mode()
                speak_response("Chat Mode activated. I'll remember our conversation context. Say 'chat mode off' to disable.")

        elif "chat mode off" in command or "disable chat mode" in command or "stop chat" in command:
            if not self.chat_mode_active:
                speak_response("Chat Mode is not currently active.")
            else:
                self._disable_chat_mode()
                speak_response("Chat Mode deactivated. Goodbye!")

        # Explicit operating-mode switches (CHAT / THINK / AGENT)
        elif any(phrase in command for phrase in ("switch to think mode", "enable think mode", "think mode")):
            if getattr(self, "mode_manager", None) is not None:
                self.mode_manager.set_mode(OperatingMode.THINK)
                speak_response("Think mode activated, Sir.")
            return

        elif any(phrase in command for phrase in ("switch to agent mode", "enable agent mode", "agent mode")):
            if getattr(self, "mode_manager", None) is not None:
                self.mode_manager.set_mode(OperatingMode.AGENT)
                speak_response("Agent mode activated, Sir.")
            return

        elif any(phrase in command for phrase in ("switch to chat mode",)):
            if getattr(self, "mode_manager", None) is not None:
                self.mode_manager.set_mode(OperatingMode.CHAT)
                speak_response("Chat mode activated, Sir.")
            return

        # Barge-in interruption commands (also useful when issued just as TTS ends).
        elif command in ("stop", "quiet", "shut up", "be quiet", "cancel", "stop talking"):
            self.logger.info("Interruption command received")
            self._interrupted = True  # Mark interruption for cleanup
            if self.voice_assistant.interrupt_speech():
                self.logger.info("Speech interrupted successfully")
            else:
                self.logger.info("No speech was active to interrupt")
            # Clear interruption flag
            self._interrupted = False
            return

        # Shutdown
        elif "shutdown" in command or "goodbye" in command or "sleep" in command:
            self.logger.info("Shutdown command received")
            speak_response("Shutting down systems. Goodbye, Sir.")
            self.shutdown()
            return

        # Help
        elif "help" in command:
            speak_response(
                "I can help you with voice commands like: open applications, "
                "control media, adjust volume, take screenshots, and answer questions. "
                "You can also use hand gestures to control the cursor."
            )

        else:
            # Try AI chat for unknown commands
            self.logger.info(f"Unknown command, querying AI: {command}")
            # Strip wake word again (defensive) and check for empty
            ai_query = command.replace("jarvis", "").strip()
            if not ai_query:
                self._speak_and_wait("Yes, I'm listening.")
            else:
                if not self.voice_enabled or getattr(self, "_voice_generation", 0) != entry_generation:
                    return
                # Use Chat Mode history for context-aware responses
                # In Chat Mode, use the ai_chat module's internal history for context
                history = self.ai_chat.conversation_history if self.chat_mode_active else []
                self._emit_chat_entry("user", ai_query, "voice")
                response = self._query_ai_chat(ai_query, history=history)
                if not self.voice_enabled or getattr(self, "_voice_generation", 0) != entry_generation:
                    self.logger.info("Voice disabled while AI query was pending; discarding response")
                    return
                mode_mgr = getattr(self, "mode_manager", None)
                orch = getattr(mode_mgr, "orchestrator", None) if mode_mgr is not None else None
                chat_display = getattr(orch, "last_display_response", None) or response
                self._emit_chat_entry("assistant", chat_display, "voice")
                speak_response(response)

    def shutdown(self):
        """Gracefully shutdown the JARVIS AI System."""
        # Shutting down JARVIS AI System...
        self.logger.info("Shutting down JARVIS AI System...")
        self.running = False

        video_thread = getattr(self, "_video_thread", None)
        if video_thread is not None and video_thread.is_alive() and video_thread is not threading.current_thread():
            video_thread.join(timeout=2.0)

        # Clear Chat Mode history if active (session-only, non-persistent)
        if self.chat_mode_active:
            history_count = len(self.ai_chat.conversation_history) if hasattr(self, 'ai_chat') else 0
            if hasattr(self, 'ai_chat') and hasattr(self.ai_chat, 'conversation_history'):
                self.ai_chat.conversation_history = []
            if hasattr(self, 'chat_mode_history'):
                self.chat_mode_history = []
            self.logger.info(f"Chat Mode deactivating on shutdown, cleared {history_count} session entries")

        # Cleanup modules in reverse order of initialization
        # AI Chat Module (closes OmniRoute session first)
        if hasattr(self, 'ai_chat') and hasattr(self.ai_chat, 'cleanup'):
            self.ai_chat.cleanup()

        # UI and Visuals
        if hasattr(self, 'visuals'):
            if hasattr(self.visuals, 'cleanup'):
                self.visuals.cleanup()
        if hasattr(self, 'holo_ui'):
            if hasattr(self.holo_ui, 'cleanup'):
                self.holo_ui.cleanup()

        # Voice Assistant
        if hasattr(self, 'voice_assistant'):
            self.voice_assistant.cleanup()

        # Hand Tracking and Gesture Control
        if hasattr(self, 'hand_tracker'):
            self.hand_tracker.cleanup()
        if hasattr(self, 'cursor_controller'):
            self.cursor_controller.cleanup()

        self.logger.info("JARVIS AI System shutdown complete.")


def main():
    """Main entry point for JARVIS AI System."""
    print("=" * 60)
    print("  JARVIS AI Operating System Interface v1.0")
    print("  " + "=" * 56)
    print()
    print("  Voice Commands: Say 'Jarvis' followed by your command")
    print("  Gestures: Use hand gestures to control the cursor")
    print()
    print("  Keyboard Shortcuts:")
    print("    'Q' - Quit")
    print("    'V' - Toggle voice listening")
    print("    'G' - Toggle gesture control")
    print("    'H' - Toggle HUD display")
    print("    'S' - Take screenshot")
    print("=" * 60)
    print()

    if "--dashboard" in sys.argv:
        from gui.dashboard import main as dashboard_main
        dashboard_main()
        return

    try:
        jarvis = JARVISAISystem()
        jarvis.start()
    except Exception as e:
        print(f"Fatal error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
