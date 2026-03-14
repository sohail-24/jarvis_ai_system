#!/usr/bin/env python3
"""
JARVIS AI - Speech Recognition Engine Module
=============================================
Advanced speech recognition with wake word detection.

Features:
- Continuous listening
- Wake word detection
- Noise filtering
- Command buffering
- Multiple recognition engines
"""

import threading
import queue
import time
from typing import Optional, Callable, List
import numpy as np

import speech_recognition as sr

from utils import Logger, Config


class SpeechRecognitionEngine:
    """
    Advanced speech recognition engine for JARVIS AI.
    
    Features:
    - Continuous background listening
    - Wake word detection
    - Command recognition
    - Noise filtering
    - Energy-based activation
    """
    
    def __init__(self):
        """Initialize the Speech Recognition Engine."""
        self.logger = Logger("SpeechRecognition")
        self.config = Config()
        
        # Recognition state
        self.is_listening = False
        self.is_running = False
        self.wake_word_detected = False
        
        # Audio buffer
        self.audio_buffer = queue.Queue(maxsize=10)
        self.command_queue = queue.Queue()
        
        # Recognition settings
        self.energy_threshold = 300
        self.pause_threshold = 0.8
        self.phrase_threshold = 0.3
        self.non_speaking_duration = 0.5
        
        # Initialize recognizer
        self._init_recognizer()
        
        # Callbacks
        self.on_wake_word: Optional[Callable] = None
        self.on_command: Optional[Callable] = None
        
        self.logger.info("Speech Recognition Engine initialized")
        
    def _init_recognizer(self):
        """Initialize speech recognizer and microphone."""
        try:
            self.recognizer = sr.Recognizer()
            self.microphone = sr.Microphone()
            
            # Calibrate for ambient noise
            with self.microphone as source:
                self.logger.info("Calibrating for ambient noise...")
                self.recognizer.adjust_for_ambient_noise(source, duration=2)
                self.energy_threshold = self.recognizer.energy_threshold
                self.logger.info(f"Energy threshold set to: {self.energy_threshold}")
                
            # Configure recognizer
            self.recognizer.dynamic_energy_threshold = True
            self.recognizer.pause_threshold = self.pause_threshold
            self.recognizer.phrase_threshold = self.phrase_threshold
            self.recognizer.non_speaking_duration = self.non_speaking_duration
            
        except Exception as e:
            self.logger.error(f"Failed to initialize recognizer: {e}")
            self.recognizer = None
            self.microphone = None
            
    def start(self):
        """Start the speech recognition engine."""
        if self.is_running:
            return
            
        self.is_running = True
        self.logger.info("Starting Speech Recognition Engine...")
        
        # Start listening thread
        self.listen_thread = threading.Thread(target=self._listen_loop, daemon=True)
        self.listen_thread.start()
        
        # Start processing thread
        self.process_thread = threading.Thread(target=self._process_loop, daemon=True)
        self.process_thread.start()
        
    def stop(self):
        """Stop the speech recognition engine."""
        self.is_running = False
        self.logger.info("Stopping Speech Recognition Engine...")
        
    def _listen_loop(self):
        """Background thread for continuous listening."""
        self.logger.info("Listen loop started")
        
        while self.is_running:
            try:
                if not self.microphone:
                    time.sleep(0.5)
                    continue
                    
                # Listen for audio
                with self.microphone as source:
                    audio = self.recognizer.listen(
                        source,
                        timeout=1,
                        phrase_time_limit=10
                    )
                    
                # Add to buffer
                try:
                    self.audio_buffer.put_nowait(audio)
                except queue.Full:
                    # Remove oldest audio if buffer is full
                    try:
                        self.audio_buffer.get_nowait()
                        self.audio_buffer.put_nowait(audio)
                    except queue.Empty:
                        pass
                        
            except sr.WaitTimeoutError:
                pass
            except Exception as e:
                self.logger.error(f"Listen error: {e}")
                time.sleep(0.1)
                
    def _process_loop(self):
        """Background thread for processing audio."""
        self.logger.info("Process loop started")
        
        while self.is_running:
            try:
                # Get audio from buffer
                audio = self.audio_buffer.get(timeout=0.5)
                
                # Try to recognize
                text = self._recognize_audio(audio)
                
                if text:
                    self.logger.info(f"Recognized: {text}")
                    
                    # Check for wake word
                    if self.config.wake_word in text.lower():
                        self.wake_word_detected = True
                        self.logger.info("Wake word detected!")
                        
                        if self.on_wake_word:
                            self.on_wake_word()
                            
                        # Extract command after wake word
                        command = self._extract_command(text)
                        if command:
                            self.command_queue.put(command)
                            
                            if self.on_command:
                                self.on_command(command)
                    else:
                        # If already awakened, treat as command
                        if self.wake_word_detected:
                            self.command_queue.put(text)
                            
                            if self.on_command:
                                self.on_command(text)
                                
            except queue.Empty:
                continue
            except Exception as e:
                self.logger.error(f"Process error: {e}")
                
    def _recognize_audio(self, audio) -> Optional[str]:
        """
        Recognize speech from audio data.
        
        Args:
            audio: Audio data from recognizer
            
        Returns:
            Recognized text or None
        """
        try:
            # Try Google Speech Recognition
            text = self.recognizer.recognize_google(audio)
            return text.lower()
            
        except sr.UnknownValueError:
            # Could not understand audio
            return None
        except sr.RequestError as e:
            self.logger.error(f"Recognition API error: {e}")
            return None
            
    def _extract_command(self, text: str) -> Optional[str]:
        """
        Extract command after wake word.
        
        Args:
            text: Full recognized text
            
        Returns:
            Command text or None
        """
        wake_word_pos = text.lower().find(self.config.wake_word)
        
        if wake_word_pos >= 0:
            command_start = wake_word_pos + len(self.config.wake_word)
            command = text[command_start:].strip()
            return command if command else None
            
        return None
        
    def listen_for_command(self, timeout: Optional[float] = None) -> Optional[str]:
        """
        Listen for a single command.
        
        Args:
            timeout: Maximum time to listen
            
        Returns:
            Recognized command or None
        """
        if not self.microphone or not self.recognizer:
            return None
            
        try:
            self.is_listening = True
            
            with self.microphone as source:
                self.logger.info("Listening for command...")
                audio = self.recognizer.listen(source, timeout=timeout)
                
            text = self._recognize_audio(audio)
            return text
            
        except sr.WaitTimeoutError:
            return None
        except Exception as e:
            self.logger.error(f"Listen error: {e}")
            return None
        finally:
            self.is_listening = False
            
    def get_next_command(self, block: bool = False, timeout: Optional[float] = None) -> Optional[str]:
        """
        Get next command from queue.
        
        Args:
            block: Whether to block until command available
            timeout: Timeout for blocking
            
        Returns:
            Command text or None
        """
        try:
            return self.command_queue.get(block=block, timeout=timeout)
        except queue.Empty:
            return None
            
    def reset_wake_word(self):
        """Reset wake word detection state."""
        self.wake_word_detected = False
        
    def set_energy_threshold(self, threshold: int):
        """
        Set energy threshold for speech detection.
        
        Args:
            threshold: Energy threshold value
        """
        self.energy_threshold = threshold
        if self.recognizer:
            self.recognizer.energy_threshold = threshold
            
    def calibrate_noise(self, duration: int = 2):
        """
        Recalibrate for ambient noise.
        
        Args:
            duration: Calibration duration in seconds
        """
        if not self.microphone or not self.recognizer:
            return
            
        try:
            with self.microphone as source:
                self.logger.info(f"Calibrating for {duration} seconds...")
                self.recognizer.adjust_for_ambient_noise(source, duration=duration)
                self.energy_threshold = self.recognizer.energy_threshold
                self.logger.info(f"New energy threshold: {self.energy_threshold}")
        except Exception as e:
            self.logger.error(f"Calibration error: {e}")
            
    def get_audio_level(self) -> float:
        """
        Get current audio level.
        
        Returns:
            Audio level (0.0 to 1.0)
        """
        # This is a placeholder - would need actual audio level monitoring
        return 0.0


# Test the module if run directly
if __name__ == "__main__":
    print("Testing Speech Recognition Engine...")
    print("=" * 50)
    print("Say 'Jarvis' followed by a command")
    print("Press Ctrl+C to exit")
    print("=" * 50)
    
    engine = SpeechRecognitionEngine()
    
    # Set up callbacks
    def on_wake():
        print("\n[WAKE WORD DETECTED]")
        
    def on_command(cmd):
        print(f"[COMMAND]: {cmd}")
        
    engine.on_wake_word = on_wake
    engine.on_command = on_command
    
    engine.start()
    
    try:
        while True:
            time.sleep(0.1)
    except KeyboardInterrupt:
        print("\nStopping...")
        engine.stop()
