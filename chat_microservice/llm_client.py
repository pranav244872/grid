"""
Gemini LLM client for the chat microservice - the ONLY place in the
microservices layer that talks to a language model.

Moved verbatim from ai_microservice/agents/pipeline.py (LOCAL_GEMINI_URL,
_check_gemini_server, _call_gemini_stateless). The ai/demo microservices on
:8000 never call Gemini; the storefront routes every LLM feature here on :8001.
"""

import os
from urllib.parse import urlsplit

import requests

# Endpoint for Local Gemini Web Server Native Stateless API
LOCAL_GEMINI_URL = os.getenv(
    "LOCAL_GEMINI_URL",
    "http://127.0.0.1:8081/v1beta/models/gemini-3.6-flash:generateContent",
)
DEFAULT_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.6-flash")


class GeminiClient:
    def __init__(self, gemini_server_url: str = LOCAL_GEMINI_URL):
        print("Initializing Gemini LLM Client...")
        self.gemini_url = gemini_server_url
        self.use_llm = self._check_gemini_server()

    def _check_gemini_server(self) -> bool:
        """Verifies if local gemini_web_server is up and responding."""
        try:
            # Derive base URL from gemini_url so it works in local dev
            # (127.0.0.1) AND inside Docker (host.docker.internal).
            base = urlsplit(self.gemini_url)
            health_url = f"{base.scheme}://{base.netloc}/"
            res = requests.get(health_url, timeout=2.0)
            if res.status_code == 200:
                print(f"Connected to local Gemini Web Server at {self.gemini_url}")
                return True
        except Exception:
            pass
        print(f"Local Gemini Web Server not responding at {self.gemini_url} - running in template fallback mode.")
        return False

    def _call_gemini_stateless(self, prompt: str) -> str | None:
        """
        Sends a native Google Gemini stateless generateContent request to local
        gemini_web_server. No chat thread or conversation history is created.
        """
        if not self.use_llm:
            return None

        payload = {
            "contents": [
                {"parts": [{"text": prompt}]}
            ]
        }

        try:
            # Gemini web-server wrapper is slow on long prompts (measured ~10s) -
            # the storefront shows the widget only AFTER this resolves, so 10s is
            # the hard ceiling: copy is either Gemini (if it lands in time) or
            # static template (if it doesn't); never an instant-static upgrade.
            resp = requests.post(self.gemini_url, json=payload, timeout=30.0)
            if resp.status_code == 200:
                data = resp.json()
                return data["candidates"][0]["content"]["parts"][0]["text"].strip()
            else:
                print(f"Gemini generateContent error {resp.status_code}: {resp.text}")
        except Exception as e:
            print(f"Stateless Gemini call failed: {e}")
        return None
