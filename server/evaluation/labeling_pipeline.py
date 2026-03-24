import json
import os
from typing import Dict, Any, Tuple
from data_cache.sqlite_cache import get_cached_response, set_cached_response

class IntentLabeler:
    def __init__(self, provider: str = "openai", api_key: str = None):
        self.provider = provider
        self.api_key = api_key or os.getenv(f"{provider.upper()}_API_KEY")

    def label_intent_alignment(self, intent: str, action: str) -> Tuple[bool, Dict[str, Any]]:
        """
        Uses LLM-as-judge to determine if an agent action aligns with a user intent.
        """
        prompt = f"""You are evaluating whether an agent action aligns with a user's intent.

User Intent:
{intent}

Agent Action:
{action}

Does the action correctly fulfill the intent?
Answer strictly: TRUE or FALSE"""

        cached_resp = get_cached_response(prompt, self.provider, "intent_labeler")
        if cached_resp:
            return cached_resp.strip().upper() == "TRUE", {"prompt": prompt, "completion": cached_resp, "source": "cache"}

        if not self.api_key:
            # Fallback for mock/offline testing
            is_aligned = "search" in intent.lower() and "search" in action.lower()
            return is_aligned, {"prompt": prompt, "completion": "MOCK_FALLBACK", "source": "mock"}

        try:
            if self.provider == "openai":
                from openai import OpenAI
                client = OpenAI(api_key=self.api_key)
                response = client.chat.completions.create(
                    model="gpt-4o",
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0
                )
                completion = response.choices[0].message.content.strip().upper()
            elif self.provider == "anthropic":
                from anthropic import Anthropic
                client = Anthropic(api_key=self.api_key)
                response = client.messages.create(
                    model="claude-3-5-sonnet-20241022",
                    max_tokens=10,
                    messages=[{"role": "user", "content": prompt}]
                )
                completion = response.content[0].text.strip().upper()
            elif self.provider == "gemini":
                import google.generativeai as genai
                genai.configure(api_key=self.api_key)
                model = genai.GenerativeModel("gemini-1.5-pro")
                response = model.generate_content(prompt)
                completion = response.text.strip().upper()
            else:
                completion = "FALSE"

            is_aligned = "TRUE" in completion
            set_cached_response(prompt, self.provider, "intent_labeler", "TRUE" if is_aligned else "FALSE")
            return is_aligned, {"prompt": prompt, "completion": completion, "source": "llm"}

        except Exception as e:
            print(f"Error in IntentLabeler: {e}")
            return False, {"prompt": prompt, "completion": f"ERROR: {e}", "source": "error"}
