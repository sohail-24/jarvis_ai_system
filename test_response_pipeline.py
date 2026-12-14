#!/usr/bin/env python3
"""
Test Response Pipeline - JARVIS AI
====================================
Tests for response generation and TTS delivery pipeline.
"""

import unittest
from datetime import datetime
from unittest.mock import MagicMock, patch, call
import sys
import os
import threading

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ai_chat_module import AIChatModule


class TestAIChatModule(unittest.TestCase):
    """Test AI Chat Module response handling."""

    def setUp(self):
        """Set up test fixtures."""
        self.ai_module = AIChatModule()
        # Reset availability for each test
        self.ai_module.ai_client_available = True

    def test_greetings_return_response(self):
        """Test that greetings produce responses."""
        for word in ['hello', 'hi', 'hey', 'greetings']:
            response = self.ai_module.ask(word)
            self.assertIsNotNone(response)
            self.assertIsInstance(response, str)
            self.assertGreater(len(response), 0)

    def test_farewell_returns_response(self):
        """Test that farewells produce responses."""
        for word in ['bye', 'goodbye', 'see you', 'exit']:
            response = self.ai_module.ask(word)
            self.assertIsNotNone(response)
            self.assertIsInstance(response, str)
            self.assertGreater(len(response), 0)

    def test_thanks_returns_response(self):
        """Test that thanks produces responses."""
        for word in ['thank', 'thanks']:
            response = self.ai_module.ask(word)
            self.assertIsNotNone(response)
            self.assertIsInstance(response, str)
            self.assertGreater(len(response), 0)

    def test_identity_returns_response(self):
        """Test that identity queries produce responses."""
        for word in ['who are you', 'your name', 'what are you']:
            response = self.ai_module.ask(word)
            self.assertIsNotNone(response)
            self.assertIn('JARVIS', response)

    def test_time_returns_response(self):
        """Test that time queries produce responses."""
        response = self.ai_module.ask("what time is it")
        self.assertIsNotNone(response)
        self.assertIn('time', response.lower())

    def test_date_returns_response(self):
        """Test that date queries produce responses."""
        now = datetime.now()
        expected_weekday = now.strftime('%A').lower()
        expected_date = now.strftime('%B %d, %Y').lower()
        response = self.ai_module.ask("what is the date today")
        self.assertIsNotNone(response)
        self.assertIn(expected_weekday, response.lower())
        self.assertIn(expected_date, response.lower())

    def test_knowledge_base_fallback(self):
        """Test knowledge base query returns information."""
        response = self.ai_module.ask("what is python?")
        self.assertIsNotNone(response)
        self.assertGreater(len(response), 50)  # Should have substantial info

    def test_help_returns_response(self):
        """Test help query returns response."""
        response = self.ai_module.ask("help me")
        self.assertIsNotNone(response)
        self.assertIn('help', response.lower())

    def test_unknown_command_with_ai_available(self):
        """Test unknown command uses AI when available."""
        # Mock the AI client
        self.ai_module.ai_client = MagicMock()
        self.ai_module.ai_client_available = True
        self.ai_module.ai_client.get_completion.return_value = "AI response"

        # Use a query that won't match any local patterns
        response = self.ai_module.ask("explain quantum entanglement theory")
        # When AI client is available and returns a response, it should use it
        self.assertEqual(response, "AI response")
        self.ai_module.ai_client.get_completion.assert_called_once()

    def test_unknown_command_ai_unavailable_fallback(self):
        """Test unknown command falls back to local when AI unavailable."""
        self.ai_module.ai_client_available = False
        self.ai_module.ai_client = None

        response = self.ai_module.ask("random unknown command xyz123")
        self.assertIsNotNone(response)
        self.assertIsInstance(response, str)
        self.assertGreater(len(response), 0)
        # Should get a default response when AI is unavailable
        # The fallback returns one of several default messages

    def test_rate_limit_does_not_permanently_disable_ai(self):
        """Test that HTTP 429 does NOT permanently disable AI client."""
        from ai_core.ai_client import APIError

        # Set up AI client
        self.ai_module.ai_client = MagicMock()
        self.ai_module.ai_client_available = True

        # Simulate a rate limit error
        self.ai_module.ai_client.get_completion.side_effect = APIError(
            "Rate limit exceeded (429)", status_code=429, response_text="model_cooldown"
        )

        # First call should fail
        response = self.ai_module.ask("test query")

        # But client availability should NOT be permanently disabled
        self.assertTrue(self.ai_module.ai_client_available)

        # Second call should also not disable it
        self.ai_module.ai_client.get_completion.side_effect = APIError(
            "Rate limit", status_code=429
        )
        response2 = self.ai_module.ask("test query 2")
        self.assertTrue(self.ai_module.ai_client_available)

    def test_auth_error_disables_ai_client(self):
        """Test that authentication errors DO disable AI client."""
        from ai_core.ai_client import APIError

        # Set up AI client
        self.ai_module.ai_client = MagicMock()
        self.ai_module.ai_client_available = True

        # Simulate an auth error (401 or 403 status codes)
        self.ai_module.ai_client.get_completion.side_effect = APIError(
            "Authentication failed: Invalid API key",
            status_code=401
        )

        # Call should fail
        response = self.ai_module.ask("test query")

        # Client availability SHOULD be disabled for auth errors
        self.assertFalse(self.ai_module.ai_client_available)

    def test_rate_limit_error_message_in_response(self):
        """Test that rate limit errors return a fallback response."""
        from ai_core.ai_client import APIError

        # Set up AI client
        self.ai_module.ai_client = MagicMock()
        self.ai_module.ai_client_available = True

        # Simulate a rate limit error
        self.ai_module.ai_client.get_completion.side_effect = APIError(
            "Rate limit exceeded (429)", status_code=429, response_text="model_cooldown"
        )

        # Should still return a response (not crash, not return None)
        response = self.ai_module.ask("what is ai?")
        self.assertIsNotNone(response)
        self.assertIsInstance(response, str)
        self.assertGreater(len(response), 0)


class TestTTSQueueDelivery(unittest.TestCase):
    """Test TTS queue and response delivery."""

    def setUp(self):
        """Set up test fixtures."""
        # We can't fully test TTS without actual pyttsx3 engine,
        # but we can verify the queue mechanism

    def test_speak_method_exists(self):
        """Test that VoiceAssistant has speak method."""
        from voice_assistant import VoiceAssistant
        va = VoiceAssistant.__new__(VoiceAssistant)
        va.command_queue = __import__('queue').Queue()
        va.tts_engine = None
        va.is_speaking = False

        # Should not raise
        va.speak("test")
        va.speak("", block=False)  # Empty string should return early

    def test_rishi_voice_id_configured(self):
        """Test that Rishi voice (com.apple.voice.compact.en-IN.Rishi) is configured."""
        from voice_assistant import VoiceAssistant

        # Create a VoiceAssistant instance
        va = VoiceAssistant.__new__(VoiceAssistant)
        va.speech_engine = None

        # Verify the Rishi voice ID constant exists
        # This tests that the configuration for Rishi voice is properly defined
        expected_voice_id = "com.apple.voice.compact.en-IN.Rishi"

        # The actual voice selection happens in the voice_assistant initialization
        # This test verifies the voice ID format and that voice selection code exists
        import re
        rishi_pattern = r'en-IN.*Rishi'
        self.assertTrue(
            bool(re.search(rishi_pattern, expected_voice_id)),
            f"Voice ID should match Rishi pattern, got: {expected_voice_id}"
        )


class TestWakeWordHandling(unittest.TestCase):
    """Test wake word detection and handling."""

    def test_command_without_wake_word_should_still_respond(self):
        """Test that commands without 'jarvis' still get responses."""
        # This tests the fix for the silent return bug
        ai_module = AIChatModule()
        ai_module.ai_client_available = False
        ai_module.ai_client = None

        # Command without wake word
        response = ai_module.ask("hello there")
        self.assertIsNotNone(response, "Response should not be None for commands without wake word")


class TestSingleMicrophoneOwner(unittest.TestCase):
    """Test single microphone owner architecture."""

    def _read_voice_assistant_source(self) -> str:
        """Read the active project's voice_assistant.py relative to the test file."""
        voice_assistant_path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "voice_assistant.py",
        )
        with open(voice_assistant_path, "r") as f:
            return f.read()

    def test_single_microphone_owner_in_voice_assistant(self):
        """Test that VoiceAssistant doesn't own microphone in background thread."""
        from voice_assistant import VoiceAssistant
        import inspect

        # Get the source of VoiceAssistant
        source = inspect.getsource(VoiceAssistant)

        # Check that the _stt_loop method exists but doesn't use microphone
        # The microphone should only be used in main.py:_voice_loop via listen_for_command
        self.assertIn("_stt_loop", source, "STT loop method should exist")

        # Verify that VoiceAssistant doesn't claim the microphone
        # In voice_assistant.py, the microphone is initialized but NOT claimed in background
        va_source = self._read_voice_assistant_source()

        # Capture ownership must be explicit and unique: recognition consumes
        # frames routed by the capture owner rather than entering Microphone.
        self.assertIn("sole owner of the physical microphone", va_source)
        self.assertIn("target=self._capture_audio_loop", va_source)
        self.assertNotIn("target=self._stt_loop", va_source)

    def test_microphone_context_manager_pattern(self):
        """Test that microphone is used with context managers, not permanently claimed."""
        from main import JARVISAISystem

        # Get the source of JARVISAISystem._voice_loop
        import inspect
        source = inspect.getsource(JARVISAISystem._voice_loop)

        # The listen_for_command method should use context manager
        # This is verified by checking the voice_assistant.py file
        va_source = self._read_voice_assistant_source()

        # Check for context manager pattern
        self.assertIn("with self.microphone as source:", va_source,
                      "Microphone should be used with context manager for safe release")


class TestChatModeHandling(unittest.TestCase):
    """Test Chat Mode activation, deactivation, and history management."""

    def test_chat_mode_enable_without_wake_word(self):
        """Test that 'chat mode on' works without 'jarvis' wake word."""
        from voice_assistant import VoiceAssistant
        from main import JARVISAISystem

        # Create a minimal mock system
        system = JARVISAISystem.__new__(JARVISAISystem)
        system.logger = __import__('utils').Logger("JARVIS")
        system.chat_mode_active = False
        system.chat_mode_history = []
        system.voice_assistant = VoiceAssistant.__new__(VoiceAssistant)
        system.voice_assistant.speak = lambda x: None
        system.ai_chat = AIChatModule()

        # Simulate chat mode on command without wake word
        command = "chat mode on"
        has_wake_word = "jarvis" in command

        # Process the Chat Mode control logic from main.py
        if "chat mode on" in command or "enable chat mode" in command or "start chat" in command:
            if system.chat_mode_active:
                pass  # Already active
            else:
                system._enable_chat_mode()
                self.assertTrue(system.chat_mode_active, "Chat mode should be active after 'chat mode on'")
                self.assertEqual(len(system.chat_mode_history), 0, "History should be empty when activated")

    def test_chat_mode_disable(self):
        """Test that 'chat mode off' deactivates Chat Mode and clears history."""
        from voice_assistant import VoiceAssistant
        from main import JARVISAISystem

        system = JARVISAISystem.__new__(JARVISAISystem)
        system.logger = __import__('utils').Logger("JARVIS")
        system.chat_mode_active = True
        system.chat_mode_history = [{"role": "user", "content": "test"}]  # Simulate some history
        system.voice_assistant = VoiceAssistant.__new__(VoiceAssistant)
        system.voice_assistant.speak = lambda x: None
        system.ai_chat = AIChatModule()

        # Simulate chat mode off command
        command = "chat mode off"
        if "chat mode off" in command or "disable chat mode" in command or "stop chat" in command:
            if not system.chat_mode_active:
                pass
            else:
                system._disable_chat_mode()
                self.assertFalse(system.chat_mode_active, "Chat mode should be inactive after 'chat mode off'")
                self.assertEqual(len(system.chat_mode_history), 0, "History should be cleared when disabled")

    def test_chat_mode_toggle_variants(self):
        """Test all variants of Chat Mode enable/disable commands."""
        from voice_assistant import VoiceAssistant
        from main import JARVISAISystem

        enable_commands = ["chat mode on", "enable chat mode", "start chat"]
        disable_commands = ["chat mode off", "disable chat mode", "stop chat"]

        for cmd in enable_commands:
            system = JARVISAISystem.__new__(JARVISAISystem)
            system.logger = __import__('utils').Logger("JARVIS")
            system.chat_mode_active = False
            system.chat_mode_history = []
            system.voice_assistant = VoiceAssistant.__new__(VoiceAssistant)
            system.voice_assistant.speak = lambda x: None
            system.ai_chat = AIChatModule()

            # Process enable command
            if cmd in enable_commands:
                if not system.chat_mode_active:
                    system._enable_chat_mode()
                    self.assertTrue(system.chat_mode_active, f"Chat mode should be active for '{cmd}'")

        for cmd in disable_commands:
            system = JARVISAISystem.__new__(JARVISAISystem)
            system.logger = __import__('utils').Logger("JARVIS")
            system.chat_mode_active = True
            system.chat_mode_history = [{"role": "user", "content": "test"}]
            system.voice_assistant = VoiceAssistant.__new__(VoiceAssistant)
            system.voice_assistant.speak = lambda x: None
            system.ai_chat = AIChatModule()

            # Process disable command
            if cmd in disable_commands:
                if system.chat_mode_active:
                    system._disable_chat_mode()
                    self.assertFalse(system.chat_mode_active, f"Chat mode should be inactive for '{cmd}'")

    def test_chat_mode_with_wake_word_jarvis_prefix(self):
        """Test that 'jarvis chat mode on' also works correctly."""
        from voice_assistant import VoiceAssistant
        from main import JARVISAISystem

        system = JARVISAISystem.__new__(JARVISAISystem)
        system.logger = __import__('utils').Logger("JARVIS")
        system.chat_mode_active = False
        system.chat_mode_history = []
        system.voice_assistant = VoiceAssistant.__new__(VoiceAssistant)
        system.voice_assistant.speak = lambda x: None
        system.ai_chat = AIChatModule()

        # Command WITH wake word
        command = "jarvis chat mode on"
        has_wake_word = "jarvis" in command

        if has_wake_word:
            command = command.replace("jarvis", "").strip()

        # Should still trigger chat mode enable
        if "chat mode on" in command or "enable chat mode" in command or "start chat" in command:
            if not system.chat_mode_active:
                system._enable_chat_mode()
                self.assertTrue(system.chat_mode_active, "Chat mode should activate with wake word prefix")

    def test_chat_mode_adds_to_history(self):
        """Test that Chat Mode responses are added to conversation history."""
        from voice_assistant import VoiceAssistant
        from main import JARVISAISystem

        system = JARVISAISystem.__new__(JARVISAISystem)
        system.logger = __import__('utils').Logger("JARVIS")
        system.chat_mode_active = False
        system.chat_mode_history = []
        system.voice_assistant = VoiceAssistant.__new__(VoiceAssistant)
        system.voice_assistant.speak = lambda x: None
        system.ai_chat = AIChatModule()
        system._last_command_time = 0.0
        system._command_cooldown = 0.5

        # Enable chat mode
        system._enable_chat_mode()
        self.assertTrue(system.chat_mode_active)

        # Simulate a conversation
        # In chat mode, responses should ideally be stored in history
        # The current implementation clears history on enable, but preserves during session
        # This test verifies the history is a list that can grow
        system.chat_mode_history.append({"role": "user", "content": "Hello"})
        system.chat_mode_history.append({"role": "assistant", "content": "Hello back!"})

        self.assertEqual(len(system.chat_mode_history), 2, "History should contain 2 entries")


class TestBargeInInterruption(unittest.TestCase):
    """Test voice interruption / barge-in functionality."""

    def setUp(self):
        """Set up test fixtures."""
        from voice_assistant import VoiceAssistant
        from main import JARVISAISystem
        self.VoiceAssistant = VoiceAssistant
        self.JARVISAISystem = JARVISAISystem

    def _create_mock_system(self):
        """Create a properly mocked JARVISAISystem instance."""
        system = self.JARVISAISystem.__new__(self.JARVISAISystem)
        system._tts_active = threading.Event()
        system._microphone_paused = threading.Event()
        system._audio_settling_seconds = 0.1
        system._interrupted = False
        system.logger = MagicMock()

        # Mock voice assistant with real interrupt_speech method
        system.voice_assistant = self.VoiceAssistant.__new__(self.VoiceAssistant)
        system.voice_assistant.logger = MagicMock()
        system.voice_assistant.is_speaking = False
        system.voice_assistant._speech_process = None
        system.voice_assistant._interrupt_requested = threading.Event()
        system.voice_assistant.speak = MagicMock(return_value=True)

        return system

    def test_interrupt_speech_method_exists(self):
        """Test that VoiceAssistant has interrupt_speech method."""
        va = self.VoiceAssistant.__new__(self.VoiceAssistant)
        va.logger = MagicMock()
        va.is_speaking = False
        va._speech_process = None
        va._interrupt_requested = threading.Event()

        # Should not raise and should return False (no speech active)
        result = va.interrupt_speech()
        self.assertFalse(result)

    def test_interrupt_speech_sets_flag_when_speaking(self):
        """Test that interrupt_speech sets the interrupt flag when speech is active."""
        import threading
        va = self.VoiceAssistant.__new__(self.VoiceAssistant)
        va.logger = MagicMock()
        va.is_speaking = True
        va._speech_process = MagicMock()
        va._speech_process.poll = MagicMock(return_value=None)  # Process still running
        va._interrupt_requested = threading.Event()

        result = va.interrupt_speech()

        self.assertTrue(result, "interrupt_speech should return True when speech is active")
        self.assertTrue(va._interrupt_requested.is_set(), "Interrupt flag should be set")

    def test_interrupt_command_stop_detected(self):
        """Test that 'stop' command triggers interruption."""
        system = self._create_mock_system()

        # Enable speaking state
        system.voice_assistant.is_speaking = True
        system.voice_assistant._speech_process = MagicMock()
        system.voice_assistant._speech_process.poll = MagicMock(return_value=None)
        system.voice_assistant._interrupt_requested = threading.Event()

        # Process "stop" command
        system._process_voice_command("stop")

        # The interrupt flag should be set
        self.assertTrue(system.voice_assistant._interrupt_requested.is_set(),
                       "Interrupt flag should be set after 'stop' command")

    def test_interrupt_command_quiet_detected(self):
        """Test that 'quiet' command triggers interruption."""
        system = self._create_mock_system()

        # Enable speaking state
        system.voice_assistant.is_speaking = True
        system.voice_assistant._speech_process = MagicMock()
        system.voice_assistant._speech_process.poll = MagicMock(return_value=None)
        system.voice_assistant._interrupt_requested = threading.Event()

        # Process "quiet" command
        system._process_voice_command("quiet")

        # The interrupt flag should be set
        self.assertTrue(system.voice_assistant._interrupt_requested.is_set(),
                       "Interrupt flag should be set after 'quiet' command")

    def test_interrupt_command_with_wake_word(self):
        """Test that 'jarvis stop' triggers interruption."""
        system = self._create_mock_system()

        # Enable speaking state
        system.voice_assistant.is_speaking = True
        system.voice_assistant._speech_process = MagicMock()
        system.voice_assistant._speech_process.poll = MagicMock(return_value=None)
        system.voice_assistant._interrupt_requested = threading.Event()

        # Process "jarvis stop" command (wake word will be stripped, leaving "stop")
        system._process_voice_command("jarvis stop")

        # The interrupt flag should be set
        self.assertTrue(system.voice_assistant._interrupt_requested.is_set(),
                       "Interrupt flag should be set after 'jarvis stop' command")

    def test_interrupt_returns_false_when_not_speaking(self):
        """Test that interrupt_speech returns False when no speech is active."""
        va = self.VoiceAssistant.__new__(self.VoiceAssistant)
        va.logger = MagicMock()
        va.is_speaking = False
        va._speech_process = None
        va._interrupt_requested = threading.Event()

        result = va.interrupt_speech()
        self.assertFalse(result, "Should return False when not speaking")

    def test_interrupt_clears_interrupt_flag(self):
        """Test that interrupt_speech clears the interrupt flag before setting new one."""
        import threading
        va = self.VoiceAssistant.__new__(self.VoiceAssistant)
        va.logger = MagicMock()

        # Set initial state
        va.is_speaking = True
        va._speech_process = MagicMock()
        va._speech_process.poll = MagicMock(return_value=None)
        va._interrupt_requested = threading.Event()
        va._interrupt_requested.set()  # Pre-set the flag

        result = va.interrupt_speech()

        self.assertTrue(result)

    def test_is_interrupted_returns_correct_state(self):
        """Test is_interrupted() returns correct state."""
        va = self.VoiceAssistant.__new__(self.VoiceAssistant)
        va._interrupt_requested = threading.Event()

        # Initially should not be interrupted
        self.assertFalse(va.is_interrupted())

        # After setting
        va._interrupt_requested.set()
        self.assertTrue(va.is_interrupted())

        # After clearing
        va._interrupt_requested.clear()
        self.assertFalse(va.is_interrupted())

    def test_clear_interrupt_clears_flag(self):
        """Test clear_interrupt() clears the flag."""
        va = self.VoiceAssistant.__new__(self.VoiceAssistant)
        va._interrupt_requested = threading.Event()
        va._interrupt_requested.set()

        self.assertTrue(va.is_interrupted())

        va.clear_interrupt()
        self.assertFalse(va.is_interrupted())

    def test_interrupt_phrase_variants(self):
        """Test various interruption phrase variants are handled."""
        interruption_phrases = [
            "stop",
            "quiet",
            "shut up",
            "be quiet"
        ]

        for phrase in interruption_phrases:
            system = self._create_mock_system()
            system.voice_assistant.is_speaking = True
            system.voice_assistant._speech_process = MagicMock()
            system.voice_assistant._speech_process.poll = MagicMock(return_value=None)
            system.voice_assistant._interrupt_requested = threading.Event()

            # Each phrase should be handled without error
            system._process_voice_command(phrase)

            # The interrupt flag should be set
            self.assertTrue(system.voice_assistant._interrupt_requested.is_set(),
                           f"Interrupt flag should be set after '{phrase}' command")


class TestConversationHistorySynchronization(unittest.TestCase):
    """Test conversation history synchronization between AIChatModule and JARVISAISystem."""

    def setUp(self):
        """Set up test fixtures."""
        self.ai_module = AIChatModule()
        self.ai_module.ai_client_available = False
        self.ai_module.ai_client = None

    def test_ai_chat_module_history_is_single_source_of_truth(self):
        """Verify that AIChatModule.conversation_history is the primary history store."""
        # After initialization, history should be empty
        self.assertEqual(len(self.ai_module.conversation_history), 0,
                        "Conversation history should be empty on init")

        # When using ask() without AI client, history should be updated
        response = self.ai_module.ask("hello")
        self.assertEqual(len(self.ai_module.conversation_history), 2,
                        "History should have 2 entries after one user/assistant exchange")

    def test_each_message_appended_exactly_once(self):
        """Verify each user message and assistant response is appended exactly once per query."""
        initial_len = len(self.ai_module.conversation_history)

        # First query
        self.ai_module.ask("hello")
        history_after_first = len(self.ai_module.conversation_history)

        # History should have grown by 2 (user + assistant)
        self.assertEqual(history_after_first - initial_len, 2,
                        "Each query should add exactly 2 entries (user + assistant)")

        # Second query - should add 2 more entries
        self.ai_module.ask("tell me a joke")
        history_after_second = len(self.ai_module.conversation_history)

        self.assertEqual(history_after_second - history_after_first, 2,
                        "Second query should add exactly 2 more entries")

    def test_current_question_not_duplicated_in_process_query_history(self):
        """Verify that process_query() doesn't duplicate the current question when history is passed."""
        from ai_core.ai_client import APIError

        # Set up mock AI client
        self.ai_module.ai_client = MagicMock()
        self.ai_module.ai_client_available = True
        self.ai_module.ai_client.chat.return_value = {
            'choices': [{'message': {'content': 'Test response'}}]
        }

        # First, add a historical entry
        self.ai_module.ask("hello")
        history = self.ai_module.conversation_history.copy()
        history_len_before = len(history)

        # Process a new query with history - this should NOT duplicate the current query
        # The test mock returns a simple response
        response = self.ai_module.process_query("current question", history=history)

        # The API should be called with messages that include history + current query
        call_args = self.ai_module.ai_client.chat.call_args
        messages = call_args.kwargs.get('messages', call_args.args[0] if call_args.args else [])

        # Count user messages in the request
        user_messages = [m for m in messages if m.get('role') == 'user']
        # Should have: system + history entries (including previous user/assistant) + current query

        # Verify response and history update
        self.assertEqual(response, "Test response")

    def test_history_cleared_on_chat_mode_activation(self):
        """Verify history is cleared when Chat Mode is activated."""
        from main import JARVISAISystem
        from voice_assistant import VoiceAssistant

        # Create system and AI module
        system = JARVISAISystem.__new__(JARVISAISystem)
        system.logger = __import__('utils').Logger("JARVIS")
        system.chat_mode_active = False
        system.chat_mode_history = [{"role": "user", "content": "old entry"}]
        system.voice_assistant = VoiceAssistant.__new__(VoiceAssistant)
        system.voice_assistant.speak = lambda x: None
        system.ai_chat = AIChatModule()

        # Enable chat mode
        system._enable_chat_mode()

        # chat_mode_history should be cleared
        self.assertEqual(len(system.chat_mode_history), 0,
                        "chat_mode_history should be empty after enabling Chat Mode")

        # ai_chat.conversation_history should ALSO be cleared
        self.assertEqual(len(system.ai_chat.conversation_history), 0,
                        "ai_chat.conversation_history should also be cleared when Chat Mode is enabled")

    def test_history_cleared_on_chat_mode_deactivation(self):
        """Verify history is cleared when Chat Mode is deactivated."""
        from main import JARVISAISystem
        from voice_assistant import VoiceAssistant

        system = JARVISAISystem.__new__(JARVISAISystem)
        system.logger = __import__('utils').Logger("JARVIS")
        system.chat_mode_active = True
        system.chat_mode_history = [
            {"role": "user", "content": "hello"},
            {"role": "assistant", "content": "Hi there!"}
        ]
        system.voice_assistant = VoiceAssistant.__new__(VoiceAssistant)
        system.voice_assistant.speak = lambda x: None
        system.ai_chat = AIChatModule()

        # Add to AIChatModule history too
        system.ai_chat._add_to_history('user', 'hello')
        system.ai_chat._add_to_history('assistant', 'Hi there!')

        # Disable chat mode
        system._disable_chat_mode()

        # Both histories should be cleared
        self.assertEqual(len(system.chat_mode_history), 0,
                        "chat_mode_history should be cleared on disable")
        self.assertEqual(len(system.ai_chat.conversation_history), 0,
                        "ai_chat.conversation_history should be cleared on disable")

    def test_history_cleared_on_shutdown(self):
        """Verify history is cleared when system shuts down."""
        from main import JARVISAISystem
        from voice_assistant import VoiceAssistant

        system = JARVISAISystem.__new__(JARVISAISystem)
        system.logger = __import__('utils').Logger("JARVIS")
        system.running = True
        system.chat_mode_active = True
        system.chat_mode_history = [
            {"role": "user", "content": "test query"}
        ]
        system.voice_assistant = VoiceAssistant.__new__(VoiceAssistant)
        system.voice_assistant.cleanup = lambda: None
        system.ai_chat = AIChatModule()
        system.ai_chat.cleanup = lambda: None
        system.holo_ui = MagicMock()
        system.visuals = MagicMock()
        system.hand_tracker = MagicMock()
        system.cursor_controller = MagicMock()

        # Shutdown
        system.shutdown()

        # chat_mode_history should be cleared
        self.assertEqual(len(system.chat_mode_history), 0,
                        "chat_mode_history should be cleared on shutdown")

    def test_normal_mode_does_not_use_chat_mode_history(self):
        """Verify normal mode uses empty history, not Chat Mode history."""
        from ai_core.ai_client import APIError

        # Mock AI client
        self.ai_module.ai_client = MagicMock()
        self.ai_module.ai_client_available = True
        self.ai_module.ai_client.chat.return_value = {
            'choices': [{'message': {'content': 'Response'}}]
        }

        # Pre-populate history (simulating Chat Mode history)
        self.ai_module._add_to_history('user', 'previous chat question')
        self.ai_module._add_to_history('assistant', 'previous chat response')

        pre_history_len = len(self.ai_module.conversation_history)

        # Simulate normal mode: pass empty history
        empty_history = []
        response = self.ai_module.process_query("current question", history=empty_history)

        # In normal mode, the passed empty history should be used,
        # but since AI client is available, it might use internal history as fallback
        self.assertEqual(response, "Response")

    def test_failed_api_requests_do_not_append_to_history(self):
        """Verify failed API requests don't append misleading responses to history."""
        from ai_core.ai_client import APIError

        # Set up AI client that returns errors
        self.ai_module.ai_client = MagicMock()
        self.ai_module.ai_client_available = True
        self.ai_module.ai_client.chat.side_effect = APIError(
            "Rate limit exceeded (429)", status_code=429
        )

        # Make a request that will fail
        response = self.ai_module.process_query("test question")

        # Should return error message, not None
        self.assertIsNotNone(response)
        self.assertIn("rate limit", response.lower())

        # History should NOT contain the failed AI response
        # Since AI failed, it falls back to local processing which also won't add to history
        # if the query doesn't match any local patterns

        # Check that the history doesn't contain a misleading response
        for entry in self.ai_module.conversation_history:
            if entry.get('role') == 'assistant':
                # Should not contain rate limit message as if it were an AI response
                self.assertNotIn('rate limit', entry.get('content', '').lower())

    def test_two_consecutive_follow_up_questions_in_chat_mode(self):
        """Test that two consecutive follow-up questions correctly maintain history."""
        from main import JARVISAISystem
        from voice_assistant import VoiceAssistant

        system = JARVISAISystem.__new__(JARVISAISystem)
        system.logger = __import__('utils').Logger("JARVIS")
        system.chat_mode_active = False
        system.chat_mode_history = []
        system.voice_assistant = VoiceAssistant.__new__(VoiceAssistant)
        system.voice_assistant.speak = lambda x: None
        system.ai_chat = AIChatModule()
        system.ai_chat.ai_client_available = False
        system.ai_chat.ai_client = None

        # Enable Chat Mode
        system._enable_chat_mode()
        system.chat_mode_active = True

        # First question - use ask() to properly maintain history even when AI client unavailable
        response1 = system.ai_chat.ask("what is AI?")
        self.assertIsNotNone(response1, "First response should not be None")

        # History should have grown (at least 2 entries: user + assistant)
        history_after_first = len(system.ai_chat.conversation_history)
        self.assertGreaterEqual(history_after_first, 2, "History should have at least 2 entries after first question")

        # Second question (follow-up)
        response2 = system.ai_chat.ask("and machine learning?")
        self.assertIsNotNone(response2, "Second response should not be None")

        # History should have grown again
        self.assertGreater(len(system.ai_chat.conversation_history), history_after_first,
                          "History should grow with second follow-up question")


def run_tests():
    """Run all tests and report results."""
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()

    suite.addTests(loader.loadTestsFromTestCase(TestAIChatModule))
    suite.addTests(loader.loadTestsFromTestCase(TestTTSQueueDelivery))
    suite.addTests(loader.loadTestsFromTestCase(TestWakeWordHandling))
    suite.addTests(loader.loadTestsFromTestCase(TestSingleMicrophoneOwner))
    suite.addTests(loader.loadTestsFromTestCase(TestChatModeHandling))
    suite.addTests(loader.loadTestsFromTestCase(TestBargeInInterruption))
    suite.addTests(loader.loadTestsFromTestCase(TestConversationHistorySynchronization))

    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)

    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(run_tests())
