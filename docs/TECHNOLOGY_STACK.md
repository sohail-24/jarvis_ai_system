# Technology Stack

Project: Jarvis AI System
Location: `/Users/sohal/Downloads/jarvis_ai_system`

Inspection basis: first-party Python files, README, requirements, `.gitignore`, repository metadata, logs, cache/runtime folders, screenshots folder, and virtual-environment metadata/package folders present in the project directory. Third-party packages inside virtual environments were treated as installed dependencies, not project-authored source.


## Python

Used as the primary programming language. The code uses classes, dataclasses, enums, threads, queues, subprocesses, platform detection, logging, type hints, and standard library helpers.

Detected local virtual environments:

- Python 3.14.2 in `venv`.
- Python 3.11.15 in `venv311`.
- Python 3.11.15 in `venv_new`.

## OpenCV

Imported as `cv2`.

Used for:

- Webcam capture.
- Frame flipping.
- Color conversion.
- Window display.
- Keyboard input polling.
- Drawing text, lines, rectangles, circles, HUD elements, and visual effects.

## SpeechRecognition

Imported as `speech_recognition as sr`.

Used for:

- Microphone access.
- Ambient noise calibration.
- Audio listening.
- Google speech recognition through `recognize_google()`.

No offline recognizer is implemented in first-party code.

## MediaPipe

Imported as `mediapipe as mp` in `hand_tracking.py`.

Used for:

- MediaPipe Hands solution.
- Detecting hand landmarks.
- Handedness classification.

The project does not include its own MediaPipe model files.

## TensorFlow

Not used in first-party code.

## PyTorch

Not used in first-party code.

## Whisper

Not used in first-party code.

The installed SpeechRecognition package may include optional recognizer modules for Whisper in its package, but the Jarvis first-party code does not call them.

## LLMs

No LLM is used in first-party code.

`AIChatModule.set_external_ai()` is a placeholder. `requirements.txt` comments mention optional OpenAI and Google Generative AI packages, but they are commented out.

## Ollama

Not used.

## Automation Libraries

### PyAutoGUI

Used for:

- Mouse movement.
- Mouse click.
- Scroll.
- Keyboard/media keys.
- Screenshots.
- Window shortcut keys.

### psutil

Used for:

- Process iteration/termination.
- CPU/memory/disk/system information.

### subprocess

Used for:

- Application launching.
- Platform-specific commands.

### webbrowser

Used for:

- Opening URLs in the system browser.

### pycaw / comtypes

Windows-only volume control dependencies listed in requirements and used conditionally in `SystemController`.

### osascript

macOS volume control dependency listed in requirements and used conditionally in `SystemController`.

### pulsectl

Linux volume control dependency listed in requirements and used conditionally in `SystemController`.

## GUI Libraries

### OpenCV UI

The actual runtime UI is an OpenCV window.

### customtkinter

Listed in requirements but not used by first-party code inspected.

### Pillow

Listed in requirements but not used by first-party code inspected.

### screeninfo

Listed in requirements but not used by first-party code inspected.

## Networking Libraries

### requests

Listed in requirements but not used by first-party code inspected.

### Google Speech Recognition Endpoint

The SpeechRecognition package's `recognize_google()` method is used, which may require network access.

## Other Libraries

### NumPy

Used heavily for geometry, interpolation, random visual effects, distance calculations, and array operations.

### pyttsx3

Used for offline text-to-speech synthesis.

### PyAudio

Required by SpeechRecognition microphone support.

### pynput

Listed in requirements but not used by first-party code inspected.

### pyscreenshot

Listed in requirements but not used by first-party code inspected.
