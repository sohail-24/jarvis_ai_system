# Project Architecture

Project: Jarvis AI System
Location: `/Users/sohal/Downloads/jarvis_ai_system`

Inspection basis: first-party Python files, README, requirements, `.gitignore`, repository metadata, logs, cache/runtime folders, screenshots folder, and virtual-environment metadata/package folders present in the project directory. Third-party packages inside virtual environments were treated as installed dependencies, not project-authored source.


## High Level Architecture

The project is a local desktop application. It does not expose a web server or backend API. The main runtime is a camera loop plus background voice threads.

```text
+-----------------------------+
| main.py / JARVISAISystem    |
+--------------+--------------+
               |
               v
+--------------+-------------------------------+
| Initialization                               |
| VoiceAssistant, HandTracker, GestureRecognizer|
| CursorController, SystemController, AIChat    |
| HolographicUI, JarvisVisuals                  |
+--------------+-------------------------------+
               |
       +-------+--------+
       |                |
       v                v
+------+-------+   +----+------------------+
| Voice Thread |   | OpenCV Main UI Thread |
+------+-------+   +----+------------------+
       |                |
       v                v
SpeechRecognition   Camera -> MediaPipe -> Gestures
pyttsx3 TTS         -> Cursor -> HUD -> Effects -> imshow
```

## System Components

- `main.py`: orchestrates startup, shutdown, voice command routing, camera loop, keyboard shortcuts, and subsystem calls.
- `voice_assistant.py`: TTS and STT wrapper using `pyttsx3` and SpeechRecognition.
- `speech_recognition_engine.py`: alternate advanced speech engine, currently not used by `main.py`.
- `hand_tracking.py`: MediaPipe Hands wrapper returning landmarks, handedness, bounding boxes, and finger states.
- `gesture_recognition.py`: transforms finger states and landmark positions into gesture objects.
- `cursor_controller.py`: maps gestures to mouse movement, click, scroll, activation, and deactivation.
- `system_controller.py`: opens apps/websites, controls volume/media keys, screenshots, windows, shutdown/restart, system info.
- `media_controller.py`: standalone media controller, currently not integrated into `main.py`.
- `ai_chat_module.py`: rule-based conversational response engine.
- `ui_holographic_overlay.py`: OpenCV HUD overlay.
- `jarvis_visuals.py`: OpenCV visual effects.
- `utils.py`: logging, config, performance monitor, timers, math helpers, color palette.

## Package Structure

There is no Python package directory and no `__init__.py`. The application is a flat collection of modules in the project root.

```text
jarvis_ai_system/
├── main.py
├── voice_assistant.py
├── speech_recognition_engine.py
├── hand_tracking.py
├── gesture_recognition.py
├── cursor_controller.py
├── system_controller.py
├── media_controller.py
├── ai_chat_module.py
├── ui_holographic_overlay.py
├── jarvis_visuals.py
├── utils.py
├── README.md
├── requirements.txt
├── logs/
├── screenshots/
├── __pycache__/
├── venv/
├── venv311/
└── venv_new/
```

## Data Flow

```text
Camera frame
  -> HandTracker.process_frame(frame)
  -> hand_data dict
  -> GestureRecognizer.recognize(hand_data)
  -> list[Gesture]
  -> CursorController.update(gestures, hand_data)
  -> HolographicUI.create_overlay(...)
  -> JarvisVisuals.apply_effects(...)
  -> cv2.imshow(...)
```

Voice flow:

```text
Microphone audio
  -> SpeechRecognition recognizer
  -> Google Speech Recognition request
  -> recognized text
  -> main._process_voice_command(command)
  -> SystemController or AIChatModule
  -> VoiceAssistant.speak(response)
  -> pyttsx3 output
```

## Request Flow

There are no HTTP requests for app commands. User requests arrive as:

- Voice input through microphone.
- Keyboard input through `cv2.waitKey`.
- Hand movement through webcam frames.

External network use can occur when SpeechRecognition calls Google recognition and when `webbrowser.open()` opens URLs. The weather and external AI API paths are placeholders only.

## AI Pipeline

Implemented AI pipeline is rule-based:

```text
query string
  -> AIChatModule.ask(query)
  -> lower/strip
  -> append user message to conversation_history
  -> _process_query(query)
       -> greeting/farewell/thanks/identity/time/date/joke/fact/weather/help
       -> technology knowledge_base search
       -> default fallback response
  -> append assistant message to conversation_history
  -> return response string
```

There is no LLM, vector database, embeddings pipeline, model loading, retrieval system, memory database, Ollama, OpenAI, TensorFlow, PyTorch, or Whisper integration in first-party code.

## Camera Pipeline

```text
cv2.VideoCapture(0)
  -> configure width=1280 height=720 fps=30
  -> read frame
  -> cv2.flip(frame, 1)
  -> HandTracker.process_frame(frame)
  -> MediaPipe Hands on resized 640x480 RGB frame
  -> normalized landmarks
  -> bounding boxes calculated against original frame shape
  -> finger state booleans
```

The camera loop runs in the main thread because OpenCV display handling is commonly main-thread sensitive.

## Speech Pipeline

`VoiceAssistant` initializes:

- `pyttsx3` TTS engine.
- SpeechRecognition `Recognizer`.
- SpeechRecognition `Microphone`.
- Ambient noise adjustment.
- TTS background thread.
- STT background thread.

`main.py` additionally starts its own voice thread calling `voice_assistant.listen_for_command()`. This creates duplicate listening behavior because `VoiceAssistant` also has `_stt_loop()` listening continuously.

## Gesture Pipeline

```text
hand_data['finger_states'] + hand_data['landmarks']
  -> GestureRecognizer._recognize_single_hand(...)
  -> raw gesture candidate
  -> _vision_pro_filter(...)
  -> gesture emitted only after stable repeated frames
```

Recognized gestures:

- `CLOSED_FIST`: all fingers not extended.
- `TWO_FINGER`: index and middle extended, ring and pinky not extended, with gap threshold.
- `POINT`: index extended and other non-thumb fingers not extended.
- `THUMB_UP`: thumb tip sufficiently above wrist.
- `THUMB_DOWN`: thumb tip sufficiently below wrist.

## Face Recognition

No face recognition component exists in the inspected first-party code.

## Voice Recognition

Speech recognition exists. Biometric speaker/voice identity recognition does not exist.

## Automation

Automation is implemented as direct desktop/system actions:

- `webbrowser.open()` for websites.
- `subprocess.Popen()` and platform app paths for applications.
- `pyautogui.press()` and mouse APIs for media keys, cursor, screenshots, window shortcuts.
- Platform-specific volume handling through pycaw, osascript, or pulsectl where available.

## External APIs

Detected external APIs/libraries:

- Google Speech Recognition through the SpeechRecognition package.
- MediaPipe Hands internal model APIs.
- PyAutoGUI desktop automation APIs.
- `webbrowser` for browser launching.
- `osascript` for macOS volume control when available.
- `pycaw`/`comtypes` for Windows volume control when available.
- `pulsectl` for Linux volume control when available.

Configured but not implemented:

- Weather API integration.
- External AI provider integration.

## Model Loading

No project-owned model files are loaded. MediaPipe Hands loads its own packaged models internally through `mp.solutions.hands.Hands(...)`.

## Threading

Runtime threads:

```text
main thread
  -> OpenCV camera/display loop

voice_thread from main.py
  -> voice_assistant.listen_for_command()

VoiceAssistant.tts_thread
  -> _tts_loop()

VoiceAssistant.stt_thread
  -> _stt_loop()

gesture_thread from main.py
  -> sleep loop only; actual gesture processing happens in main thread
```

## Event Flow

```text
Start app
  -> initialize modules
  -> speak welcome message
  -> start voice thread
  -> start gesture sleep thread
  -> run camera loop
  -> handle frames, gestures, cursor, HUD, visuals
  -> handle keyboard shortcuts
  -> shutdown on q/signal/voice shutdown
```

## Dependency Graph

```text
main
├── voice_assistant -> utils, speech_recognition, pyttsx3
├── hand_tracking -> utils, cv2, numpy, mediapipe
├── gesture_recognition -> utils, hand_tracking, numpy
├── cursor_controller -> utils, gesture_recognition, pyautogui
├── system_controller -> utils, pyautogui, psutil, webbrowser, subprocess
├── ai_chat_module -> utils
├── ui_holographic_overlay -> utils, gesture_recognition, cv2, numpy
└── jarvis_visuals -> utils, cv2, numpy

orphan from main:
├── media_controller -> utils, pyautogui imported dynamically
└── speech_recognition_engine -> utils, speech_recognition
```

## Component Interaction

The orchestrator owns all major components. Components do not communicate through a formal event bus. Most interactions are direct method calls from `main.py`.
