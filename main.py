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
from typing import Optional
import cv2
import numpy as np

# Import JARVIS modules
from voice_assistant import VoiceAssistant
from hand_tracking import HandTracker
from gesture_recognition import GestureRecognizer
from cursor_controller import CursorController
from system_controller import SystemController
from ai_chat_module import AIChatModule
from ui_holographic_overlay import HolographicUI
from jarvis_visuals import JarvisVisuals
from utils import Logger, Config, PerformanceMonitor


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
        
        # Performance monitoring
        self.perf_monitor = PerformanceMonitor()
        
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
            
            # AI Chat Module
            self.logger.info("Loading AI Chat Module...")
            self.ai_chat = AIChatModule()
            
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
        
    def start(self):
        """Start the JARVIS AI System."""
        self.logger.info("Starting JARVIS AI System...")
        self.running = True
        
        # Welcome message
        self.voice_assistant.speak("JARVIS online. Systems operational. How may I assist you, Sir?")
        
        # Start voice assistant in separate thread
        voice_thread = threading.Thread(target=self._voice_loop, daemon=True)
        voice_thread.start()
        
        # Start gesture control in separate thread
        gesture_thread = threading.Thread(target=self._gesture_loop, daemon=True)
        gesture_thread.start()
        
        # Main UI loop (runs in main thread for OpenCV)
        self._main_loop()
        
    def _voice_loop(self):
        """Background thread for voice command processing."""
        self.logger.info("Voice assistant thread started")
        
        while self.running:
            try:
                # Listen for wake word and commands
                command = self.voice_assistant.listen_for_command()
                
                if command:
                    self.logger.info(f"Voice command received: {command}")
                    self._process_voice_command(command)
                    
            except Exception as e:
                self.logger.error(f"Voice loop error: {e}")
                
            time.sleep(0.1)
            
    def _gesture_loop(self):
        """Background thread for gesture processing."""
        self.logger.info("Gesture control thread started")
        
        while self.running:
            try:
                # Process gestures (actual frame processing happens in main loop)
                time.sleep(0.016)  # ~60 FPS target
                
            except Exception as e:
                self.logger.error(f"Gesture loop error: {e}")
                
    def _main_loop(self):
        """Main loop for video processing and UI rendering."""
        self.logger.info("Entering main processing loop...")
        
        # Initialize webcam
        cap = cv2.VideoCapture(0)
        if not cap.isOpened():
            self.logger.error("Failed to open webcam!")
            return
            
        # Set camera properties for optimal performance
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        cap.set(cv2.CAP_PROP_FPS, 30)
        
        try:
            while self.running:
                # Start frame timing
                self.perf_monitor.start_frame()
                
                # Capture frame
                ret, frame = cap.read()
                if not ret:
                    self.logger.warning("Failed to capture frame")
                    continue
                    
                # Flip frame for mirror effect
                frame = cv2.flip(frame, 1)
                
                # Process hand tracking
                hand_data = self.hand_tracker.process_frame(frame)
                
                # Recognize gestures
                gestures = self.gesture_recognizer.recognize(hand_data)
                for g in gestures:
                    print("GESTURE:", g.type, g.data)
                
                # Update cursor controller with gestures
                self.cursor_controller.update(gestures, hand_data)
                
                # Create holographic overlay
                overlay = self.holo_ui.create_overlay(
                    frame, 
                    hand_data, 
                    gestures,
                    self.voice_assistant.is_listening,
                    self.perf_monitor.fps
                )
                
                # Add Jarvis visual effects
                overlay = self.visuals.apply_effects(overlay, hand_data)
                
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
                    
                # End frame timing
                self.perf_monitor.end_frame()
                
        finally:
            cap.release()
            cv2.destroyAllWindows()
            
    def _process_voice_command(self, command: str):
        """
        Process voice commands and execute appropriate actions.
        
        Args:
            command: The recognized voice command string
        """
        command = command.lower().strip()
        
        # Check for JARVIS wake word
        if "jarvis" not in command:
            return
            
        self.logger.info(f"Processing JARVIS command: {command}")
        
        # Open applications
        if "open youtube" in command:
            self.system_controller.open_browser("https://youtube.com")
            self.voice_assistant.speak("Opening YouTube for you, Sir.")
            
        elif "open google" in command:
            self.system_controller.open_browser("https://google.com")
            self.voice_assistant.speak("Opening Google, Sir.")
            
        elif "open vs code" in command or "open code" in command:
            self.system_controller.open_application("code")
            self.voice_assistant.speak("Opening Visual Studio Code, Sir.")
            
        elif "open browser" in command or "open chrome" in command:
            self.system_controller.open_browser()
            self.voice_assistant.speak("Opening browser, Sir.")
            
        # Media control
        elif "play music" in command or "play song" in command:
            self.system_controller.media_play()
            self.voice_assistant.speak("Playing music, Sir.")
            
        elif "pause" in command or "stop music" in command:
            self.system_controller.media_pause()
            self.voice_assistant.speak("Music paused.")
            
        elif "next song" in command or "next track" in command:
            self.system_controller.media_next()
            self.voice_assistant.speak("Playing next track.")
            
        # Volume control
        elif "increase volume" in command or "volume up" in command:
            self.system_controller.volume_up()
            self.voice_assistant.speak("Volume increased.")
            
        elif "decrease volume" in command or "volume down" in command:
            self.system_controller.volume_down()
            self.voice_assistant.speak("Volume decreased.")
            
        elif "mute" in command:
            self.system_controller.volume_mute()
            self.voice_assistant.speak("Audio muted.")
            
        # System control
        elif "take screenshot" in command or "capture screen" in command:
            self.system_controller.take_screenshot()
            self.voice_assistant.speak("Screenshot captured, Sir.")
            
        elif "switch window" in command or "alt tab" in command:
            self.system_controller.switch_window()
            self.voice_assistant.speak("Switching window.")
            
        elif "minimize" in command:
            self.system_controller.minimize_window()
            self.voice_assistant.speak("Window minimized.")
            
        elif "maximize" in command:
            self.system_controller.maximize_window()
            self.voice_assistant.speak("Window maximized.")
            
        # AI Chat queries
        elif "what is" in command or "explain" in command or "tell me" in command:
            response = self.ai_chat.ask(command.replace("jarvis", "").strip())
            self.voice_assistant.speak(response)
            
        # Weather query (placeholder)
        elif "weather" in command:
            response = self.ai_chat.get_weather()
            self.voice_assistant.speak(response)
            
        # Time query
        elif "time" in command:
            from datetime import datetime
            current_time = datetime.now().strftime("%I:%M %p")
            self.voice_assistant.speak(f"The current time is {current_time}, Sir.")
            
        # Shutdown
        elif "shutdown" in command or "goodbye" in command or "sleep" in command:
            self.voice_assistant.speak("Shutting down systems. Goodbye, Sir.")
            self.shutdown()
            
        # Help
        elif "help" in command:
            self.voice_assistant.speak(
                "I can help you with voice commands like: open applications, "
                "control media, adjust volume, take screenshots, and answer questions. "
                "You can also use hand gestures to control the cursor."
            )
            
        else:
            # Try AI chat for unknown commands
            response = self.ai_chat.ask(command.replace("jarvis", "").strip())
            self.voice_assistant.speak(response)
            
    def shutdown(self):
        """Gracefully shutdown the JARVIS AI System."""
        self.logger.info("Shutting down JARVIS AI System...")
        self.running = False
        
        # Cleanup modules
        if hasattr(self, 'voice_assistant'):
            self.voice_assistant.cleanup()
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
    
    try:
        jarvis = JARVISAISystem()
        jarvis.start()
    except Exception as e:
        print(f"Fatal error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
