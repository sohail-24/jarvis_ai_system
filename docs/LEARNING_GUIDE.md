# Learning Guide

Project: Jarvis AI System
Location: `/Users/sohal/Downloads/jarvis_ai_system`

Inspection basis: first-party Python files, README, requirements, `.gitignore`, repository metadata, logs, cache/runtime folders, screenshots folder, and virtual-environment metadata/package folders present in the project directory. Third-party packages inside virtual environments were treated as installed dependencies, not project-authored source.


## How To Understand The Codebase

Start with the runtime path, not the README claims. The most important fact is that `main.py` wires the actual app together.

## Recommended Reading Path

1. Read `main.py` to understand lifecycle and data flow.
2. Read `utils.py` for config/logging/timers/colors.
3. Read `hand_tracking.py` to understand `hand_data` shape.
4. Read `gesture_recognition.py` to understand gestures.
5. Read `cursor_controller.py` to understand desktop mouse actions.
6. Read `voice_assistant.py` to understand speech input/output.
7. Read `system_controller.py` to understand command side effects.
8. Read `ai_chat_module.py` to understand rule-based responses.
9. Read `ui_holographic_overlay.py` and `jarvis_visuals.py` for display logic.
10. Read orphan modules last: `speech_recognition_engine.py` and `media_controller.py`.

## Important Modules

- `main.py`: source of truth for actual runtime behavior.
- `hand_tracking.py`: shape of visual input data.
- `gesture_recognition.py`: gesture semantics.
- `cursor_controller.py`: gesture actions.
- `voice_assistant.py`: speech input/output.
- `system_controller.py`: system side effects.

## Mental Model

```text
Inputs:
  camera, microphone, keyboard

Processing:
  MediaPipe, gesture rules, speech recognition, command routing

Actions:
  cursor, browser/app launch, media keys, volume, screenshots

Feedback:
  speech, OpenCV HUD, logs
```

## Debugging Strategy

### Startup Problems

- Check imports.
- Check dependency installation.
- Check camera and microphone permissions.
- Check logs.

### Camera Problems

- Verify `cv2.VideoCapture(0)` opens.
- Check if another app owns the webcam.
- Lower resolution if performance is poor.

### Hand Tracking Problems

- Inspect `hand_data['hands_detected']`.
- Verify lighting and hand position.
- Tune detection/tracking confidence.

### Gesture Problems

- Print or log `finger_states`.
- Confirm gestures remain stable for at least `required_frames`.
- Check whether cursor is active.

### Cursor Problems

- Confirm PyAutoGUI has OS permission.
- Confirm `cursor_active` is true.
- Confirm point gesture is emitted.
- Watch `cursor_x`/`cursor_y` and screen dimensions.

### Voice Problems

- Verify microphone permissions.
- Test SpeechRecognition separately.
- Check logs for `Could not understand audio` or API errors.
- Remove duplicate listeners before deeper debugging.

### Command Problems

- Confirm command text contains `jarvis`.
- Check `_process_voice_command()` branch order.
- Confirm called `SystemController` method works manually.

## How To Extend The Project

Best next extension path:

1. Create a command registry.
2. Move each voice command into a named handler.
3. Add tests for command parsing.
4. Add new command handlers one at a time.
5. Add UI/HUD indicators only after behavior works.

## How To Safely Modify Modules

- Do not change multiple pipelines at once.
- Mock PyAutoGUI and SpeechRecognition in tests.
- Keep hardware side effects behind adapter classes.
- Add logging around new actions.
- Add config options for thresholds.
- Verify behavior with camera/microphone permissions enabled.

## Suggested First Fixes For A Returning Developer

1. Fix missing `toggle_enabled()`.
2. Fix speech queue separation.
3. Delete or integrate duplicate speech/media modules.
4. Correct README claims.
5. Add basic test harness.
6. Move virtual environments outside the repo.

## How To Add A New Gesture

1. Add the gesture to `GestureType`.
2. Define detection logic in `_recognize_single_hand()`.
3. Add stability behavior if needed.
4. Add handling in `CursorController` or another action module.
5. Add HUD display if needed.
6. Add synthetic landmark tests.

## How To Add A New Voice Command

Current method:

1. Add another branch in `_process_voice_command()`.
2. Call the relevant controller method.
3. Speak a response.

Better future method:

1. Add a command registry.
2. Register phrase patterns and handlers.
3. Unit test each command.
4. Add permission/confirmation policy for risky commands.

## What To Avoid

- Do not add more hard-coded branches without a plan.
- Do not add new desktop automation actions without safety checks.
- Do not claim LLM or face recognition support until implemented.
- Do not rely on virtual environments inside the project directory.
- Do not log sensitive voice commands by default in a production version.
