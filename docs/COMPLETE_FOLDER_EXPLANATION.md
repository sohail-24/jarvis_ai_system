# Complete Folder Explanation

Project: Jarvis AI System
Location: `/Users/sohal/Downloads/jarvis_ai_system`

Inspection basis: first-party Python files, README, requirements, `.gitignore`, repository metadata, logs, cache/runtime folders, screenshots folder, and virtual-environment metadata/package folders present in the project directory. Third-party packages inside virtual environments were treated as installed dependencies, not project-authored source.


## Root Folder: `jarvis_ai_system/`

Purpose: contains all first-party source files, README, dependency declaration, logs, screenshots folder, Python caches, Git metadata, and local virtual environments.

Important files:

- `main.py`: runtime entry point and orchestrator.
- `voice_assistant.py`: TTS/STT assistant.
- `speech_recognition_engine.py`: alternate speech engine not wired into main runtime.
- `hand_tracking.py`: MediaPipe hand tracking.
- `gesture_recognition.py`: gesture classification.
- `cursor_controller.py`: PyAutoGUI cursor automation.
- `system_controller.py`: OS and desktop automation.
- `media_controller.py`: standalone media controller not wired into main runtime.
- `ai_chat_module.py`: local rule-based chat.
- `ui_holographic_overlay.py`: OpenCV HUD.
- `jarvis_visuals.py`: OpenCV visual effects.
- `utils.py`: common helpers.
- `requirements.txt`: dependency list.
- `README.md`: existing project README.
- `.gitignore`: ignore rules.

Responsibilities:

- Run the assistant.
- Define all implemented behavior.
- Provide project metadata and dependency information.

Dependencies:

- OpenCV, MediaPipe, NumPy, SpeechRecognition, pyttsx3, PyAudio, PyAutoGUI, psutil, platform-specific audio packages.

## `.git/`

Purpose: Git repository metadata.

Facts:

- Branch: `main`.
- Recent commits: `remove virtual environment from repo`, `Initial commit - JARVIS AI gesture control system`.
- Not application runtime code.

## `__pycache__/`

Purpose: Python bytecode cache files for Python 3.11 and Python 3.14.

Files:

- Cached `.pyc` files for most first-party modules.

Responsibilities:

- Runtime cache only.
- Not source code.

## `logs/`

Purpose: runtime log output from `Logger`.

Files inspected:

- `jarvis_20260307.log`
- `jarvis_20260311.log`
- `jarvis_20260312.log`
- `jarvis_20260314.log`
- `jarvis_20260323.log`
- `jarvis_20260325.log`
- `jarvis_20260403.log`
- `jarvis_20260622.log`

Facts:

- Logs total 3,626 lines.
- Repeated warnings include `Could not understand audio`.
- Some log files are tracked by Git; later logs appear untracked/ignored based on `.gitignore` and `git status`.

Responsibilities:

- Operational diagnostics.

## `screenshots/`

Purpose: destination for screenshots captured by `SystemController.take_screenshot()`.

Facts:

- No files were found in this folder during inspection.

## `venv/`

Purpose: local Python virtual environment.

Facts:

- Python version: 3.14.2.
- Size: about 409 MB.
- Contains installed third-party packages.
- Contains 215 top-level `.dist-info` package metadata directories.
- Ignored by `.gitignore`.

Responsibilities:

- Runtime dependency environment.
- Not project-authored source.

## `venv311/`

Purpose: local Python virtual environment.

Facts:

- Python version: 3.11.15.
- Size: about 476 MB.
- Contains installed third-party packages.
- Contains 215 top-level `.dist-info` package metadata directories.
- Ignored by `.gitignore`.

Responsibilities:

- Runtime dependency environment.
- Not project-authored source.

## `venv_new/`

Purpose: local Python virtual environment.

Facts:

- Python version: 3.11.15.
- Size: about 476 MB.
- Contains installed third-party packages.
- Contains 215 top-level `.dist-info` package metadata directories.
- Currently untracked according to `git status`.

Responsibilities:

- Runtime dependency environment.
- Not project-authored source.

## `docs/`

Purpose: generated documentation folder requested by this task.

Files:

- The 15 Markdown documents requested in the task.

Responsibilities:

- Explain architecture, status, execution, code, interview prep, roadmap, and flow diagrams.
