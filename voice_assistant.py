#!/usr/bin/env python3
"""
JARVIS AI - Voice Assistant Module
===================================
Handles text-to-speech synthesis and speech recognition.

Features:
- Text-to-speech with macOS native 'say' command via subprocess
- Speech recognition with SpeechRecognition library
- Wake word detection
- Command listening and processing

NOTE: macOS pyttsx3 has a critical bug where the underlying speech
synthesis system becomes "exhausted" after runAndWait() completes,
causing subsequent calls to return immediately with no audible speech.
We use the native 'say' command via subprocess instead for reliability.
"""

import subprocess
import threading
import time
import queue
import audioop
from typing import Optional, Callable
import speech_recognition as sr
import pyttsx3

from utils import Logger, Config


class VoiceAssistant:
    """
    Voice Assistant class for JARVIS AI.

    Handles:
    - Text-to-speech synthesis using macOS native 'say' command
    - Speech recognition
    - Wake word detection
    - Command queue management
    """

    def __init__(self):
        """Initialize the Voice Assistant."""
        self.logger = Logger("VoiceAssistant")
        self.config = Config()

        # State tracking
        self.is_listening = False
        self.is_speaking = False
        self._enabled = True
        self._listening_announced = False

        # Command queue for async processing
        self.command_queue = queue.Queue()

        # Initialize speech engine (for background async speech)
        self.tts_engine = None
        self._init_tts()

        # Initialize speech recognition
        self._init_stt()

        # Barge-in state (for voice interruption support)
        self._speech_process = None  # Active subprocess running 'say'
        self._interrupt_requested = threading.Event()  # Set when interruption is requested
        self._speech_lock = threading.Lock()

        # The capture thread is the sole owner of the physical microphone.  It
        # enters the Microphone context once and routes raw frames to the
        # currently active consumer.  No recognition thread enters it.
        self._audio_capture_thread = None
        self._stop_capture = threading.Event()
        self._audio_frames = queue.Queue(maxsize=256)
        self._capture_ready = threading.Event()
        self._capture_error = None
        self._barge_in_active = threading.Event()
        self._barge_in_thread = None
        self._barge_in_stop = threading.Event()
        self._interruption_phrases = {
            "stop", "quiet", "shut up", "be quiet", "cancel", "stop talking",
        }

        # Start background threads only after every state field they use exists.
        self._start_threads()

        self.logger.info("Voice Assistant initialized")

    def _init_tts(self):
        """Initialize text-to-speech engine.

        For macOS, we use pyttsx3 for initial setup to discover available voices,
        but actual speech synthesis uses the native 'say' command for reliability.
        """
        try:
            # Use pyttsx3 to discover available voices (informational)
            self.tts_engine = pyttsx3.init()
            voices = self.tts_engine.getProperty('voices')

            # Select Rishi by exact voice ID (primary preference)
            selected_voice = None
            preferred_voice_id = self.config.voice_id

            if preferred_voice_id and voices:
                for voice in voices:
                    if voice.id == preferred_voice_id or preferred_voice_id in voice.id:
                        selected_voice = voice.id
                        self.logger.info(f"Selected preferred voice: {voice.name} ({voice.id})")
                        break

            # Fallback: Try to find Rishi by name in case ID differs
            if not selected_voice and voices:
                for voice in voices:
                    if 'rishi' in voice.name.lower():
                        selected_voice = voice.id
                        self.logger.info(f"Selected Rishi voice by name: {voice.id}")
                        break

            # Secondary fallback: Try male voice (JARVIS tradition)
            if not selected_voice and voices:
                for voice in voices:
                    if hasattr(voice, 'gender') and voice.gender == 'male':
                        selected_voice = voice.id
                        self.logger.info(f"Selected male voice: {voice.name} ({voice.id})")
                        break
                # Still no male voice, try name patterns
                if not selected_voice:
                    for voice in voices:
                        if 'male' in voice.name.lower() or 'david' in voice.name.lower():
                            selected_voice = voice.id
                            self.logger.info(f"Selected voice by name pattern: {voice.name} ({voice.id})")
                            break

            # Last resort: use first available voice
            if not selected_voice and voices:
                selected_voice = voices[0].id
                self.logger.warning(f"Using first available voice: {voices[0].id}")

            if selected_voice:
                self.tts_engine.setProperty('voice', selected_voice)

                # Verify the voice was set correctly
                current_voice_id = self.tts_engine.getProperty('voice')
                if current_voice_id == selected_voice:
                    self.logger.info(f"TTS Engine initialized with voice: {selected_voice}")
                else:
                    self.logger.warning(f"Voice mismatch - requested: {selected_voice}, actual: {current_voice_id}")
            else:
                self.logger.warning("No voices available for TTS")

            # Store selected voice for macOS say command
            # The config.voice_id is a pyttsx3 voice identifier
            # Convert to macOS say command format: "VoiceName (Language)" or just voice name
            if self.config.voice_id:
                # Extract just the voice name from the pyttsx3 ID
                # Format: "com.apple.voice.compact.en-IN.Rishi" -> "Rishi" or "Rishi (India)"
                voice_parts = self.config.voice_id.split('.')
                if len(voice_parts) >= 4:
                    voice_name = voice_parts[-1]  # Rishi
                    lang_code = voice_parts[-2]  # en-IN
                    # Map language code to display format
                    lang_map = {
                        'en-US': 'United States',
                        'en-GB': 'United Kingdom',
                        'en-IN': 'India',
                        'en-AU': 'Australia',
                        'en-CA': 'Canada'
                    }
                    lang_display = lang_map.get(lang_code, lang_code)
                    self._macos_voice = f"{voice_name} ({lang_display})"
                else:
                    self._macos_voice = self.config.voice_id
            else:
                self._macos_voice = "Rishi (India)"

        except Exception as e:
            self.logger.error(f"Failed to initialize TTS: {e}")
            self.tts_engine = None
            self._macos_voice = "Rishi (India)"  # Default fallback

    def _speak_macos(self, text: str, check_interrupt: bool = True) -> bool:
        """
        Speak text using macOS native 'say' command via subprocess.

        This is the RELIABLE method for macOS TTS that avoids the pyttsx3
        engine exhaustion bug where runAndWait() returns 0s on subsequent calls.

        Args:
            text: Text to speak
            check_interrupt: If True, check for interruption while speaking

        Returns:
            True if speech completed successfully, False if interrupted or failed
        """
        try:
            voice = self._macos_voice

            # Calculate text-length-aware timeout:
            # - Conservative: 2.5 words per second (slower than normal speaking rate)
            # - Maximum: 120 seconds to prevent genuinely stuck processes
            # - Minimum: 5 seconds for very short text
            words = len(text.split())
            estimated_timeout = min(120, max(5, (words / 2.5) + 5))

            if not self.enabled:
                return False

            # Run 'say' via Popen in both sync and async modes so stop_speaking()
            # or Voice OFF immediately terminates active playback.
            proc = subprocess.Popen(
                ['say', '-v', voice, text],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE
            )
            self._speech_process = proc

            while True:
                if (check_interrupt and self._interrupt_requested.is_set()) or not self.enabled:
                    self.logger.info("Terminating active TTS process")
                    if proc.poll() is None:
                        proc.terminate()
                        try:
                            proc.wait(timeout=0.5)
                        except subprocess.TimeoutExpired:
                            proc.kill()
                            proc.wait()
                    self._speech_process = None
                    if check_interrupt:
                        self._interrupt_requested.clear()
                    return False

                return_code = proc.poll()
                if return_code is not None:
                    self._speech_process = None
                    if return_code == 0:
                        return True
                    try:
                        proc.communicate(timeout=0.2)
                    except Exception:
                        pass
                    self.logger.warning(f"say command returned non-zero: {return_code}")
                    return False

                time.sleep(0.05)

        except subprocess.TimeoutExpired:
            self.logger.error(f"say command timed out after {estimated_timeout:.0f}s for {len(text)} chars")
            # Kill the process if still running
            if self._speech_process and self._speech_process.poll() is None:
                try:
                    self._speech_process.kill()
                except Exception:
                    pass
                self._speech_process = None
            return False
        except Exception as e:
            self.logger.error(f"say command failed: {e}")
            if self._speech_process:
                try:
                    self._speech_process.kill()
                except Exception:
                    pass
                self._speech_process = None
            return False

    def _init_stt(self):
        """Initialize speech-to-text engine."""
        try:
            self.recognizer = sr.Recognizer()
            self.microphone = sr.Microphone()

            # Adjust for ambient noise
            with self.microphone as source:
                self.recognizer.adjust_for_ambient_noise(source, duration=1)

            # Configure recognition parameters
            self.recognizer.energy_threshold = 300
            self.recognizer.dynamic_energy_threshold = True
            self.recognizer.pause_threshold = 0.8

            self.logger.info("STT Engine initialized")

        except Exception as e:
            self.logger.error(f"Failed to initialize STT: {e}")
            self.recognizer = None
            self.microphone = None

    def _start_threads(self):
        """Start background processing threads."""
        # TTS thread - handles queued speech output for async speech
        self.tts_thread = threading.Thread(target=self._tts_loop, daemon=True)
        self.tts_thread.start()

        # One capture owner; recognition consumes its queue in normal mode or
        # barge-in mode.  There is deliberately no second Microphone context.
        if self.microphone:
            self._audio_capture_thread = threading.Thread(
                target=self._capture_audio_loop, name="jarvis-audio-capture", daemon=True
            )
            self._audio_capture_thread.start()

    def _capture_audio_loop(self):
        """Read microphone frames continuously; this is the only microphone owner."""
        try:
            with self.microphone as source:
                self._capture_ready.set()
                stream = source.stream
                chunk = source.CHUNK
                while not self._stop_capture.is_set():
                    try:
                        frame = stream.read(chunk, exception_on_overflow=False)
                    except TypeError:  # Older PyAudio bindings lack this keyword.
                        frame = stream.read(chunk)
                    if not self.enabled:
                        continue
                    try:
                        self._audio_frames.put(frame, timeout=0.05)
                    except queue.Full:
                        # Keep latency bounded: discard the oldest frame, never block
                        # the hardware reader behind slow network recognition.
                        try:
                            self._audio_frames.get_nowait()
                        except queue.Empty:
                            pass
                        try:
                            self._audio_frames.put_nowait(frame)
                        except queue.Full:
                            pass
        except Exception as e:
            self._capture_error = e
            self.logger.error(f"Continuous microphone capture failed: {e}")
        finally:
            self._capture_ready.clear()

    def _drain_audio_frames(self):
        """Discard stale frames when switching between listening modes."""
        while True:
            try:
                self._audio_frames.get_nowait()
            except queue.Empty:
                return

    @staticmethod
    def _is_valid_audio_data(audio) -> bool:
        """Validate that audio is a non-empty SpeechRecognition AudioData instance."""
        if audio is None or not isinstance(audio, sr.AudioData):
            return False
        frame_data = getattr(audio, "frame_data", None)
        sample_rate = getattr(audio, "sample_rate", 0)
        sample_width = getattr(audio, "sample_width", 0)
        return (
            isinstance(frame_data, (bytes, bytearray))
            and len(frame_data) > 0
            and sample_rate > 0
            and sample_width > 0
        )

    def _next_phrase_audio(
        self,
        timeout: Optional[float],
        phrase_time_limit: float,
        stop_event: Optional[threading.Event] = None,
    ):
        """Build one short speech phrase from frames supplied by the sole owner."""
        if not self.enabled or not self.microphone:
            return None
        if stop_event is not None and stop_event.is_set():
            return None
        rate = getattr(self.microphone, "SAMPLE_RATE", 0)
        width = getattr(self.microphone, "SAMPLE_WIDTH", 0)
        chunk = getattr(self.microphone, "CHUNK", 0)
        if not rate or not width or not chunk:
            return None

        start = time.monotonic()
        voiced = []
        silence_frames = 0
        heard_voice = False
        chunk_seconds = chunk / float(rate)
        max_frames = max(1, int(phrase_time_limit / chunk_seconds))
        # Dynamic threshold is maintained by SpeechRecognition; give it a small
        # floor so silence does not create API requests.
        threshold = max(100, int(getattr(self.recognizer, "energy_threshold", 300)))

        while len(voiced) < max_frames:
            if not self.enabled or (stop_event is not None and stop_event.is_set()):
                return None
            remaining = None if timeout is None else timeout - (time.monotonic() - start)
            if remaining is not None and remaining <= 0:
                if not heard_voice:
                    raise sr.WaitTimeoutError("no speech before timeout")
                break
            try:
                frame = self._audio_frames.get(timeout=min(0.1, remaining) if remaining is not None else 0.1)
            except queue.Empty:
                continue
            if not isinstance(frame, (bytes, bytearray)) or len(frame) < width or (len(frame) % width) != 0:
                continue
            energy = audioop.rms(frame, width)
            if energy >= threshold:
                heard_voice = True
                silence_frames = 0
                voiced.append(frame)
            elif heard_voice:
                voiced.append(frame)
                silence_frames += 1
                # 0.35 s trailing silence makes interruption detection responsive.
                if silence_frames * chunk_seconds >= 0.35:
                    break

        if not self.enabled or (stop_event is not None and stop_event.is_set()):
            return None
        raw_audio = b"".join(voiced)
        if not heard_voice or not raw_audio:
            raise sr.WaitTimeoutError("no speech before timeout")
        return sr.AudioData(raw_audio, rate, width)

    def _start_barge_in_detector(self):
        """Consume actual captured frames during TTS and stop on a confirmed phrase."""
        if not self.enabled or self._barge_in_active.is_set() or not self.recognizer or not self.microphone:
            return
        self._drain_audio_frames()
        self._barge_in_stop.clear()
        self._barge_in_active.set()

        def detect():
            try:
                while not self._barge_in_stop.is_set() and self.is_speaking and self.enabled:
                    try:
                        audio = self._next_phrase_audio(
                            timeout=0.25,
                            phrase_time_limit=1.2,
                            stop_event=self._barge_in_stop,
                        )
                        if self._barge_in_stop.is_set() or not self.enabled or not self.is_speaking:
                            break
                        if not self._is_valid_audio_data(audio):
                            continue
                        text = self.recognizer.recognize_google(audio, language="en-IN").lower().strip()
                    except sr.WaitTimeoutError:
                        continue
                    except sr.UnknownValueError:
                        continue
                    except ValueError as e:
                        self.logger.debug(f"Ignored invalid barge-in audio: {e}")
                        continue
                    except sr.RequestError as e:
                        self.logger.warning(f"Barge-in recognition unavailable: {e}")
                        time.sleep(0.25)
                        continue
                    except Exception as e:
                        self.logger.warning(f"Barge-in recognition cycle error: {e}")
                        time.sleep(0.1)
                        continue
                    cleaned = " ".join(text.replace("jarvis", " ").split())
                    if cleaned in self._interruption_phrases:
                        self.logger.info(f"Barge-in phrase confirmed from microphone: {cleaned}")
                        self.interrupt_speech()
                        return
            except Exception as e:
                self.logger.error(f"Barge-in detector stopped unexpectedly: {e}")
            finally:
                self._barge_in_active.clear()

        self._barge_in_thread = threading.Thread(target=detect, name="jarvis-barge-in", daemon=True)
        self._barge_in_thread.start()

    def _stop_barge_in_detector(self):
        self._barge_in_stop.set()
        thread = self._barge_in_thread
        if thread and thread is not threading.current_thread():
            thread.join(timeout=0.5)
        self._barge_in_active.clear()
        self._drain_audio_frames()

    def _tts_loop(self):
        """Background thread for text-to-speech processing (async speech)."""
        self.logger.info("TTS loop started")

        while True:
            try:
                # Get text from queue
                text = self.command_queue.get(timeout=0.1)

                if text and self.enabled:
                    self.is_speaking = True
                    self._interrupt_requested.clear()  # Clear any previous interrupt
                    try:
                        # Use macOS say command for reliable speech
                        # Async speech does not support interruption (would require listening)
                        success = self._speak_macos(text, check_interrupt=False)
                        if not success:
                            self.logger.warning("TTS loop: speech synthesis failed")
                    finally:
                        # ALWAYS reset speaking flag, even on failure
                        self.is_speaking = False
                        self._speech_process = None

            except queue.Empty:
                continue
            except Exception as e:
                self.logger.error(f"TTS error: {e}")
                self.is_speaking = False
                self._speech_process = None
                self._interrupt_requested.clear()  # Clear interrupt flag on error

    def _stt_loop(self):
        """Deprecated: STT is routed from the sole capture owner instead."""
        self.logger.warning("_stt_loop is disabled; use listen_for_command()")

    def speak(self, text: str, block: bool = False, allow_interrupt: bool = True) -> bool:
        """
        Speak the given text.

        Args:
            text: Text to speak
            block: If True, block until speech is complete (synchronous)
                   If False, add to queue for async processing
            allow_interrupt: If True, allow speech to be interrupted (barge-in)

        Returns:
            True if speech completed successfully, False if interrupted or failed
        """
        if not text or not self.enabled:
            return False

        if block:
            # SYNCHRONOUS SPEECH: Use macOS say command for reliable blocking speech
            # This avoids the pyttsx3 engine exhaustion bug
            self.is_speaking = True
            self._interrupt_requested.clear()  # Clear any previous interrupt
            try:
                if allow_interrupt:
                    self._start_barge_in_detector()
                return self._speak_macos(text, check_interrupt=allow_interrupt)
            finally:
                # ALWAYS reset speaking flag, even on failure
                self.is_speaking = False
                self._speech_process = None
                self._stop_barge_in_detector()
        else:
            # ASYNC SPEECH: Add to queue for processing by _tts_loop thread
            self.command_queue.put(text)
            return True

    def listen_for_command(self, timeout: Optional[float] = None) -> Optional[str]:
        """
        Listen for a voice command.

        Args:
            timeout: Maximum time to listen (None for no timeout)

        Returns:
            Recognized command text or None
        """
        if not self.enabled or not self.recognizer or not self.microphone:
            return None

        try:
            self.is_listening = True
            if not getattr(self, "_listening_announced", False):
                self.logger.info("Listening for command...")
                self._listening_announced = True
            else:
                self.logger.debug("Listening for command...")

            if self._capture_error:
                self.logger.error(f"Microphone capture is unavailable: {self._capture_error}")
                return None
            # This consumes frames from the persistent capture owner. It must not
            # enter self.microphone here: doing so would race the capture thread.
            audio = self._next_phrase_audio(timeout=timeout, phrase_time_limit=10)
            if not self._is_valid_audio_data(audio) or not self.enabled:
                return None

            # Recognize speech
            text = self.recognizer.recognize_google(audio, language="en-IN").lower()
            if not self.enabled:
                self.logger.debug("Voice disabled during recognition; discarding command")
                return None
            self.logger.info(f"Command recognized: {text}")
            self._listening_announced = False

            return text

        except sr.UnknownValueError:
            self.logger.debug("Could not understand audio")
            return None
        except sr.WaitTimeoutError:
            self.logger.debug("Listening timeout")
            return None
        except ValueError as e:
            self.logger.debug(f"Ignored invalid audio before recognition: {e}")
            return None
        except sr.RequestError as e:
            self.logger.error(f"Recognition error: {e}")
            return None
        finally:
            self.is_listening = False

    def listen_for_wake_word(self) -> bool:
        """
        Listen for the wake word ('Jarvis').

        Returns:
            True if wake word detected, False otherwise
        """
        command = self.listen_for_command(timeout=5)
        return command and self.config.wake_word in command

    @property
    def enabled(self) -> bool:
        """Whether voice listening and speech output are active."""
        return getattr(self, "_enabled", True)

    @enabled.setter
    def enabled(self, value: bool):
        new_state = bool(value)
        self._enabled = new_state
        self._listening_announced = False
        if not new_state:
            self.is_listening = False
            if hasattr(self, "_audio_frames"):
                self._drain_audio_frames()
            if hasattr(self, "_barge_in_stop"):
                self._stop_barge_in_detector()
            if hasattr(self, "_speech_process") or hasattr(self, "tts_engine"):
                self.stop_speaking()
            cmd_q = getattr(self, "command_queue", None)
            if cmd_q is not None:
                while True:
                    try:
                        cmd_q.get_nowait()
                    except queue.Empty:
                        break
        else:
            if hasattr(self, "_interrupt_requested"):
                self.clear_interrupt()
            if hasattr(self, "_audio_frames"):
                self._drain_audio_frames()

    def toggle_listening(self):
        """Toggle voice listening on/off."""
        self.enabled = not self.enabled
        status = "enabled" if self.enabled else "disabled"
        self.logger.info(f"Voice listening {status}")
        return self.enabled

    def stop_speaking(self):
        """Stop current speech."""
        if self.tts_engine:
            self.tts_engine.stop()

        # Kill any active speech process for barge-in support
        if self._speech_process and self._speech_process.poll() is None:
            try:
                self._speech_process.terminate()
                self._speech_process.wait(timeout=1.0)
            except Exception as e:
                self.logger.warning(f"Error terminating speech process: {e}")
                try:
                    self._speech_process.kill()
                except Exception:
                    pass

        self.is_speaking = False
        self._interrupt_requested.clear()

    def interrupt_speech(self):
        """
        Request interruption of ongoing speech (barge-in).

        This method sets the interruption flag that will cause speech
        to stop if checked during the speaking process.

        Returns:
            True if speech was interrupted, False if no speech was active
        """
        if self.is_speaking and self._speech_process:
            self._interrupt_requested.set()
            # Do not wait for the 50 ms TTS poll; terminate immediately once a
            # phrase has been confirmed. The poll performs final cleanup.
            if self._speech_process.poll() is None:
                try:
                    self._speech_process.terminate()
                except ProcessLookupError:
                    pass
            self.logger.info("Interruption requested")
            return True
        return False

    def is_interrupted(self) -> bool:
        """Check if an interruption has been requested."""
        return self._interrupt_requested.is_set()

    def clear_interrupt(self):
        """Clear the interruption flag."""
        self._interrupt_requested.clear()

    def set_voice_rate(self, rate: int):
        """
        Set the speech rate.

        Args:
            rate: Speech rate (words per minute, typically 100-300)

        Note: macOS say command uses its own rate control via optional parameter.
        The rate property is kept for API compatibility but pyttsx3 is not used
        for actual speech synthesis on macOS.
        """
        if self.tts_engine:
            self.tts_engine.setProperty('rate', rate)
        self.config.voice_rate = rate

    def set_voice_volume(self, volume: float):
        """
        Set the speech volume.

        Args:
            volume: Volume level (0.0 to 1.0)

        Note: macOS say command uses system volume, not a direct parameter.
        The volume property is kept for API compatibility.
        """
        if self.tts_engine:
            self.tts_engine.setProperty('volume', clamp(volume, 0.0, 1.0))
        self.config.voice_volume = volume

    def get_available_voices(self) -> list:
        """
        Get list of available voices.

        Returns:
            List of voice information
        """
        if not self.tts_engine:
            return []

        voices = self.tts_engine.getProperty('voices')
        return [
            {
                'id': voice.id,
                'name': voice.name,
                'languages': voice.languages if hasattr(voice, 'languages') else [],
                'gender': voice.gender if hasattr(voice, 'gender') else 'unknown'
            }
            for voice in voices
        ]

    def cleanup(self):
        """Clean up resources."""
        self.logger.info("Cleaning up Voice Assistant...")
        self.enabled = False
        self._stop_barge_in_detector()
        self._stop_capture.set()
        if self._audio_capture_thread and self._audio_capture_thread.is_alive():
            self._audio_capture_thread.join(timeout=1.0)
        self.stop_speaking()

        if self.tts_engine:
            self.tts_engine.stop()

        # Microphone is released automatically via context managers
        # when using 'with self.microphone as source:' pattern
        # No manual cleanup needed - safe and prevents double-release errors

        # Clear command queue
        while not self.command_queue.empty():
            try:
                self.command_queue.get_nowait()
            except queue.Empty:
                break


def clamp(value: float, min_val: float, max_val: float) -> float:
    """Clamp value between min and max."""
    return max(min_val, min(max_val, value))


# Test the module if run directly
if __name__ == "__main__":
    print("Testing Voice Assistant...")

    assistant = VoiceAssistant()

    # Test TTS - synchronous
    assistant.speak("Voice assistant test complete. All systems operational.", block=True)

    # Test STT
    print("Say something...")
    command = assistant.listen_for_command(timeout=5)

    if command:
        print(f"You said: {command}")
        assistant.speak(f"You said: {command}")
    else:
        print("No command recognized")

    assistant.cleanup()
