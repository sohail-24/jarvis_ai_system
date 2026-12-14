import json
import re
from ai_core.ai_client import AIChatClient

def safe_print_response(raw_response, max_length=2000):
    """
    Safely print API response without exposing sensitive data.
    Removes/redacts API keys, tokens, and other secrets.
    """
    # Convert to JSON string
    response_str = json.dumps(raw_response, indent=2, default=str)

    # Pattern to match API keys, tokens, secrets, passwords in various formats
    # Matches: "key": "...", "api_key": "...", "token": "...", "secret": "..."
    sensitive_patterns = [
        r'"(api[_-]?key|token|secret|password|auth)":\s*"[^"]*"',
    ]

    for pattern in sensitive_patterns:
        response_str = re.sub(pattern, r'"\1": "[REDACTED]"', response_str, flags=re.IGNORECASE)

    # Truncate for display
    if len(response_str) > max_length:
        return response_str[:max_length] + "\n... (truncated)"
    return response_str

def main():
    print("=" * 50)
    print("JARVIS AI BRAIN - FIRST CHAT TEST")
    print("=" * 50)

    client = AIChatClient()

    try:
        # Use higher token limit to allow complete response
        # and capture raw response for debugging
        messages = [
            {"role": "system", "content": "You are Jarvis, a helpful personal AI assistant."},
            {"role": "user", "content": "Hello Jarvis! Introduce yourself as my personal AI assistant."}
        ]

        raw_response = client.chat(
            messages=messages,
            max_tokens=1000,  # Increased token limit for full response
            temperature=0.7
        )

        print("\n--- RAW API RESPONSE (safely formatted) ---")
        safe_response = safe_print_response(raw_response)
        print(safe_response)

        print("\n--- ASSISTANT MESSAGE EXTRACTION ---")
        if 'choices' in raw_response and len(raw_response['choices']) > 0:
            choice = raw_response['choices'][0]
            finish_reason = choice.get('finish_reason', 'unknown')
            print(f"Finish reason: {finish_reason}")

            if 'message' in choice:
                content = choice['message'].get('content', '')
                print(f"Assistant content length: {len(content)} chars")
                print(f"Assistant content:\n{content}")
            elif 'text' in choice:
                text = choice['text']
                print(f"Assistant text length: {len(text)} chars")
                print(f"Assistant text:\n{text}")
            else:
                print(f"Choice keys: {list(choice.keys())}")
        else:
            print("No choices in response")

    except Exception as error:
        print(f"\nAI request failed: {error}")

    finally:
        client.close()

if __name__ == "__main__":
    main()