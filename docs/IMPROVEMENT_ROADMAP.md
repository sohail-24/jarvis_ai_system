# Improvement Roadmap

Project: Jarvis AI System
Location: `/Users/sohal/Downloads/jarvis_ai_system`

Inspection basis: first-party Python files, README, requirements, `.gitignore`, repository metadata, logs, cache/runtime folders, screenshots folder, and virtual-environment metadata/package folders present in the project directory. Third-party packages inside virtual environments were treated as installed dependencies, not project-authored source.


## Short-Term Improvements

1. Add `CursorController.toggle_enabled()` or remove the `g` shortcut.
2. Fix `hand_tracking.py` direct-run self-test.
3. Separate TTS queue from recognized-command queue in `VoiceAssistant`.
4. Stop duplicate microphone listening by choosing one speech pipeline.
5. Remove or wire in orphan modules: `speech_recognition_engine.py` and `media_controller.py`.
6. Update README to match implemented features.
7. Add `config.example.json`.
8. Remove terminal gesture spam from `main.py` or gate it behind debug logging.
9. Add basic smoke tests for AST/imports and utility functions.
10. Move virtual environments outside the project directory.

## Medium-Term Improvements

1. Create a package structure:

```text
jarvis/
├── core/
├── speech/
├── vision/
├── gestures/
├── automation/
├── ui/
└── config/
```

2. Add a command registry instead of hard-coded `elif` chains.
3. Add typed command objects and action results.
4. Add mock adapters for camera, microphone, TTS, and PyAutoGUI.
5. Add tests for gesture recognition from synthetic landmarks.
6. Add platform-specific window-management implementations.
7. Add config validation and defaults.
8. Add log rotation.
9. Add UI state for current mode, errors, and permissions.
10. Add confidence thresholds and user-tunable gesture sensitivity.

## Long-Term Improvements

1. Add real LLM integration through a provider abstraction.
2. Add offline STT support if required.
3. Add optional wake-word engine instead of substring matching.
4. Add face recognition only if it is a real product requirement.
5. Add skill/plugin architecture for commands.
6. Add secure confirmation flow for risky actions.
7. Build a packaged desktop app.
8. Add onboarding for camera, microphone, and accessibility permissions.
9. Add telemetry/monitoring with privacy controls.
10. Add multi-modal context memory.

## Production Improvements

- Package as a signed desktop app.
- Provide installer/uninstaller.
- Add health checks for camera/microphone/speech service.
- Add crash reporting or local error logs with rotation.
- Add versioned configuration.
- Add dependency lockfile.
- Add CI with lint, tests, and packaging.

## Security Improvements

- Add command allowlist and risk classification.
- Confirm shutdown/restart/close-app actions.
- Avoid executing arbitrary app names from free-form speech.
- Add secrets management for future APIs.
- Avoid logging sensitive recognized speech by default.
- Add local-only/offline mode option.

## Performance Improvements

- Dynamically lower frame resolution under load.
- Make visual effects togglable by performance profile.
- Cache geometry calculations where useful.
- Avoid heavy drawing when hands are not detected.
- Use frame skipping or separate processing queues if needed.
- Measure per-module frame time, not only total FPS.

## Scalability Improvements

- Event bus or message queue between modules.
- Separate input adapters from command handlers.
- Clear lifecycle methods: `start`, `stop`, `pause`, `resume`.
- Plugin registry for new skills and gestures.
- State machine for modes: idle, listening, cursor active, command executing.

## Testing Improvements

- Unit tests for utility functions.
- Unit tests for AI chat rules.
- Unit tests for command parser/registry.
- Synthetic landmark tests for gestures.
- Mocked PyAutoGUI tests for cursor/system actions.
- Smoke test for module import and startup without hardware.
- Manual hardware test checklist.

## Logging And Monitoring

- Use named loggers consistently.
- Write logs relative to project/app data directory.
- Add rotating file handler.
- Add command execution audit log.
- Add structured fields: component, event, result, duration.
- Track FPS, recognition latency, and command success/failure.

## AI Improvements

- Add provider interface: local rule-based, OpenAI, Gemini, Ollama, etc.
- Add prompt templates and tool schemas.
- Add safe tool execution policy.
- Add retrieval only if documents/data are added.
- Add conversation memory storage with privacy controls.
- Add fallback responses when provider fails.
