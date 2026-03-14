#!/usr/bin/env python3
"""
JARVIS AI - Voice Assistant Module
===================================
Handles text-to-speech synthesis and speech recognition.

Features:
- Text-to-speech with pyttsx3
- Speech recognition with SpeechRecognition library
- Wake word detection
- Command listening and processing
"""

import threading
import time
import queue
from typing import Optional, Callable
import speech_recognition as sr
import pyttsx3

from utils import Logger, Config


class VoiceAssistant:
    """
    Voice Assistant class for JARVIS AI.
    
    Handles:
    - Text-to-speech synthesis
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
        self.enabled = True
        
        # Command queue for async processing
        self.command_queue = queue.Queue()
        
        # Initialize speech engine
        self._init_tts()
        
        # Initialize speech recognition
        self._init_stt()
        
        # Start background threads
        self._start_threads()
        
        self.logger.info("Voice Assistant initialized")
        
    def _init_tts(self):
        """Initialize text-to-speech engine."""
        try:
            self.tts_engine = pyttsx3.init()
            
            # Configure voice properties
            self.tts_engine.setProperty('rate', self.config.voice_rate)
            self.tts_engine.setProperty('volume', self.config.voice_volume)
            
            # Get available voices and set a good one
            voices = self.tts_engine.getProperty('voices')
            
            # Try to find a male voice (typically sounds more like JARVIS)
            selected_voice = None
            for voice in voices:
                if 'male' in voice.name.lower() or 'david' in voice.name.lower():
                    selected_voice = voice.id
                    break
                    
            # If no male voice found, use the first available
            if not selected_voice and voices:
                selected_voice = voices[0].id
                
            if selected_voice:
                self.tts_engine.setProperty('voice', selected_voice)
                
            self.logger.info(f"TTS Engine initialized with voice: {selected_voice}")
            
        except Exception as e:
            self.logger.error(f"Failed to initialize TTS: {e}")
            self.tts_engine = None
            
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
        # TTS thread
        self.tts_thread = threading.Thread(target=self._tts_loop, daemon=True)
        self.tts_thread.start()
        
        # STT thread
        self.stt_thread = threading.Thread(target=self._stt_loop, daemon=True)
        self.stt_thread.start()
        
    def _tts_loop(self):
        """Background thread for text-to-speech processing."""
        self.logger.info("TTS loop started")
        
        while True:
            try:
                # Get text from queue
                text = self.command_queue.get(timeout=0.1)
                
                if text and self.tts_engine:
                    self.is_speaking = True
                    self.tts_engine.say(text)
                    self.tts_engine.runAndWait()
                    self.is_speaking = False
                    
            except queue.Empty:
                continue
            except Exception as e:
                self.logger.error(f"TTS error: {e}")
                self.is_speaking = False
                
    def _stt_loop(self):
        """Background thread for speech-to-text processing."""
        self.logger.info("STT loop started")
        
        while True:
            try:
                if not self.enabled or not self.recognizer:
                    time.sleep(0.1)
                    continue
                    
                # Listen for audio
                with self.microphone as source:
                    audio = self.recognizer.listen(source, timeout=1, phrase_time_limit=5)
                    
                # Try to recognize
                try:
                    text = self.recognizer.recognize_google(audio, language="en-US").lower()
                    self.logger.info(f"Heard: {text}")
                    
                    # Check for wake word
                    if self.config.wake_word in text:
                        self.is_listening = True
    
                        # remove wake word
                        command = text.replace(self.config.wake_word, "").strip()

                        if command:
                            self.logger.info(f"Command detected: {command}")
                            self.command_queue.put(command)
                        
                except sr.UnknownValueError:
                    pass  # Could not understand audio
                except sr.RequestError as e:
                    self.logger.error(f"STT API error: {e}")
                    
            except sr.WaitTimeoutError:
                pass
            except Exception as e:
                self.logger.error(f"STT loop error: {e}")
                
            time.sleep(0.05)
            
    def speak(self, text: str, block: bool = False):
        """
        Speak the given text.
        
        Args:
            text: Text to speak
            block: If True, block until speech is complete
        """
        if not text or not self.tts_engine:
            return
            
        if block:
            # Speak immediately and block
            self.is_speaking = True
            self.tts_engine.say(text)
            self.tts_engine.runAndWait()
            self.is_speaking = False
        else:
            # Add to queue for async processing
            self.command_queue.put(text)
            
    def listen_for_command(self, timeout: Optional[float] = None) -> Optional[str]:
        """
        Listen for a voice command.
        
        Args:
            timeout: Maximum time to listen (None for no timeout)
            
        Returns:
            Recognized command text or None
        """
        if not self.recognizer or not self.microphone:
            return None
            
        try:
            self.is_listening = True
            self.logger.info("Listening for command...")
            
            with self.microphone as source:
                # Listen with timeout
                audio = self.recognizer.listen(source, timeout=timeout, phrase_time_limit=10)
                
            # Recognize speech
            text = self.recognizer.recognize_google(audio, language="en-US").lower()
            self.logger.info(f"Command recognized: {text}")
            
            return text
            
        except sr.UnknownValueError:
            self.logger.warning("Could not understand audio")
            return None
        except sr.WaitTimeoutError:
            self.logger.warning("Listening timeout")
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
            self.is_speaking = False
            
    def set_voice_rate(self, rate: int):
        """
        Set the speech rate.
        
        Args:
            rate: Speech rate (words per minute, typically 100-300)
        """
        if self.tts_engine:
            self.tts_engine.setProperty('rate', rate)
            self.config.voice_rate = rate
            
    def set_voice_volume(self, volume: float):
        """
        Set the speech volume.
        
        Args:
            volume: Volume level (0.0 to 1.0)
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
        
        if self.tts_engine:
            self.tts_engine.stop()
            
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
    
    # Test TTS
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
