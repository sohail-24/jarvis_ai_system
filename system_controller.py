#!/usr/bin/env python3
"""
JARVIS AI - System Controller Module
=====================================
Controls computer system functions.

Features:
- Open/close applications
- Control volume
- Control media playback
- Take screenshots
- Switch windows
- Launch browser
"""

import os
import sys
import platform
import subprocess
import webbrowser
from typing import Optional, List
from datetime import datetime
import time

import pyautogui
import psutil

from utils import Logger, Config, create_directory, get_timestamp


class SystemController:
    """
    System controller class for JARVIS AI.
    
    Provides interface to control various system functions:
    - Application management
    - Volume control
    - Media control
    - Screenshot capture
    - Window management
    """
    
    def __init__(self):
        """Initialize the System Controller."""
        self.logger = Logger("SystemController")
        self.config = Config()
        
        # Platform detection
        self.platform = platform.system()
        self.logger.info(f"Platform detected: {self.platform}")
        
        # Initialize platform-specific modules
        self._init_volume_control()
        
        # Screenshot directory
        create_directory(self.config.screenshot_dir)
        
        # Common application paths
        self.app_paths = self._get_app_paths()
        
        self.logger.info("System Controller initialized")
        
    def _init_volume_control(self):
        """Initialize platform-specific volume control."""
        self.volume_controller = None
        
        if self.platform == "Windows":
            try:
                from ctypes import cast, POINTER
                from comtypes import CLSCTX_ALL
                from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
                
                devices = AudioUtilities.GetSpeakers()
                interface = devices.Activate(
                    IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
                self.volume_controller = cast(interface, POINTER(IAudioEndpointVolume))
                self.logger.info("Windows volume control initialized")
            except Exception as e:
                self.logger.warning(f"Could not initialize Windows volume control: {e}")
                
        elif self.platform == "Darwin":  # macOS
            try:
                import osascript
                self.volume_controller = "osascript"
                self.logger.info("macOS volume control initialized")
            except ImportError:
                self.logger.warning("osascript not available")
                
        elif self.platform == "Linux":
            try:
                import pulsectl
                self.volume_controller = pulsectl.Pulse('jarvis')
                self.logger.info("Linux volume control initialized")
            except ImportError:
                self.logger.warning("pulsectl not available")
                
    def _get_app_paths(self) -> dict:
        """Get common application paths for the platform."""
        paths = {}
        
        if self.platform == "Windows":
            paths = {
                'chrome': r'C:\Program Files\Google\Chrome\Application\chrome.exe',
                'firefox': r'C:\Program Files\Mozilla Firefox\firefox.exe',
                'edge': r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',
                'notepad': 'notepad.exe',
                'calc': 'calc.exe',
                'explorer': 'explorer.exe',
                'code': 'code',
                'spotify': r'C:\Users\%USERNAME%\AppData\Roaming\Spotify\Spotify.exe'
            }
        elif self.platform == "Darwin":
            paths = {
                'chrome': '/Applications/Google Chrome.app',
                'safari': '/Applications/Safari.app',
                'firefox': '/Applications/Firefox.app',
                'code': '/Applications/Visual Studio Code.app',
                'spotify': '/Applications/Spotify.app',
                'terminal': '/Applications/Utilities/Terminal.app'
            }
        else:  # Linux
            paths = {
                'chrome': 'google-chrome',
                'firefox': 'firefox',
                'code': 'code',
                'terminal': 'gnome-terminal'
            }
            
        return paths
        
    def open_application(self, app_name: str) -> bool:
        """
        Open an application by name.
        
        Args:
            app_name: Name of the application
            
        Returns:
            True if successful, False otherwise
        """
        self.logger.info(f"Opening application: {app_name}")
        
        try:
            # Check if we have a known path
            if app_name.lower() in self.app_paths:
                app_path = self.app_paths[app_name.lower()]
                
                if self.platform == "Windows":
                    os.startfile(app_path)
                elif self.platform == "Darwin":
                    subprocess.Popen(['open', app_path])
                else:
                    subprocess.Popen([app_path])
                    
                return True
            else:
                # Try to launch using platform-specific methods
                if self.platform == "Windows":
                    subprocess.Popen(app_name)
                elif self.platform == "Darwin":
                    subprocess.Popen(['open', '-a', app_name])
                else:
                    subprocess.Popen([app_name])
                    
                return True
                
        except Exception as e:
            self.logger.error(f"Failed to open {app_name}: {e}")
            return False
            
    def close_application(self, app_name: str) -> bool:
        """
        Close an application by name.
        
        Args:
            app_name: Name of the application
            
        Returns:
            True if successful, False otherwise
        """
        self.logger.info(f"Closing application: {app_name}")
        
        try:
            for proc in psutil.process_iter(['pid', 'name']):
                if app_name.lower() in proc.info['name'].lower():
                    psutil.Process(proc.info['pid']).terminate()
                    self.logger.info(f"Closed {app_name}")
                    return True
                    
            self.logger.warning(f"Application not found: {app_name}")
            return False
            
        except Exception as e:
            self.logger.error(f"Failed to close {app_name}: {e}")
            return False
            
    def open_browser(self, url: Optional[str] = None) -> bool:
        """
        Open web browser.
        
        Args:
            url: Optional URL to open
            
        Returns:
            True if successful, False otherwise
        """
        self.logger.info(f"Opening browser: {url or 'default'}")
        
        try:
            if url:
                webbrowser.open(url)
            else:
                webbrowser.open('https://www.google.com')
            return True
        except Exception as e:
            self.logger.error(f"Failed to open browser: {e}")
            return False
            
    def take_screenshot(self, filename: Optional[str] = None) -> str:
        """
        Take a screenshot.
        
        Args:
            filename: Optional filename for the screenshot
            
        Returns:
            Path to the saved screenshot
        """
        if filename is None:
            filename = f"screenshot_{get_timestamp()}.png"
            
        filepath = os.path.join(self.config.screenshot_dir, filename)
        
        self.logger.info(f"Taking screenshot: {filepath}")
        
        try:
            screenshot = pyautogui.screenshot()
            screenshot.save(filepath)
            self.logger.info(f"Screenshot saved: {filepath}")
            return filepath
        except Exception as e:
            self.logger.error(f"Failed to take screenshot: {e}")
            return ""
            
    def volume_up(self, step: int = 10) -> bool:
        """
        Increase system volume.
        
        Args:
            step: Volume increase step (0-100)
            
        Returns:
            True if successful, False otherwise
        """
        self.logger.info(f"Increasing volume by {step}%")
        
        try:
            if self.platform == "Windows" and self.volume_controller:
                current = self.volume_controller.GetMasterVolumeLevelScalar()
                new_volume = min(1.0, current + (step / 100))
                self.volume_controller.SetMasterVolumeLevelScalar(new_volume, None)
                
            elif self.platform == "Darwin":
                script = f"set volume output volume (output volume of (get volume settings) + {step})"
                subprocess.run(['osascript', '-e', script])
                
            elif self.platform == "Linux" and self.volume_controller:
                sink = self.volume_controller.sink_list()[0]
                current = sink.volume.value_flat
                new_volume = min(1.0, current + (step / 100))
                self.volume_controller.volume_set(sink, new_volume)
                
            else:
                # Fallback to media keys
                for _ in range(step // 10):
                    pyautogui.press('volumeup')
                    
            return True
            
        except Exception as e:
            self.logger.error(f"Failed to increase volume: {e}")
            return False
            
    def volume_down(self, step: int = 10) -> bool:
        """
        Decrease system volume.
        
        Args:
            step: Volume decrease step (0-100)
            
        Returns:
            True if successful, False otherwise
        """
        self.logger.info(f"Decreasing volume by {step}%")
        
        try:
            if self.platform == "Windows" and self.volume_controller:
                current = self.volume_controller.GetMasterVolumeLevelScalar()
                new_volume = max(0.0, current - (step / 100))
                self.volume_controller.SetMasterVolumeLevelScalar(new_volume, None)
                
            elif self.platform == "Darwin":
                script = f"set volume output volume (output volume of (get volume settings) - {step})"
                subprocess.run(['osascript', '-e', script])
                
            elif self.platform == "Linux" and self.volume_controller:
                sink = self.volume_controller.sink_list()[0]
                current = sink.volume.value_flat
                new_volume = max(0.0, current - (step / 100))
                self.volume_controller.volume_set(sink, new_volume)
                
            else:
                # Fallback to media keys
                for _ in range(step // 10):
                    pyautogui.press('volumedown')
                    
            return True
            
        except Exception as e:
            self.logger.error(f"Failed to decrease volume: {e}")
            return False
            
    def volume_mute(self) -> bool:
        """
        Mute/unmute system volume.
        
        Returns:
            True if successful, False otherwise
        """
        self.logger.info("Toggling mute")
        
        try:
            if self.platform == "Windows" and self.volume_controller:
                current = self.volume_controller.GetMute()
                self.volume_controller.SetMute(not current, None)
                
            elif self.platform == "Darwin":
                subprocess.run(['osascript', '-e', 'set volume with output muted'])
                
            elif self.platform == "Linux" and self.volume_controller:
                sink = self.volume_controller.sink_list()[0]
                self.volume_controller.mute(sink, not sink.mute)
                
            else:
                pyautogui.press('volumemute')
                
            return True
            
        except Exception as e:
            self.logger.error(f"Failed to toggle mute: {e}")
            return False
            
    def media_play(self) -> bool:
        """Play media."""
        self.logger.info("Media play")
        try:
            pyautogui.press('playpause')
            return True
        except Exception as e:
            self.logger.error(f"Failed to play media: {e}")
            return False
            
    def media_pause(self) -> bool:
        """Pause media."""
        self.logger.info("Media pause")
        return self.media_play()  # Same key for play/pause
        
    def media_stop(self) -> bool:
        """Stop media."""
        self.logger.info("Media stop")
        try:
            pyautogui.press('stop')
            return True
        except Exception as e:
            self.logger.error(f"Failed to stop media: {e}")
            return False
            
    def media_next(self) -> bool:
        """Next track."""
        self.logger.info("Media next")
        try:
            pyautogui.press('nexttrack')
            return True
        except Exception as e:
            self.logger.error(f"Failed to skip track: {e}")
            return False
            
    def media_previous(self) -> bool:
        """Previous track."""
        self.logger.info("Media previous")
        try:
            pyautogui.press('prevtrack')
            return True
        except Exception as e:
            self.logger.error(f"Failed to go to previous track: {e}")
            return False
            
    def switch_window(self) -> bool:
        """Switch to next window (Alt+Tab)."""
        self.logger.info("Switching window")
        try:
            pyautogui.keyDown('alt')
            pyautogui.keyDown('tab')
            pyautogui.keyUp('tab')
            pyautogui.keyUp('alt')
            return True
        except Exception as e:
            self.logger.error(f"Failed to switch window: {e}")
            return False
            
    def minimize_window(self) -> bool:
        """Minimize current window."""
        self.logger.info("Minimizing window")
        try:
            pyautogui.keyDown('win')
            pyautogui.keyDown('down')
            pyautogui.keyUp('down')
            pyautogui.keyUp('win')
            return True
        except Exception as e:
            self.logger.error(f"Failed to minimize window: {e}")
            return False
            
    def maximize_window(self) -> bool:
        """Maximize current window."""
        self.logger.info("Maximizing window")
        try:
            pyautogui.keyDown('win')
            pyautogui.keyDown('up')
            pyautogui.keyUp('up')
            pyautogui.keyUp('win')
            return True
        except Exception as e:
            self.logger.error(f"Failed to maximize window: {e}")
            return False
            
    def shutdown_system(self) -> bool:
        """Shutdown the computer."""
        self.logger.info("Shutting down system")
        
        try:
            if self.platform == "Windows":
                os.system("shutdown /s /t 60")
            elif self.platform == "Darwin":
                os.system("osascript -e 'tell app \"System Events\" to shut down'")
            else:
                os.system("shutdown -h +1")
                
            return True
            
        except Exception as e:
            self.logger.error(f"Failed to shutdown: {e}")
            return False
            
    def restart_system(self) -> bool:
        """Restart the computer."""
        self.logger.info("Restarting system")
        
        try:
            if self.platform == "Windows":
                os.system("shutdown /r /t 60")
            elif self.platform == "Darwin":
                os.system("osascript -e 'tell app \"System Events\" to restart'")
            else:
                os.system("shutdown -r +1")
                
            return True
            
        except Exception as e:
            self.logger.error(f"Failed to restart: {e}")
            return False
            
    def get_system_info(self) -> dict:
        """
        Get system information.
        
        Returns:
            Dictionary with system info
        """
        return {
            'platform': self.platform,
            'processor': platform.processor(),
            'python_version': platform.python_version(),
            'cpu_count': psutil.cpu_count(),
            'memory': psutil.virtual_memory()._asdict(),
            'disk': psutil.disk_usage('/')._asdict()
        }


# Test the module if run directly
if __name__ == "__main__":
    print("Testing System Controller...")
    
    controller = SystemController()
    
    # Print system info
    print("\nSystem Information:")
    info = controller.get_system_info()
    for key, value in info.items():
        print(f"  {key}: {value}")
        
    print("\nAvailable commands:")
    print("  1. Take screenshot")
    print("  2. Volume up")
    print("  3. Volume down")
    print("  4. Mute")
    print("  5. Open browser")
    print("  6. Switch window")
    print("  q. Quit")
    
    while True:
        choice = input("\nEnter choice: ").strip()
        
        if choice == '1':
            path = controller.take_screenshot()
            print(f"Screenshot saved: {path}")
        elif choice == '2':
            controller.volume_up()
        elif choice == '3':
            controller.volume_down()
        elif choice == '4':
            controller.volume_mute()
        elif choice == '5':
            controller.open_browser("https://www.google.com")
        elif choice == '6':
            controller.switch_window()
        elif choice == 'q':
            break
