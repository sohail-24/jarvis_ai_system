"""Injected-frame tests for the single-owner microphone barge-in path."""

import queue
import threading
import time
from unittest.mock import MagicMock

import speech_recognition as sr

from voice_assistant import VoiceAssistant


class FakeMicrophone:
    SAMPLE_RATE = 16000
    SAMPLE_WIDTH = 2
    CHUNK = 160


def make_assistant():
    """Construct the frame-routing portion without opening real hardware."""
    assistant = VoiceAssistant.__new__(VoiceAssistant)
    assistant.logger = MagicMock()
    assistant.microphone = FakeMicrophone()
    assistant.recognizer = MagicMock()
    assistant.recognizer.energy_threshold = 100
    assistant._audio_frames = queue.Queue()
    assistant._barge_in_active = threading.Event()
    assistant._barge_in_stop = threading.Event()
    assistant._interrupt_requested = threading.Event()
    assistant._interruption_phrases = {
        "stop", "quiet", "shut up", "be quiet", "cancel", "stop talking",
    }
    assistant._barge_in_thread = None
    assistant._speech_process = None
    assistant.is_speaking = True
    return assistant


def put_phrase(assistant, voiced_frames=4, silence_frames=40):
    for _ in range(voiced_frames):
        assistant._audio_frames.put(b"\xff\x7f" * assistant.microphone.CHUNK)
    for _ in range(silence_frames):
        assistant._audio_frames.put(b"\x00\x00" * assistant.microphone.CHUNK)


def test_injected_frames_are_converted_to_audio_data():
    assistant = make_assistant()
    put_phrase(assistant)
    audio = assistant._next_phrase_audio(timeout=0.5, phrase_time_limit=1.0)
    assert isinstance(audio, sr.AudioData)
    assert len(audio.frame_data) > 0


def test_confirmed_barge_in_uses_injected_audio_and_terminates_process():
    assistant = make_assistant()
    process = MagicMock()
    process.poll.return_value = None
    assistant._speech_process = process
    assistant.recognizer.recognize_google.return_value = "Jarvis stop"
    assistant._start_barge_in_detector()
    put_phrase(assistant)
    assistant._barge_in_thread.join(timeout=1.0)

    assert assistant._interrupt_requested.is_set()
    process.terminate.assert_called_once()
    assert not assistant._barge_in_active.is_set()


def test_non_interruption_phrase_does_not_stop_speech():
    assistant = make_assistant()
    process = MagicMock()
    process.poll.return_value = None
    assistant._speech_process = process
    assistant.recognizer.recognize_google.return_value = "what is the weather"
    assistant._start_barge_in_detector()
    put_phrase(assistant)
    time.sleep(0.1)
    assistant._stop_barge_in_detector()

    assert not assistant._interrupt_requested.is_set()
    process.terminate.assert_not_called()


def test_second_interruption_after_cleanup_is_not_stale():
    assistant = make_assistant()
    first = MagicMock()
    first.poll.return_value = None
    assistant._speech_process = first
    assistant.recognizer.recognize_google.return_value = "stop"
    assistant._start_barge_in_detector()
    put_phrase(assistant)
    assistant._barge_in_thread.join(timeout=1.0)
    assert assistant._interrupt_requested.is_set()

    # Mirrors speak(): a completed interruption must not affect the next reply.
    assistant.clear_interrupt()
    second = MagicMock()
    second.poll.return_value = None
    assistant._speech_process = second
    assistant.recognizer.recognize_google.return_value = "Jarvis quiet"
    assistant._start_barge_in_detector()
    put_phrase(assistant)
    assistant._barge_in_thread.join(timeout=1.0)

    first.terminate.assert_called_once()
    second.terminate.assert_called_once()
    assert assistant._interrupt_requested.is_set()


def test_capture_owner_enters_microphone_once():
    assistant = make_assistant()
    entered = threading.Event()
    release = threading.Event()

    class Stream:
        def read(self, *_args, **_kwargs):
            release.wait(0.2)
            return b"\x00\x00" * FakeMicrophone.CHUNK

    class Source(FakeMicrophone):
        stream = Stream()
        enters = 0
        def __enter__(self):
            self.enters += 1
            entered.set()
            return self
        def __exit__(self, *_args):
            return False

    source = Source()
    assistant.microphone = source
    assistant._stop_capture = threading.Event()
    assistant._capture_ready = threading.Event()
    assistant._capture_error = None
    thread = threading.Thread(target=assistant._capture_audio_loop)
    thread.start()
    assert entered.wait(0.5)
    # Frame consumers never enter Microphone, including during TTS.
    assert source.enters == 1
    assistant._stop_capture.set()
    release.set()
    thread.join(timeout=1.0)
