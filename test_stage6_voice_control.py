"""
Stage 6 Tests: Voice ON/OFF Master Control across dashboard, main loop, and VoiceAssistant.
"""

import logging
import os
import queue
import sys
import threading
import time
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

sys.path.insert(0, os.path.dirname(__file__))

from PySide6.QtWidgets import QApplication
import speech_recognition as sr
from gui.dashboard import Dashboard
from main import JARVISAISystem
from utils import Logger
from voice_assistant import VoiceAssistant


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app


def make_test_voice_assistant():
    """Construct a VoiceAssistant without hardware microphone/TTS initialization."""
    va = VoiceAssistant.__new__(VoiceAssistant)
    va.logger = logging.getLogger("test_stage6_va")
    va._enabled = True
    va.is_listening = False
    va.is_speaking = False
    va.command_queue = queue.Queue()
    va.tts_engine = None
    va._speech_process = None
    va._interrupt_requested = threading.Event()
    va._barge_in_stop = threading.Event()
    va._barge_in_active = threading.Event()
    va._barge_in_thread = None
    va._stop_capture = threading.Event()
    va._capture_ready = threading.Event()
    va._capture_error = None
    va._audio_frames = queue.Queue(maxsize=32)
    va._interruption_phrases = {"stop", "quiet", "shut up", "be quiet", "cancel", "stop talking"}
    va.recognizer = MagicMock()
    va.microphone = SimpleNamespace(SAMPLE_RATE=16000, SAMPLE_WIDTH=2, CHUNK=1024)
    return va


def make_test_jarvis_system(va=None):
    """Construct a JARVISAISystem without opening camera or mic hardware."""
    jarvis = JARVISAISystem.__new__(JARVISAISystem)
    jarvis.logger = logging.getLogger("test_stage6_jarvis")
    jarvis.running = True
    jarvis._voice_lock = threading.RLock()
    jarvis._voice_enabled = True
    jarvis._voice_generation = 0
    jarvis._subsystem_lock = threading.RLock()
    jarvis._hand_tracking_enabled = False
    jarvis._gesture_recognition_enabled = False
    jarvis._cursor_control_enabled = False
    jarvis._scroll_control_enabled = False
    jarvis._clear_tracking_pending = False
    jarvis.chat_mode_active = False
    jarvis.chat_mode_history = []
    jarvis._tts_active = threading.Event()
    jarvis._tts_last_completion_time = 0.0
    jarvis._tts_discard_window_active = False
    jarvis._tts_post_discard_seconds = 0.4
    jarvis._audio_settling_seconds = 0.3
    jarvis._last_command_time = 0.0
    jarvis._command_cooldown = 0.0
    jarvis._interrupted = False
    jarvis.voice_assistant = va or make_test_voice_assistant()
    jarvis.ai_chat = MagicMock()
    jarvis.ai_chat.conversation_history = []
    jarvis.system_controller = MagicMock()
    jarvis._voice_thread = None
    jarvis._greeting_thread = None
    jarvis._gesture_thread = None
    jarvis._video_thread = None
    return jarvis


def test_voice_assistant_off_stops_listening_and_tts_and_drains_queues():
    va = make_test_voice_assistant()
    va._audio_frames.put(b"\x01\x00" * 1024)
    va.command_queue.put("stale speech")

    # Switching OFF drains pending frames and speech queue cleanly
    va.enabled = False
    assert va.enabled is False
    assert va.is_listening is False
    assert va._audio_frames.empty()
    assert va.command_queue.empty()

    # Listening and TTS refuse to run while OFF
    assert va.listen_for_command(timeout=0.1) is None
    assert va.speak("Hello", block=False) is False
    va.recognizer.recognize_google.assert_not_called()
    assert va.command_queue.empty()


def test_voice_assistant_discards_capture_frames_and_aborts_inflight_recognition_when_off():
    va = make_test_voice_assistant()

    # Simulate _capture_audio_loop gating when disabled: one frame read while OFF, then stopped
    frames_read = [b"\x00\x10" * 1024]

    class FakeStream:
        def read(self, chunk, exception_on_overflow=False):
            if frames_read:
                va._stop_capture.set()
                return frames_read.pop(0)
            va._stop_capture.set()
            return b""

    class FakeMic:
        SAMPLE_RATE = 16000
        SAMPLE_WIDTH = 2
        CHUNK = 1024

        def __enter__(self):
            return SimpleNamespace(stream=FakeStream(), CHUNK=1024)

        def __exit__(self, exc_type, exc, tb):
            return False

    va.microphone = FakeMic()
    va.enabled = False
    va._capture_audio_loop()
    assert va._audio_frames.empty()

    # If enabled is turned OFF during _next_phrase_audio / recognize_google, command is discarded
    va.enabled = True
    va.recognizer.energy_threshold = 300
    loud_frame = b"\xff\x3f" * 1024
    va._audio_frames.put(loud_frame)

    def recognize_then_disable(audio, language="en-IN"):
        va.enabled = False
        return "what is python"

    va.recognizer.recognize_google.side_effect = recognize_then_disable
    assert va.listen_for_command(timeout=0.5) is None


def test_voice_off_discards_recognized_command_without_ai_request():
    jarvis = make_test_jarvis_system()
    listen_calls = []

    def fake_listen(timeout=3.0):
        listen_calls.append(timeout)
        # Simulate user switching Voice OFF just as listen_for_command returns
        jarvis.voice_enabled = False
        jarvis.running = False
        return "what is artificial intelligence"

    jarvis.voice_assistant.listen_for_command = fake_listen
    jarvis._voice_loop()

    assert len(listen_calls) == 1
    jarvis.ai_chat.process_query.assert_not_called()

    # Direct invocation while Voice OFF also skips AI request and TTS
    jarvis._process_voice_command("what is gravity")
    jarvis.ai_chat.process_query.assert_not_called()


def test_voice_off_mid_ai_query_suppresses_delayed_response_and_preserves_hand_tracking():
    jarvis = make_test_jarvis_system()
    jarvis._hand_tracking_enabled = True
    jarvis._gesture_recognition_enabled = True
    jarvis._cursor_control_enabled = True
    jarvis._speak_and_wait = MagicMock()

    ai_started = threading.Event()
    allow_ai_finish = threading.Event()

    def slow_ai_query(prompt, history=None):
        ai_started.set()
        allow_ai_finish.wait(timeout=2.0)
        return "Delayed response that must never be spoken"

    jarvis.ai_chat.process_query.side_effect = slow_ai_query

    worker = threading.Thread(
        target=jarvis._process_voice_command,
        args=("what is the speed of light",),
        daemon=True,
    )
    worker.start()
    assert ai_started.wait(timeout=1.0)

    # User switches Voice OFF (and even quickly ON again -> new generation) before AI returns
    jarvis.voice_enabled = False
    allow_ai_finish.set()
    worker.join(timeout=2.0)

    jarvis._speak_and_wait.assert_not_called()
    assert jarvis.hand_tracking_enabled is True
    assert jarvis.gesture_recognition_enabled is True
    assert jarvis.cursor_control_enabled is True


def test_speak_and_wait_aborts_settling_immediately_when_voice_disabled():
    jarvis = make_test_jarvis_system()
    jarvis.voice_assistant.speak = MagicMock(return_value=True)

    def disable_soon():
        time.sleep(0.08)
        jarvis.voice_enabled = False

    t = threading.Thread(target=disable_soon, daemon=True)
    t.start()
    start = time.monotonic()
    result = jarvis._speak_and_wait("Short test", settling_time=2.0)
    elapsed = time.monotonic() - start
    t.join(timeout=1.0)

    assert result is False
    assert elapsed < 0.8


def test_voice_off_then_on_reuses_voice_assistant_and_single_thread():
    jarvis = make_test_jarvis_system()
    original_va = jarvis.voice_assistant
    captured = []
    resumed = threading.Event()

    def fake_listen(timeout=3.0):
        if len(captured) == 0:
            jarvis.voice_enabled = False
            captured.append("disabled")
            return None
        captured.append("resumed")
        resumed.set()
        jarvis.running = False
        return "time"

    jarvis.voice_assistant.listen_for_command = fake_listen
    jarvis._speak_and_wait = MagicMock(return_value=True)

    jarvis._voice_thread = threading.Thread(target=jarvis._voice_loop, daemon=True)
    voice_thread_ref = jarvis._voice_thread
    jarvis._voice_thread.start()

    time.sleep(0.25)
    # Re-enable voice; existing thread and VoiceAssistant resume listening cleanly
    jarvis.voice_enabled = True
    assert resumed.wait(timeout=2.0)
    voice_thread_ref.join(timeout=1.0)

    assert jarvis.voice_assistant is original_va
    assert jarvis._voice_thread is voice_thread_ref
    assert "resumed" in captured
    jarvis._speak_and_wait.assert_called_once()


def test_dashboard_voice_switches_sync_backend_and_ui_offscreen(qapp):
    dashboard = Dashboard()
    jarvis = make_test_jarvis_system()
    jarvis.signals = SimpleNamespace(frame_ready=MagicMock())
    jarvis.signals.frame_ready.connect = MagicMock()

    dashboard.connect_to_jarvis_system(jarvis)

    # Initial state: Voice OFF by default (Stage 13D)
    assert dashboard.voice_enabled is False
    assert dashboard._stop_voice_button.isEnabled() is False
    assert jarvis.voice_enabled is False

    # Enable via unified Microphone control -> backend + UI ON, hand tracking untouched
    dashboard._assistant_panel._btn_mic.click()
    qapp.processEvents()
    assert dashboard.voice_enabled is True
    assert dashboard._stop_voice_button.isEnabled() is True
    assert jarvis.voice_enabled is True
    assert jarvis.hand_tracking_enabled is False

    # Toggle via hidden internal ToggleSwitchGroup hook off -> backend + UI off
    dashboard._toggle_group._checkboxes["Voice"].setChecked(False)
    qapp.processEvents()
    assert dashboard.voice_enabled is False
    assert dashboard._stop_voice_button.isEnabled() is False
    assert jarvis.voice_enabled is False
    assert jarvis.hand_tracking_enabled is False

    # Re-enable via Voice switch hook
    dashboard._toggle_group._checkboxes["Voice"].setChecked(True)
    qapp.processEvents()
    assert dashboard.voice_enabled is True
    assert dashboard._toggle_group.is_enabled("Voice") is True
    assert dashboard._stop_voice_button.isEnabled() is True
    assert jarvis.voice_enabled is True

    # Turn OFF via STOP Voice button
    dashboard._stop_voice_button.click()
    qapp.processEvents()
    assert dashboard.voice_enabled is False
    assert dashboard._toggle_group.is_enabled("Voice") is False
    assert jarvis.voice_enabled is False

    dashboard.stop()
    dashboard.close()


def test_barge_in_ignores_invalid_audio_and_never_raises_value_error():
    va = make_test_voice_assistant()
    va.is_speaking = True
    va._speech_process = MagicMock()

    # Case 1: _next_phrase_audio yields None / empty AudioData / non-AudioData
    returned = [
        None,
        sr.AudioData(b"", 16000, 2),
        "invalid-audio",
        sr.AudioData(b"\xff\x3f" * 512, 16000, 2),
    ]

    def fake_next_phrase(timeout=0.25, phrase_time_limit=1.2, stop_event=None):
        if returned:
            return returned.pop(0)
        va._barge_in_stop.set()
        raise sr.WaitTimeoutError("done")

    va._next_phrase_audio = fake_next_phrase
    va.recognizer.recognize_google.return_value = "stop"

    thread_exceptions = []
    orig_excepthook = threading.excepthook
    threading.excepthook = lambda args: thread_exceptions.append(args.exc_value)
    try:
        va._start_barge_in_detector()
        va._barge_in_thread.join(timeout=2.0)
    finally:
        threading.excepthook = orig_excepthook

    assert not thread_exceptions
    # Only the valid AudioData entry reached recognize_google
    va.recognizer.recognize_google.assert_called_once()
    assert va._interrupt_requested.is_set()

    # Case 2: recognize_google raises ValueError("audio_data must be audio data")
    va2 = make_test_voice_assistant()
    va2.is_speaking = True
    calls = 0

    def fake_phrase_then_stop(timeout=0.25, phrase_time_limit=1.2, stop_event=None):
        nonlocal calls
        calls += 1
        if calls == 1:
            return sr.AudioData(b"\xff\x3f" * 512, 16000, 2)
        va2._barge_in_stop.set()
        raise sr.WaitTimeoutError("stop")

    va2._next_phrase_audio = fake_phrase_then_stop
    va2.recognizer.recognize_google.side_effect = ValueError("audio_data must be audio data")

    threading.excepthook = lambda args: thread_exceptions.append(args.exc_value)
    try:
        va2._start_barge_in_detector()
        va2._barge_in_thread.join(timeout=2.0)
    finally:
        threading.excepthook = orig_excepthook

    assert not thread_exceptions
    assert not va2._barge_in_active.is_set()


def test_speak_and_wait_finally_does_not_resume_listening_when_voice_disabled():
    jarvis = make_test_jarvis_system()
    jarvis.logger = MagicMock()
    jarvis._tts_discard_window_active = False

    def disable_during_speak(text, block=True):
        jarvis.voice_enabled = False
        return True

    jarvis.voice_assistant.speak = disable_during_speak
    result = jarvis._speak_and_wait("Response interrupted by Voice OFF", settling_time=0.5)

    assert result is False
    assert not jarvis._tts_active.is_set()
    assert jarvis._tts_discard_window_active is False
    logged_info = [str(c) for c in jarvis.logger.info.call_args_list]
    assert not any("Microphone listening resumed" in line for line in logged_info)


def test_console_filter_routes_diag_and_debug_to_file_not_terminal():
    unique_name = f"Stage6LogTest_{time.monotonic()}"
    custom_logger = Logger(unique_name)
    console_handler = custom_logger.logger.handlers[0]
    console_filter = console_handler.filters[0]

    def make_rec(level, msg):
        return logging.LogRecord(unique_name, level, __file__, 1, msg, (), None)

    assert make_rec(logging.DEBUG, "Listening timeout").levelno < console_handler.level
    assert console_filter.filter(make_rec(logging.INFO, "[DIAG][Loop] ht_enabled=False")) is False
    assert console_filter.filter(make_rec(logging.INFO, "Command recognized: time")) is True
    assert console_filter.filter(make_rec(logging.WARNING, "[DIAG] warning")) is True
    assert console_filter.filter(make_rec(logging.ERROR, "Recognition error: fail")) is True
