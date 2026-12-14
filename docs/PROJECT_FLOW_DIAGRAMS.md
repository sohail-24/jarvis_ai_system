# Project Flow Diagrams

Project: Jarvis AI System
Location: `/Users/sohal/Downloads/jarvis_ai_system`

Inspection basis: first-party Python files, README, requirements, `.gitignore`, repository metadata, logs, cache/runtime folders, screenshots folder, and virtual-environment metadata/package folders present in the project directory. Third-party packages inside virtual environments were treated as installed dependencies, not project-authored source.


## Application Startup

```text
python main.py
    |
    v
print banner and shortcuts
    |
    v
JARVISAISystem.__init__
    |
    +--> Logger
    +--> Config.load(config.json if present)
    +--> PerformanceMonitor
    +--> _init_modules()
    |       +--> VoiceAssistant
    |       +--> HandTracker
    |       +--> GestureRecognizer
    |       +--> CursorController
    |       +--> SystemController
    |       +--> AIChatModule
    |       +--> HolographicUI
    |       +--> JarvisVisuals
    |
    +--> signal handlers
    |
    v
JARVISAISystem.start()
    |
    +--> speak welcome
    +--> start voice thread
    +--> start gesture sleep thread
    +--> enter main OpenCV loop
```

## Module Interaction

```text
                 +-------------------+
                 |      main.py      |
                 +---------+---------+
                           |
    +----------------------+----------------------+
    |                      |                      |
    v                      v                      v
VoiceAssistant       HandTracker           SystemController
    |                      |                      |
    v                      v                      v
pyttsx3/STT          GestureRecognizer      pyautogui/webbrowser
                           |
                           v
                    CursorController
                           |
                           v
                       PyAutoGUI

    +----------------------+----------------------+
    |                                             |
    v                                             v
HolographicUI                                JarvisVisuals
    |                                             |
    +----------------------+----------------------+
                           v
                    OpenCV display
```

## AI Pipeline

```text
voice/text query
    |
    v
AIChatModule.ask(query)
    |
    v
normalize query
    |
    v
store user entry in conversation_history
    |
    v
_process_query(query)
    |
    +--> greeting/farewell/thanks
    +--> identity
    +--> time/date
    +--> joke/fun fact
    +--> weather placeholder
    +--> help
    +--> knowledge_base lookup
    +--> fallback response
    |
    v
store assistant entry
    |
    v
return response string
```

## Speech Pipeline

```text
Microphone
   |
   v
SpeechRecognition Recognizer
   |
   v
recognize_google(audio)
   |
   v
text command
   |
   v
main._process_voice_command(command)
   |
   +--> SystemController action
   +--> AIChatModule response
   +--> shutdown/help/time branch
   |
   v
VoiceAssistant.speak(response)
   |
   v
pyttsx3 TTS output
```

Current concurrency issue:

```text
VoiceAssistant._stt_loop  ----+
                              +--> microphone resource contention risk
main._voice_loop          ----+
```

## Gesture Pipeline

```text
hand_data
   |
   v
GestureRecognizer.recognize()
   |
   v
_recognize_single_hand()
   |
   +--> extended == 0            -> CLOSED_FIST
   +--> index + middle extended  -> TWO_FINGER
   +--> index only               -> POINT
   +--> thumb above wrist        -> THUMB_UP
   +--> thumb below wrist        -> THUMB_DOWN
   |
   v
_vision_pro_filter()
   |
   v
stable gestures
```

## Face Recognition Flow

```text
No face recognition flow exists in the current first-party code.

Missing pieces would include:
camera frame -> face detector -> embedding/identity model -> match result -> action
```

## Automation Flow

```text
Voice command or keyboard shortcut
      |
      v
main._process_voice_command or key handler
      |
      v
SystemController
      |
      +--> open_browser()      -> webbrowser.open()
      +--> open_application()  -> subprocess/open/os.startfile
      +--> take_screenshot()   -> pyautogui.screenshot()
      +--> media_*()           -> pyautogui media keys
      +--> volume_*()          -> pycaw/osascript/pulsectl/pyautogui
      +--> window methods      -> pyautogui keyboard shortcuts
```

## Overall Architecture

```text
+---------------------------------------------------------+
|                 Jarvis AI System                        |
|                                                         |
|  +----------------+      +---------------------------+  |
|  | Speech Input   |      | Camera Input              |  |
|  | + TTS Output   |      | OpenCV + MediaPipe        |  |
|  +-------+--------+      +-------------+-------------+  |
|          |                             |                |
|          v                             v                |
|  +-------+--------+      +-------------+-------------+  |
|  | Command Router |      | Gesture Recognition        |  |
|  +-------+--------+      +-------------+-------------+  |
|          |                             |                |
|          v                             v                |
|  +-------+--------+      +-------------+-------------+  |
|  | System Actions |      | Cursor Controller          |  |
|  | AI Chat Rules  |      | PyAutoGUI Mouse            |  |
|  +-------+--------+      +-------------+-------------+  |
|          |                             |                |
|          +-------------+---------------+                |
|                        v                                |
|              +---------+---------+                      |
|              | HUD + Visuals     |                      |
|              | OpenCV Display    |                      |
|              +-------------------+                      |
+---------------------------------------------------------+
```
