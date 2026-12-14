# How It Works

Project: Jarvis AI System
Location: `/Users/sohal/Downloads/jarvis_ai_system`

Inspection basis: first-party Python files, README, requirements, `.gitignore`, repository metadata, logs, cache/runtime folders, screenshots folder, and virtual-environment metadata/package folders present in the project directory. Third-party packages inside virtual environments were treated as installed dependencies, not project-authored source.


## Simple Explanation

Jarvis starts as a Python desktop program. It opens the webcam, listens to the microphone, tracks the user's hand with MediaPipe, turns hand shapes into gestures, controls the mouse with PyAutoGUI, draws a futuristic HUD on the camera feed, and responds to voice commands with system actions or rule-based answers.

## Step 1: User Starts The Application

The expected command is:

```bash
python main.py
```

When run directly, `main.py` prints the title, supported keyboard shortcuts, and basic usage instructions.

## Step 2: Main Class Is Created

`main()` creates `JARVISAISystem()`.

During construction:

1. A `Logger` is created.
2. A `Config` object is created and attempts to load `config.json` if it exists.
3. `PerformanceMonitor` is created.
4. `_init_modules()` loads all main subsystems.
5. Signal handlers are registered for graceful shutdown.

## Step 3: Modules Load

The startup order in `main.py` is:

1. `VoiceAssistant`
2. `HandTracker`
3. `GestureRecognizer`
4. `CursorController`
5. `SystemController`
6. `AIChatModule`
7. `HolographicUI`
8. `JarvisVisuals`

If any module fails during initialization, startup raises an exception and `main()` prints a fatal error.

## Step 4: Voice Assistant Initializes

`VoiceAssistant` initializes two things:

- Text-to-speech with `pyttsx3`.
- Speech-to-text with SpeechRecognition's `Recognizer` and `Microphone`.

It calibrates ambient noise for one second. It then starts two daemon threads:

- `_tts_loop()` to speak queued text.
- `_stt_loop()` to continuously listen for wake-word audio.

Important fact: `main.py` also starts a separate voice thread that calls `listen_for_command()`. This duplicates microphone listening.

## Step 5: Hand Tracking Initializes

`HandTracker` creates a MediaPipe Hands object with:

- `static_image_mode=False`
- `max_num_hands=Config.max_num_hands` default `2`
- minimum detection confidence default `0.7`
- minimum tracking confidence default `0.7`

No project model file is loaded manually. MediaPipe handles its internal model assets.

## Step 6: Gesture Recognition Initializes

`GestureRecognizer` creates a stability filter:

- `last_gesture`
- `locked_gesture`
- `stable_frames`
- `required_frames = 3`

A gesture is emitted only after it remains stable for enough frames.

## Step 7: Cursor Controller Initializes

`CursorController` reads the screen size through PyAutoGUI and prepares state for:

- Cursor enable/active state.
- Smoothed cursor position.
- Velocity and friction.
- Click state.
- Scroll state.

`THUMB_UP` activates cursor control. `THUMB_DOWN` deactivates it.

## Step 8: System Controller Initializes

`SystemController` detects the operating system and prepares platform-specific volume support:

- Windows: `pycaw`/`comtypes` if available.
- macOS: `osascript` if available.
- Linux: `pulsectl` if available.

It also creates the screenshot directory configured as `screenshots`.

## Step 9: Application Starts

`JARVISAISystem.start()` does the following:

1. Sets `running = True`.
2. Speaks a welcome message.
3. Starts `voice_thread` for `_voice_loop()`.
4. Starts `gesture_thread` for `_gesture_loop()`.
5. Enters `_main_loop()`.

## Step 10: Camera Works

`_main_loop()` opens the default webcam:

```python
cap = cv2.VideoCapture(0)
```

It sets preferred resolution and FPS:

- Width: 1280
- Height: 720
- FPS: 30

For each frame:

1. Read frame.
2. Flip horizontally for mirror behavior.
3. Pass frame to hand tracker.
4. Recognize gestures.
5. Update cursor.
6. Draw HUD.
7. Apply visual effects.
8. Show frame with `cv2.imshow()`.
9. Check keyboard shortcuts.
10. Update FPS metrics.

## Step 11: Microphone Works

Microphone audio is captured through SpeechRecognition. Recognition uses Google's speech recognition service through `recognize_google()`. That means command recognition may require network access and can fail if the API request fails.

## Step 12: Speech Works

Speech output uses `pyttsx3`.

Normal non-blocking speech:

```text
voice_assistant.speak(text)
  -> command_queue.put(text)
  -> _tts_loop gets text
  -> tts_engine.say(text)
  -> tts_engine.runAndWait()
```

Blocking speech directly calls `say()` and `runAndWait()` in the caller thread.

## Step 13: Gestures Work

`HandTracker` returns finger state booleans. `GestureRecognizer` interprets them:

- Index only: point.
- Index and middle: two-finger scroll.
- No fingers extended: closed fist.
- Thumb up/down relative to wrist: activate/deactivate.

`CursorController` then acts on gestures:

- `POINT`: move cursor when active.
- `CLOSED_FIST`: click when active.
- `TWO_FINGER`: scroll.
- `THUMB_UP`: activate cursor.
- `THUMB_DOWN`: deactivate cursor.

## Step 14: Commands Execute

Voice commands are processed in `_process_voice_command()`.

Supported actions include:

- Open YouTube.
- Open Google.
- Open VS Code.
- Open browser.
- Play/pause/next media.
- Volume up/down/mute.
- Take screenshot.
- Switch/minimize/maximize window.
- Ask rule-based AI chat questions.
- Weather placeholder response.
- Time response.
- Shutdown Jarvis.
- Help response.

The command must contain `jarvis`; otherwise `_process_voice_command()` returns without action.

## Step 15: Automation Executes

Automation methods are mostly direct PyAutoGUI or platform calls:

```text
voice command
  -> main._process_voice_command
  -> SystemController method
  -> pyautogui / subprocess / webbrowser / osascript / psutil
```

Examples:

- Screenshot: `pyautogui.screenshot().save(...)`
- Browser: `webbrowser.open(...)`
- Media key: `pyautogui.press('playpause')`
- Application launch: `subprocess.Popen(...)` or `open` on macOS

## What Is Unclear

- There is no committed `config.json`, so runtime configuration depends on built-in defaults unless the user creates the file.
- Logs show the app has been run before, but they do not prove every feature works reliably.
- Hardware behavior depends on local camera, microphone, OS permissions, and accessibility permissions.
