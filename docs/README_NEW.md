# README New

Project: Jarvis AI System
Location: `/Users/sohal/Downloads/jarvis_ai_system`

Inspection basis: first-party Python files, README, requirements, `.gitignore`, repository metadata, logs, cache/runtime folders, screenshots folder, and virtual-environment metadata/package folders present in the project directory. Third-party packages inside virtual environments were treated as installed dependencies, not project-authored source.


# Jarvis AI System

A Python desktop assistant prototype that combines webcam hand tracking, gesture recognition, speech recognition, text-to-speech, desktop automation, and a real-time OpenCV HUD.

## Project Overview

Jarvis AI System is inspired by multimodal assistant interfaces. It lets a user interact with the desktop through voice commands and hand gestures. The current implementation is a local prototype, not a packaged production app.

## Features

Implemented:

- Real-time webcam capture with OpenCV.
- MediaPipe Hands landmark detection.
- Finger-state detection.
- Gesture recognition for point, two-finger scroll, closed fist, thumb up, and thumb down.
- Gesture-based cursor movement, click, and scroll through PyAutoGUI.
- Speech recognition using SpeechRecognition.
- Text-to-speech using pyttsx3.
- Basic voice commands for browser/app launch, screenshots, volume, media, windows, time, help, and shutdown.
- Rule-based AI chat module with jokes, facts, and technology knowledge snippets.
- OpenCV holographic HUD and visual effects.
- Runtime logging.

Not currently implemented:

- LLM integration.
- Face recognition.
- Biometric voice recognition.
- Whisper/Ollama/TensorFlow/PyTorch integration.
- Real weather API.
- Automated tests.
- Production packaging.

## Architecture

```text
main.py / JARVISAISystem
├── VoiceAssistant              # STT/TTS
├── HandTracker                 # MediaPipe hand landmarks
├── GestureRecognizer           # landmark/finger-state to gestures
├── CursorController            # PyAutoGUI mouse actions
├── SystemController            # OS and desktop actions
├── AIChatModule                # rule-based responses
├── HolographicUI               # OpenCV HUD
└── JarvisVisuals               # OpenCV visual effects
```

## Folder Structure

```text
jarvis_ai_system/
├── main.py
├── ai_chat_module.py
├── cursor_controller.py
├── gesture_recognition.py
├── hand_tracking.py
├── jarvis_visuals.py
├── media_controller.py
├── speech_recognition_engine.py
├── system_controller.py
├── ui_holographic_overlay.py
├── utils.py
├── voice_assistant.py
├── requirements.txt
├── README.md
├── logs/
├── screenshots/
└── docs/
```

## Installation

Recommended Python version: Python 3.11.

```bash
cd /Users/sohal/Downloads/jarvis_ai_system
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Usage

```bash
python main.py
```

Keyboard shortcuts:

- `q`: quit.
- `v`: toggle voice listening.
- `g`: currently intended to toggle gesture control, but this path needs a code fix because `CursorController.toggle_enabled()` is missing.
- `h`: toggle HUD.
- `s`: take screenshot.

Example voice commands:

```text
Jarvis open YouTube
Jarvis open Google
Jarvis open browser
Jarvis play music
Jarvis pause
Jarvis next song
Jarvis increase volume
Jarvis decrease volume
Jarvis mute
Jarvis take screenshot
Jarvis switch window
Jarvis what time is it
Jarvis tell me a joke
Jarvis explain Kubernetes
Jarvis help
Jarvis shutdown
```

## Screenshots

Placeholder:

```text
Add screenshots of the OpenCV HUD window here after running the app.
```

## Configuration

The app attempts to load `config.json` from the current working directory. If it does not exist, defaults from `utils.Config` are used.

Example:

```json
{
  "voice_rate": 150,
  "voice_volume": 1.0,
  "wake_word": "jarvis",
  "hand_detection_confidence": 0.7,
  "hand_tracking_confidence": 0.7,
  "max_num_hands": 2,
  "show_fps": true,
  "show_hud": true,
  "screenshot_dir": "screenshots"
}
```

## Dependencies

See `requirements.txt` for the full dependency list. Main runtime dependencies include:

- OpenCV
- MediaPipe
- NumPy
- SpeechRecognition
- pyttsx3
- PyAudio
- PyAutoGUI
- psutil

## Known Issues

- `g` shortcut calls a missing cursor-controller method.
- `VoiceAssistant` has duplicate/competing microphone loops with `main.py`.
- TTS and recognized command text share one queue.
- `hand_tracking.py` direct-run self-test has undefined names.
- `media_controller.py` and `speech_recognition_engine.py` are not wired into the main runtime.
- Several README-era feature claims are placeholders rather than implemented features.

## Contributing

Suggested contribution areas:

- Fix runtime bugs.
- Add automated tests with mocked hardware.
- Refactor command routing into a registry.
- Add real AI provider integration.
- Add config schema validation.
- Improve platform-specific automation.
- Package the app for desktop usage.

## License

The existing README states MIT License, but no separate `LICENSE` file was found during inspection. Add a `LICENSE` file if MIT licensing is intended.

## Future Work

- Unified speech pipeline.
- Offline STT option.
- LLM integration.
- Face recognition if required.
- Safer automation permissions.
- Better onboarding and troubleshooting.
- CI/CD and packaging.
