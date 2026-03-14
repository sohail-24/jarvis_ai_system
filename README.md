# JARVIS AI Operating System Interface

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.8+-blue.svg" alt="Python 3.8+">
  <img src="https://img.shields.io/badge/OpenCV-4.8+-green.svg" alt="OpenCV 4.8+">
  <img src="https://img.shields.io/badge/MediaPipe-0.10+-orange.svg" alt="MediaPipe 0.10+">
  <img src="https://img.shields.io/badge/License-MIT-yellow.svg" alt="License: MIT">
</p>

<p align="center">
  <b>A futuristic AI assistant inspired by Tony Stark's JARVIS</b><br>
  Voice control | Hand gesture recognition | Holographic UI
</p>

---

## Overview

JARVIS AI is an advanced operating system interface that combines **voice commands**, **hand gesture control**, and **AI assistance** through a futuristic holographic interface. Built with Python and powered by computer vision and speech recognition technologies, JARVIS brings the sci-fi experience of Iron Man's AI assistant to your computer.

![JARVIS Interface](https://via.placeholder.com/800x450/0a0a0a/00ffff?text=JARVIS+AI+Interface)

---

## Features

### Voice Assistant
- Natural language command recognition
- Wake word detection ("Hey JARVIS")
- Text-to-speech responses
- Continuous background listening
- Noise filtering and calibration

**Example Commands:**
```
"JARVIS, open YouTube"
"JARVIS, play music"
"JARVIS, increase volume"
"JARVIS, open VS Code"
"JARVIS, take screenshot"
"JARVIS, what time is it?"
```

### Hand Gesture Control
- Real-time hand tracking (21 landmarks)
- MediaPipe-powered gesture recognition
- Cursor control with index finger
- Multi-gesture support

**Supported Gestures:**
| Gesture | Action |
|---------|--------|
| Point (Index finger) | Move cursor |
| Pinch (Thumb + Index) | Click |
| Two fingers | Scroll |
| Open palm | Pause/Play media |
| Closed fist | Grab/Drag |
| Thumb up | Volume up |
| Thumb down | Volume down |
| Three fingers | Screenshot |
| Wave | System shutdown |
| Two-hand pinch | Zoom |

### Holographic Interface
- Futuristic HUD overlay
- Animated scanning effects
- Real-time gesture labels
- FPS counter
- System status indicators
- Neon glow effects
- Particle systems
- Finger trail visualization

### System Control
- Application launching
- Window management
- Volume control
- Media playback control
- Screenshot capture
- Browser automation

### AI Chat Module
- Natural language queries
- Knowledge base (technology topics)
- Joke telling
- Fun facts
- Weather information (with API)
- Extensible for external AI APIs

---

## Project Structure

```
jarvis_ai_system/
│
├── main.py                          # Main entry point
├── voice_assistant.py               # Voice synthesis & recognition
├── speech_recognition_engine.py     # Advanced speech engine
├── hand_tracking.py                 # MediaPipe hand tracking
├── gesture_recognition.py           # Gesture classification
├── cursor_controller.py             # Mouse control via gestures
├── media_controller.py              # Media playback control
├── system_controller.py             # System operations
├── ai_chat_module.py                # AI chat functionality
├── ui_holographic_overlay.py        # HUD interface
├── jarvis_visuals.py                # Visual effects
├── utils.py                         # Utilities & helpers
│
├── requirements.txt                 # Python dependencies
└── README.md                        # This file
```

---

## Installation

### Prerequisites

- Python 3.8 or higher
- Webcam (for hand tracking)
- Microphone (for voice commands)
- Windows 10/11, macOS, or Linux

### Step 1: Clone or Download

```bash
cd jarvis_ai_system
```

### Step 2: Create Virtual Environment (Recommended)

```bash
# Windows
python -m venv venv
venv\Scripts\activate

# macOS/Linux
python3 -m venv venv
source venv/bin/activate
```

### Step 3: Install Dependencies

```bash
pip install -r requirements.txt
```

### Platform-Specific Notes

#### Windows
- Install [Visual C++ Redistributable](https://aka.ms/vs/17/release/vc_redist.x64.exe) if needed
- For volume control, `pycaw` will be installed automatically

#### macOS
- Install Xcode Command Line Tools: `xcode-select --install`
- For volume control, `osascript` is used

#### Linux
- Install PortAudio: `sudo apt-get install portaudio19-dev`
- For volume control, `pulsectl` will be installed

### Step 4: Verify Installation

```bash
python -c "import cv2; import mediapipe; import speech_recognition; print('All packages installed successfully!')"
```

---

## Usage

### Running JARVIS

```bash
python main.py
```

### Keyboard Shortcuts

| Key | Action |
|-----|--------|
| `Q` | Quit JARVIS |
| `V` | Toggle voice listening |
| `G` | Toggle gesture control |
| `H` | Toggle HUD display |
| `S` | Take screenshot |

### Voice Commands

Start any command with "JARVIS" followed by your request:

**Application Control:**
- "JARVIS, open YouTube"
- "JARVIS, open Google"
- "JARVIS, open VS Code"
- "JARVIS, open browser"

**Media Control:**
- "JARVIS, play music"
- "JARVIS, pause"
- "JARVIS, next song"
- "JARVIS, previous track"

**Volume Control:**
- "JARVIS, increase volume"
- "JARVIS, decrease volume"
- "JARVIS, mute"

**System Control:**
- "JARVIS, take screenshot"
- "JARVIS, switch window"
- "JARVIS, minimize"
- "JARVIS, maximize"

**AI Queries:**
- "JARVIS, what is the weather?"
- "JARVIS, explain Kubernetes"
- "JARVIS, tell me a joke"
- "JARVIS, what time is it?"

**System:**
- "JARVIS, shutdown"
- "JARVIS, help"

### Gesture Control

1. **Move Cursor**: Point with index finger
2. **Click**: Pinch thumb and index finger
3. **Scroll**: Use two fingers (index + middle)
4. **Volume Up**: Thumb up
5. **Volume Down**: Thumb down
6. **Screenshot**: Show three fingers
7. **Drag**: Make a closed fist
8. **Zoom**: Use two hands (pinch in/out)

---

## Configuration

Create a `config.json` file to customize JARVIS:

```json
{
  "voice_rate": 150,
  "voice_volume": 1.0,
  "wake_word": "jarvis",
  "hand_detection_confidence": 0.7,
  "hand_tracking_confidence": 0.7,
  "max_num_hands": 2,
  "cursor_smoothing": 0.5,
  "cursor_speed": 1.5,
  "show_fps": true,
  "show_hud": true,
  "target_fps": 30
}
```

---

## Module Documentation

### Main Module (`main.py`)
The orchestrator that initializes and coordinates all subsystems.

### Voice Assistant (`voice_assistant.py`)
Handles text-to-speech synthesis and speech recognition using pyttsx3 and SpeechRecognition.

### Hand Tracking (`hand_tracking.py`)
Real-time hand tracking using MediaPipe Hands with 21 landmark detection.

### Gesture Recognition (`gesture_recognition.py`)
Classifies hand gestures from tracked landmarks for system control.

### Cursor Controller (`cursor_controller.py`)
Maps gestures to mouse movements and clicks using PyAutoGUI.

### System Controller (`system_controller.py`)
Controls system functions like volume, applications, and screenshots.

### AI Chat Module (`ai_chat_module.py`)
Provides conversational AI capabilities with knowledge base.

### Holographic UI (`ui_holographic_overlay.py`)
Creates futuristic HUD overlay with OpenCV.

### Jarvis Visuals (`jarvis_visuals.py`)
Advanced visual effects including particles, trails, and glows.

---

## Troubleshooting

### Common Issues

#### "No microphone detected"
- Check microphone permissions in system settings
- Try: `python -c "import speech_recognition as sr; print(sr.Microphone.list_microphone_names())"`

#### "Webcam not working"
- Check if another application is using the camera
- Try different camera index: change `cv2.VideoCapture(0)` to `cv2.VideoCapture(1)`

#### "Gestures not recognized"
- Ensure good lighting conditions
- Keep hand within camera frame
- Adjust detection confidence in config

#### "Voice commands not working"
- Speak clearly and at normal volume
- Reduce background noise
- Try calibrating: restart JARVIS in a quiet environment

#### "Import errors"
- Ensure all dependencies are installed: `pip install -r requirements.txt`
- Try reinstalling: `pip install --force-reinstall -r requirements.txt`

### Performance Optimization

For better performance:
1. Lower camera resolution in `main.py`
2. Reduce `target_fps` in config
3. Close other applications
4. Use a faster computer

---

## Advanced Usage

### Custom Voice Commands

Add custom commands in `main.py`:

```python
def _process_voice_command(self, command: str):
    if "custom command" in command:
        # Your custom action
        self.voice_assistant.speak("Custom command executed!")
```

### Custom Gestures

Add custom gestures in `gesture_recognition.py`:

```python
def _recognize_single_hand(self, hand_data, hand_idx):
    # Add your custom gesture detection
    if your_condition:
        return Gesture(
            type=GestureType.CUSTOM,
            confidence=0.9,
            hand_idx=hand_idx
        )
```

### External AI Integration

Integrate OpenAI or other APIs in `ai_chat_module.py`:

```python
def ask(self, query: str) -> str:
    # Add API call here
    response = your_ai_api(query)
    return response
```

---

## Contributing

Contributions are welcome! Areas for improvement:

- Additional gesture recognition
- More voice commands
- Improved AI responses
- Better visual effects
- Platform-specific optimizations
- Bug fixes

---

## License

This project is licensed under the MIT License.

---

## Acknowledgments

- Inspired by JARVIS from Marvel's Iron Man
- Powered by [MediaPipe](https://mediapipe.dev/) for hand tracking
- Speech recognition by [SpeechRecognition](https://github.com/Uberi/speech_recognition)
- Computer vision by [OpenCV](https://opencv.org/)

---

## Future Enhancements

- [ ] Face recognition
- [ ] Eye tracking
- [ ] 3D gesture support
- [ ] Multi-language support
- [ ] Smart home integration
- [ ] Email and calendar management
- [ ] Advanced AI conversation
- [ ] Custom skill plugins

---

<p align="center">
  <b>"I am JARVIS, your AI assistant."</b>
</p>

<p align="center">
  Built with ❤️ using Python
</p>
