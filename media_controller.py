#!/usr/bin/env python3
"""
JARVIS AI - Media Controller Module
====================================
Advanced media control functionality.

Features:
- Media playback control
- Volume control with gestures
- Playlist management
- Media information display
- Integration with popular media players
"""

import platform
from typing import Optional, Dict, List
import time

from utils import Logger, Config, CooldownTimer


class MediaController:
    """
    Media controller class for JARVIS AI.
    
    Provides comprehensive media control:
    - Play/Pause/Stop
    - Next/Previous track
    - Volume control
    - Media information retrieval
    """
    
    def __init__(self):
        """Initialize the Media Controller."""
        self.logger = Logger("MediaController")
        self.config = Config()
        
        # Platform detection
        self.platform = platform.system()
        
        # Media state
        self.is_playing = False
        self.current_volume = 50
        self.last_volume_change = 0
        
        # Cooldown for volume changes
        self.volume_cooldown = CooldownTimer(0.2)
        
        # Initialize platform-specific controls
        self._init_media_controls()
        
        self.logger.info("Media Controller initialized")
        
    def _init_media_controls(self):
        """Initialize platform-specific media controls."""
        self.media_keys_available = True
        
        try:
            import pyautogui
            self.pyautogui = pyautogui
            self.logger.info("Media keys initialized")
        except ImportError:
            self.media_keys_available = False
            self.logger.warning("PyAutoGUI not available for media control")
            
    def play(self) -> bool:
        """
        Start or resume media playback.
        
        Returns:
            True if successful
        """
        self.logger.info("Media play")
        
        try:
            if self.media_keys_available:
                self.pyautogui.press('playpause')
                self.is_playing = True
                return True
        except Exception as e:
            self.logger.error(f"Play error: {e}")
            
        return False
        
    def pause(self) -> bool:
        """
        Pause media playback.
        
        Returns:
            True if successful
        """
        self.logger.info("Media pause")
        return self.play()  # Same key toggles play/pause
        
    def stop(self) -> bool:
        """
        Stop media playback.
        
        Returns:
            True if successful
        """
        self.logger.info("Media stop")
        
        try:
            if self.media_keys_available:
                self.pyautogui.press('stop')
                self.is_playing = False
                return True
        except Exception as e:
            self.logger.error(f"Stop error: {e}")
            
        return False
        
    def next_track(self) -> bool:
        """
        Skip to next track.
        
        Returns:
            True if successful
        """
        self.logger.info("Next track")
        
        try:
            if self.media_keys_available:
                self.pyautogui.press('nexttrack')
                return True
        except Exception as e:
            self.logger.error(f"Next track error: {e}")
            
        return False
        
    def previous_track(self) -> bool:
        """
        Go to previous track.
        
        Returns:
            True if successful
        """
        self.logger.info("Previous track")
        
        try:
            if self.media_keys_available:
                self.pyautogui.press('prevtrack')
                return True
        except Exception as e:
            self.logger.error(f"Previous track error: {e}")
            
        return False
        
    def volume_up(self, steps: int = 1) -> bool:
        """
        Increase volume.
        
        Args:
            steps: Number of volume up steps
            
        Returns:
            True if successful
        """
        if not self.volume_cooldown.is_ready():
            return False
            
        self.logger.info(f"Volume up ({steps} steps)")
        
        try:
            if self.media_keys_available:
                for _ in range(steps):
                    self.pyautogui.press('volumeup')
                self.current_volume = min(100, self.current_volume + steps * 5)
                self.volume_cooldown.trigger()
                return True
        except Exception as e:
            self.logger.error(f"Volume up error: {e}")
            
        return False
        
    def volume_down(self, steps: int = 1) -> bool:
        """
        Decrease volume.
        
        Args:
            steps: Number of volume down steps
            
        Returns:
            True if successful
        """
        if not self.volume_cooldown.is_ready():
            return False
            
        self.logger.info(f"Volume down ({steps} steps)")
        
        try:
            if self.media_keys_available:
                for _ in range(steps):
                    self.pyautogui.press('volumedown')
                self.current_volume = max(0, self.current_volume - steps * 5)
                self.volume_cooldown.trigger()
                return True
        except Exception as e:
            self.logger.error(f"Volume down error: {e}")
            
        return False
        
    def mute(self) -> bool:
        """
        Toggle mute.
        
        Returns:
            True if successful
        """
        self.logger.info("Toggle mute")
        
        try:
            if self.media_keys_available:
                self.pyautogui.press('volumemute')
                return True
        except Exception as e:
            self.logger.error(f"Mute error: {e}")
            
        return False
        
    def set_volume(self, volume: int) -> bool:
        """
        Set volume to specific level.
        
        Args:
            volume: Volume level (0-100)
            
        Returns:
            True if successful
        """
        volume = max(0, min(100, volume))
        self.logger.info(f"Setting volume to {volume}%")
        
        # Calculate difference and adjust
        diff = volume - self.current_volume
        steps = abs(diff) // 5
        
        if diff > 0:
            return self.volume_up(steps)
        elif diff < 0:
            return self.volume_down(steps)
            
        return True
        
    def get_volume(self) -> int:
        """
        Get current volume level.
        
        Returns:
            Current volume (0-100)
        """
        return self.current_volume
        
    def fast_forward(self, seconds: int = 10) -> bool:
        """
        Fast forward media.
        
        Args:
            seconds: Seconds to fast forward
            
        Returns:
            True if successful
        """
        self.logger.info(f"Fast forward {seconds}s")
        
        try:
            if self.media_keys_available:
                # Send right arrow key multiple times
                presses = seconds // 5
                for _ in range(presses):
                    self.pyautogui.keyDown('right')
                    self.pyautogui.keyUp('right')
                    time.sleep(0.1)
                return True
        except Exception as e:
            self.logger.error(f"Fast forward error: {e}")
            
        return False
        
    def rewind(self, seconds: int = 10) -> bool:
        """
        Rewind media.
        
        Args:
            seconds: Seconds to rewind
            
        Returns:
            True if successful
        """
        self.logger.info(f"Rewind {seconds}s")
        
        try:
            if self.media_keys_available:
                # Send left arrow key multiple times
                presses = seconds // 5
                for _ in range(presses):
                    self.pyautogui.keyDown('left')
                    self.pyautogui.keyUp('left')
                    time.sleep(0.1)
                return True
        except Exception as e:
            self.logger.error(f"Rewind error: {e}")
            
        return False
        
    def get_media_info(self) -> Dict:
        """
        Get current media information.
        
        Returns:
            Dictionary with media information
        """
        # This is a placeholder - in a real implementation,
        # you would integrate with media player APIs
        
        return {
            'title': 'Unknown',
            'artist': 'Unknown',
            'album': 'Unknown',
            'duration': 0,
            'position': 0,
            'is_playing': self.is_playing,
            'volume': self.current_volume
        }
        
    def launch_media_player(self, player: str = 'default') -> bool:
        """
        Launch a media player application.
        
        Args:
            player: Media player name ('spotify', 'itunes', 'vlc', etc.)
            
        Returns:
            True if successful
        """
        self.logger.info(f"Launching media player: {player}")
        
        try:
            import subprocess
            
            players = {
                'spotify': 'spotify',
                'itunes': 'itunes',
                'vlc': 'vlc',
                'windows_media': 'wmplayer',
                'default': 'explorer shell:AppsFolder\\Microsoft.ZuneMusic_8wekyb3d8bbwe!Microsoft.ZuneMusic'
            }
            
            player_cmd = players.get(player, player)
            
            if self.platform == "Windows":
                subprocess.Popen(player_cmd)
            elif self.platform == "Darwin":
                subprocess.Popen(['open', '-a', player_cmd])
            else:
                subprocess.Popen([player_cmd])
                
            return True
            
        except Exception as e:
            self.logger.error(f"Launch media player error: {e}")
            return False


# Test the module if run directly
if __name__ == "__main__":
    print("Testing Media Controller...")
    print("=" * 50)
    
    controller = MediaController()
    
    print("\nMedia Control Test Menu:")
    print("1. Play/Pause")
    print("2. Next Track")
    print("3. Previous Track")
    print("4. Volume Up")
    print("5. Volume Down")
    print("6. Mute")
    print("7. Get Media Info")
    print("q. Quit")
    
    while True:
        choice = input("\nEnter choice: ").strip()
        
        if choice == '1':
            controller.play()
        elif choice == '2':
            controller.next_track()
        elif choice == '3':
            controller.previous_track()
        elif choice == '4':
            controller.volume_up()
        elif choice == '5':
            controller.volume_down()
        elif choice == '6':
            controller.mute()
        elif choice == '7':
            info = controller.get_media_info()
            print(f"Media Info: {info}")
        elif choice == 'q':
            break
