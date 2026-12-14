# File By File Analysis

Project: Jarvis AI System
Location: `/Users/sohal/Downloads/jarvis_ai_system`

Inspection basis: first-party Python files, README, requirements, `.gitignore`, repository metadata, logs, cache/runtime folders, screenshots folder, and virtual-environment metadata/package folders present in the project directory. Third-party packages inside virtual environments were treated as installed dependencies, not project-authored source.


## First-Party Source Files

### `main.py`

Purpose: application entry point and orchestrator.

Classes:

- `JARVISAISystem`

Functions:

- `main()`

Inputs:

- Camera frames from webcam.
- Voice commands from microphone.
- Keyboard input from OpenCV window.

Outputs:

- OpenCV window display.
- Spoken responses.
- Desktop automation actions.
- Logs.
- Screenshots when requested.

Dependencies:

- `cv2`, `numpy`, `threading`, `signal`, and all first-party modules.

Role:

- Owns subsystem lifecycle and command routing.

Known issues:

- Calls missing `CursorController.toggle_enabled()`.
- Starts a gesture thread that does not process gestures.
- Voice loop duplicates microphone listening already started in `VoiceAssistant`.

### `voice_assistant.py`

Purpose: text-to-speech and speech-to-text helper.

Classes:

- `VoiceAssistant`

Functions:

- local `clamp()`

Inputs:

- Microphone audio.
- Text to speak.

Outputs:

- Recognized text.
- Spoken audio.
- Logs.

Dependencies:

- SpeechRecognition, pyttsx3, threading, queue, utils.

Role:

- Provides speech interface.

Known issues:

- Shared queue for TTS and recognized commands.
- Continuous STT thread competes with `main.py` voice loop.

### `speech_recognition_engine.py`

Purpose: alternate speech recognition engine with callbacks and queues.

Classes:

- `SpeechRecognitionEngine`

Inputs:

- Microphone audio.

Outputs:

- Wake-word callbacks.
- Command callbacks.
- Command queue entries.

Dependencies:

- SpeechRecognition, NumPy, threading, queue, utils.

Role:

- More structured speech engine, but not used by `main.py`.

Known issues:

- `get_audio_level()` is placeholder.
- Duplicates functionality from `voice_assistant.py`.

### `hand_tracking.py`

Purpose: hand landmark detection and hand-state extraction.

Classes:

- `HandLandmarks`
- `HandTracker`

Inputs:

- OpenCV BGR video frames.

Outputs:

- `hand_data` dictionary with hands detected, landmarks, handedness, bounding boxes, and finger states.

Dependencies:

- OpenCV, NumPy, MediaPipe, utils.

Role:

- Vision feature extraction.

Known issues:

- Direct-run self-test references undefined names.
- Smoothing inside `process_frame()` is ineffective because `detected_hands` is cleared before checking previous hands.

### `gesture_recognition.py`

Purpose: classify gestures from hand data.

Classes:

- `GestureType`
- `Gesture`
- `GestureRecognizer`

Inputs:

- `hand_data` from `HandTracker`.

Outputs:

- List of `Gesture` objects.

Dependencies:

- NumPy, utils, `HandTracker` constants.

Role:

- Converts landmarks/finger states into semantic actions.

### `cursor_controller.py`

Purpose: map gestures to cursor actions.

Classes:

- `CursorController`

Inputs:

- List of gestures.
- Hand data.

Outputs:

- Mouse movement.
- Mouse clicks.
- Scroll events.

Dependencies:

- PyAutoGUI, utils, gesture definitions.

Role:

- Desktop pointer automation.

Known issues:

- Missing `toggle_enabled()` despite `main.py` expecting it.
- `_handle_scroll()` exists but is not used by the current update path.

### `system_controller.py`

Purpose: desktop/system automation.

Classes:

- `SystemController`

Inputs:

- Command method calls.

Outputs:

- App launches.
- Browser launches.
- Screenshots.
- Volume/media/window/system actions.
- System info dictionaries.

Dependencies:

- `os`, `platform`, `subprocess`, `webbrowser`, PyAutoGUI, psutil, optional platform audio packages.

Role:

- Action execution layer for system commands.

### `media_controller.py`

Purpose: standalone media-control abstraction.

Classes:

- `MediaController`

Inputs:

- Method calls for media actions.

Outputs:

- Media key events.
- Volume state updates.

Dependencies:

- PyAutoGUI imported dynamically, platform, utils.

Role:

- Not used by `main.py`; overlaps with `SystemController` media methods.

Known issues:

- `get_media_info()` is placeholder.
- Internal `current_volume` may not match real system volume.

### `ai_chat_module.py`

Purpose: local rule-based chat and simple knowledge responses.

Classes:

- `AIChatModule`

Inputs:

- Query strings.

Outputs:

- Response strings.
- Conversation history entries.

Dependencies:

- random, datetime, utils.

Role:

- Basic conversational layer.

Known issues:

- No real external AI API implementation.
- Weather is placeholder only.
- Imports `re` but does not use it.

### `ui_holographic_overlay.py`

Purpose: draw HUD overlay.

Classes:

- `UIElement`
- `HolographicUI`

Inputs:

- Current frame.
- Hand data.
- Gestures.
- Voice listening state.
- FPS.

Outputs:

- Frame with HUD overlay.

Dependencies:

- OpenCV, NumPy, utils, gesture dataclass.

Role:

- Main visual feedback layer.

### `jarvis_visuals.py`

Purpose: additional visual effects.

Classes:

- `JarvisVisuals`

Inputs:

- Current frame.
- Hand data.

Outputs:

- Frame with rings, particles, trails, and glow effects.

Dependencies:

- OpenCV, NumPy, deque, utils, random.

Role:

- Visual polish layer.

### `utils.py`

Purpose: shared infrastructure and helper functions.

Classes:

- `Logger`
- `Config`
- `PerformanceMonitor`
- `GestureBuffer`
- `CooldownTimer`
- `ColorPalette`

Functions:

- `map_value`, `clamp`, `smooth_value`, `calculate_distance`, `calculate_angle`, `create_directory`, `get_timestamp`, `format_time`, `hex_to_bgr`, `interpolate_color`

Role:

- Common support code.

## Configuration And Documentation Files

### `requirements.txt`

Purpose: declares Python dependencies.

Role:

- Installation reference.

Notable fact:

- Includes dependencies not used by first-party runtime path.

### `README.md`

Purpose: existing project documentation.

Role:

- User-facing overview.

Notable fact:

- Claims several features not implemented in code, including pinch click, open palm media control, three-finger screenshot, wave shutdown, two-hand zoom, weather API, and external AI APIs.

### `.gitignore`

Purpose: ignore generated files and runtime folders.

Rules include:

- `venv/`, `venv311/`, `__pycache__/`, `*.pyc`, `.env`, `.DS_Store`, `logs/*`, `screenshots/*`.

## Runtime/Generated Files

### `logs/*.log`

Purpose: runtime logs.

Role:

- Diagnostics.

### `screenshots/`

Purpose: screenshot output folder.

Role:

- Empty at inspection time.

### `__pycache__/*.pyc`

Purpose: Python bytecode cache.

Role:

- Generated runtime files, not source.

### `venv/`, `venv311/`, `venv_new/`

Purpose: local virtual environments.

Role:

- Installed dependency environments, not first-party source.
