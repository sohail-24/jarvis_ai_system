# Code Walkthrough

Project: Jarvis AI System
Location: `/Users/sohal/Downloads/jarvis_ai_system`

Inspection basis: first-party Python files, README, requirements, `.gitignore`, repository metadata, logs, cache/runtime folders, screenshots folder, and virtual-environment metadata/package folders present in the project directory. Third-party packages inside virtual environments were treated as installed dependencies, not project-authored source.


## Walkthrough Order

Recommended reading order:

1. `main.py`
2. `utils.py`
3. `hand_tracking.py`
4. `gesture_recognition.py`
5. `cursor_controller.py`
6. `voice_assistant.py`
7. `system_controller.py`
8. `ai_chat_module.py`
9. `ui_holographic_overlay.py`
10. `jarvis_visuals.py`
11. `speech_recognition_engine.py`
12. `media_controller.py`

## `main.py`

`JARVISAISystem` is the central class.

Important methods:

- `__init__()`: creates logger/config/performance monitor, initializes modules, registers signal handlers.
- `_init_modules()`: constructs all runtime components.
- `start()`: sets the app running, speaks a welcome message, starts background threads, and enters the camera loop.
- `_voice_loop()`: repeatedly calls `voice_assistant.listen_for_command()` and passes recognized commands to `_process_voice_command()`.
- `_gesture_loop()`: currently only sleeps; actual gesture processing is in `_main_loop()`.
- `_main_loop()`: camera capture, hand tracking, gesture recognition, cursor update, HUD rendering, visual effects, keyboard shortcuts.
- `_process_voice_command()`: hard-coded command router.
- `shutdown()`: stops runtime state and cleans up selected modules.

Relationship:

`main.py` owns all component instances and calls them directly.

## `utils.py`

Provides shared support classes and functions.

Classes:

- `Logger`: console and file logging.
- `Config`: default configuration plus optional `config.json` load/save.
- `PerformanceMonitor`: frame timing and FPS.
- `GestureBuffer`: majority-vote gesture smoothing helper; not used in main runtime.
- `CooldownTimer`: simple cooldown timer.
- `ColorPalette`: BGR colors for OpenCV drawing.

Functions:

- `map_value`, `clamp`, `smooth_value`
- `calculate_distance`, `calculate_angle`
- `create_directory`, `get_timestamp`, `format_time`
- `hex_to_bgr`, `interpolate_color`

## `hand_tracking.py`

Core class: `HandTracker`.

Data class:

- `HandLandmarks`: stores landmark list, handedness, and confidence.

Important methods:

- `process_frame(frame)`: resizes frame, converts BGR to RGB, runs MediaPipe Hands, builds `hand_data` dictionary.
- `_calculate_bounding_box(...)`: calculates bounding rectangle from normalized landmarks.
- `_detect_finger_states(...)`: detects thumb/index/middle/ring/pinky extension.
- `get_finger_tip(...)`: returns normalized fingertip position.
- `get_palm_center(...)`: midpoint between wrist and middle MCP.
- `get_hand_size(...)`: approximate wrist-to-middle-tip distance.
- `is_finger_extended(...)`: convenience wrapper around finger state detection.
- `draw_landmarks(...)`: draws important fingertips.
- `get_distance_between_landmarks(...)`: computes normalized Euclidean distance.
- `cleanup()`: closes MediaPipe Hands.

Known bug:

The direct-run self-test references undefined `self` and `landmarks` names.

## `gesture_recognition.py`

Core classes:

- `GestureType`: enum of supported gestures.
- `Gesture`: dataclass containing type, confidence, hand index, position, and data.
- `GestureRecognizer`: gesture classifier.

Important methods:

- `recognize(hand_data)`: handles no-hand state, classifies each hand, applies stability filter.
- `_vision_pro_filter(gestures)`: emits stable gesture after repeated frames.
- `_recognize_single_hand(...)`: maps finger states to gesture types.
- `_detect_thumb_orientation(...)`: compares thumb tip y-coordinate to wrist.
- `get_gesture_name(...)`: display helper.

## `cursor_controller.py`

Core class: `CursorController`.

Important methods:

- `update(gestures, hand_data)`: exits if disabled, processes gestures, updates cursor position.
- `_process_gesture(gesture)`: handles activation, deactivation, click, and scroll.
- `_update_cursor_position(gestures)`: maps normalized index finger position to screen coordinates with smoothing.
- `_handle_scroll(hand_y)`: older scroll helper, currently not called by main path.
- `get_cursor_position()`: returns integer cursor position.
- `cleanup()`: releases mouse if clicking.

Known missing method:

`main.py` expects `toggle_enabled()`, but `CursorController` does not define it.

## `voice_assistant.py`

Core class: `VoiceAssistant`.

Important methods:

- `_init_tts()`: initializes pyttsx3 and selects voice.
- `_init_stt()`: initializes SpeechRecognition microphone and recognizer.
- `_start_threads()`: starts TTS and STT daemon threads.
- `_tts_loop()`: consumes `command_queue` and speaks text.
- `_stt_loop()`: listens continuously and puts wake-word-stripped commands into `command_queue`.
- `speak(text, block=False)`: speaks text immediately or queues it.
- `listen_for_command(timeout=None)`: blocking one-shot recognition.
- `listen_for_wake_word()`: helper that checks whether command contains wake word.
- `toggle_listening()`: toggles `enabled`.
- `stop_speaking()`: stops pyttsx3.
- `set_voice_rate()`, `set_voice_volume()`, `get_available_voices()`.
- `cleanup()`: stops TTS and clears queue.

Design issue:

One queue is used for both TTS and recognized commands. A production design should separate them.

## `system_controller.py`

Core class: `SystemController`.

Important methods:

- `_init_volume_control()`: prepares Windows/macOS/Linux audio control.
- `_get_app_paths()`: returns platform-specific app paths.
- `open_application()`, `close_application()`, `open_browser()`.
- `take_screenshot()`.
- `volume_up()`, `volume_down()`, `volume_mute()`.
- `media_play()`, `media_pause()`, `media_stop()`, `media_next()`, `media_previous()`.
- `switch_window()`, `minimize_window()`, `maximize_window()`.
- `shutdown_system()`, `restart_system()`.
- `get_system_info()`.

## `ai_chat_module.py`

Core class: `AIChatModule`.

Important methods:

- `_init_knowledge_base()`: hard-coded technology explanations.
- `_init_jokes()`, `_init_fun_facts()`.
- `ask(query)`: main entry point.
- `_process_query(query)`: rules for response selection.
- `tell_joke()`, `tell_fun_fact()`, `get_weather()`.
- `search_knowledge()`, `add_knowledge()`.
- `_add_to_history()`, `get_conversation_history()`, `clear_history()`.
- `set_external_ai()`: placeholder only.

## `ui_holographic_overlay.py`

Core classes:

- `UIElement`: dataclass for UI geometry and color.
- `HolographicUI`: HUD renderer.

Important methods:

- `create_overlay(...)`: orchestrates all HUD drawing.
- `_draw_hud_frame()`, `_draw_corner_elements()`, `_draw_jarvis_logo()`.
- `_draw_system_status()`, `_draw_status_panel()`, `_draw_gesture_panel()`.
- `_draw_panel()`, `_draw_scanning_effect()`, `_draw_fps()`.
- `_draw_listening_indicator()`, `_draw_hand_indicators()`.
- `toggle_hud()`, `set_colors()`.

## `jarvis_visuals.py`

Core class: `JarvisVisuals`.

Important methods:

- `apply_effects(frame, hand_data)`: top-level visual effect pipeline.
- `_draw_animated_rings()`.
- `_update_and_draw_particles()`.
- `_spawn_particle()`.
- `_draw_finger_trails()`.
- `_draw_hand_glow()`.
- `_draw_neon_glow()`.
- `_draw_energy_burst()`.
- `_draw_holographic_grid()`.
- `toggle_effect()`, `clear_trails()`.

## `speech_recognition_engine.py`

Core class: `SpeechRecognitionEngine`.

This is a more structured speech engine than `VoiceAssistant`, but it is not used by `main.py`.

Important methods:

- `start()`, `stop()`.
- `_listen_loop()`, `_process_loop()`.
- `_recognize_audio()`.
- `_extract_command()`.
- `listen_for_command()`.
- `get_next_command()`.
- `reset_wake_word()`.
- `set_energy_threshold()`.
- `calibrate_noise()`.
- `get_audio_level()` placeholder.

## `media_controller.py`

Core class: `MediaController`.

This is not wired into `main.py`. `SystemController` currently handles media in the main voice command path.

Important methods:

- `play()`, `pause()`, `stop()`.
- `next_track()`, `previous_track()`.
- `volume_up()`, `volume_down()`, `mute()`, `set_volume()`, `get_volume()`.
- `fast_forward()`, `rewind()`.
- `get_media_info()` placeholder.
- `launch_media_player()`.
