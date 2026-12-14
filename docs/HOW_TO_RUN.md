# How To Run

Project: Jarvis AI System
Location: `/Users/sohal/Downloads/jarvis_ai_system`

Inspection basis: first-party Python files, README, requirements, `.gitignore`, repository metadata, logs, cache/runtime folders, screenshots folder, and virtual-environment metadata/package folders present in the project directory. Third-party packages inside virtual environments were treated as installed dependencies, not project-authored source.


## Prerequisites

Required hardware:

- Webcam for hand tracking.
- Microphone for voice commands.
- Speakers or audio output for text-to-speech.

Required OS capabilities:

- Camera permission.
- Microphone permission.
- Accessibility/input-control permission for PyAutoGUI on macOS.

## Python Version

README says Python 3.8 or higher. The project directory contains virtual environments for:

- `venv`: Python 3.14.2
- `venv311`: Python 3.11.15
- `venv_new`: Python 3.11.15

Recommendation: use Python 3.11 for best compatibility with MediaPipe and desktop/audio packages.

## Required Packages

From `requirements.txt`:

- `opencv-python>=4.8.0`
- `mediapipe>=0.10.0`
- `numpy>=1.24.0`
- `SpeechRecognition>=3.10.0`
- `pyttsx3>=2.90`
- `PyAudio>=0.2.13`
- `customtkinter>=5.2.0`
- `Pillow>=10.0.0`
- `screeninfo>=0.8.1`
- `pyautogui>=0.9.54`
- `pynput>=1.7.6`
- `psutil>=5.9.0`
- Windows only: `pycaw`, `comtypes`
- macOS only: `osascript`
- Linux only: `pulsectl`
- `requests>=2.31.0`
- `pyscreenshot>=3.1`

Note: `customtkinter`, `Pillow`, `screeninfo`, `pynput`, `requests`, and `pyscreenshot` appear in requirements but are not used by the inspected first-party runtime path.

## Installation

From the project root:

```bash
cd /Users/sohal/Downloads/jarvis_ai_system
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

The existing project directory already contains `venv`, `venv311`, and `venv_new`, but keeping virtual environments out of the repository folder is cleaner.

## Configuration

No `config.json` file exists in the project root at inspection time. If absent, `Config` uses built-in defaults.

Optional `config.json` example:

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
  "target_fps": 30,
  "screenshot_dir": "screenshots"
}
```

## How To Start

```bash
cd /Users/sohal/Downloads/jarvis_ai_system
source .venv/bin/activate
python main.py
```

The OpenCV window is named `JARVIS AI Interface`.

## How To Stop

Options:

- Press `q` while the OpenCV window is focused.
- Say a command containing `jarvis` and `shutdown`, `goodbye`, or `sleep` if voice recognition works.
- Press `Ctrl+C` in the terminal.

## Keyboard Shortcuts

- `q`: quit.
- `v`: toggle voice listening.
- `g`: intended to toggle gesture control, but currently calls missing `CursorController.toggle_enabled()`.
- `h`: toggle HUD.
- `s`: take screenshot.

## Common Errors

### Camera Does Not Open

Cause:

- Webcam unavailable, blocked by another app, missing permission, or wrong camera index.

Possible fix:

- Close other camera apps.
- Grant camera permission.
- Try changing `cv2.VideoCapture(0)` to another index in development.

### Microphone Errors

Cause:

- Microphone unavailable, missing permission, PyAudio issue, or background microphone contention.

Possible fix:

- Grant microphone permission.
- Verify PyAudio installation.
- Simplify speech pipeline to one listening loop.

### Pressing `g` Crashes

Cause:

- `main.py` calls `cursor_controller.toggle_enabled()`, but the method does not exist.

Status:

- Known bug in current code.

### Speech Recognition API Errors

Cause:

- `recognize_google()` depends on external service/network behavior.

Possible fix:

- Add offline recognition or retry handling.

### PyAutoGUI Permission Problems On macOS

Cause:

- macOS blocks automation without Accessibility permission.

Possible fix:

- Grant Terminal/Python accessibility permission in System Settings.

## Troubleshooting

- Run a simple webcam test with OpenCV.
- Run microphone listing through SpeechRecognition.
- Start in a quiet room for ambient-noise calibration.
- Reduce camera resolution if FPS is poor.
- Watch logs in `logs/` for repeated warnings.
- Use Python 3.11 if dependency compatibility is uncertain.

## Development Mode

Current runtime is development/prototype mode. Recommended development flow:

```bash
python main.py
```

Use module self-tests only with caution. `hand_tracking.py` has a broken direct-run test block.

## Production Mode

No production mode exists. There is no service wrapper, packaged app, Dockerfile, installer, CI/CD, permissions onboarding, or monitoring layer.
