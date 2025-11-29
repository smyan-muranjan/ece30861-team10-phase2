import json
import os
import time
from dataclasses import dataclass
from typing import Any, Dict, Optional

import requests


@dataclass
class LLMResult:
    ok: bool
    data: Optional[Dict[str, Any]]
    raw_text: Optional[str]
    error: Optional[str]
    latency_ms: int


def _clamp_json_object(raw: Optional[str]) -> Dict[str, Any]:
    if not raw:
        return {}
    try:
        return json.loads(raw)
    except Exception:
        # Try to find the first '{' and last '}'
        s = raw.strip()
        start = s.find("{")
        end = s.rfind("}")
        
        if start != -1 and end != -1 and end > start:
            s = s[start : end + 1]
            try:
                return json.loads(s)
            except Exception:
                pass
                
        # Fallback: try stripping markdown code blocks
        s = raw.strip()
        if s.startswith("`" * 3):
            # Remove first line (```json or ```)
            lines = s.split("\n")
            if len(lines) > 2:
                s = "\n".join(lines[1:-1])
                try:
                    return json.loads(s)
                except Exception:
                    pass
                    
        return {}


class LLMClient:
    def __init__(self) -> None:
        self.provider: Optional[str] = None
        self.api_key: Optional[str] = (
            os.getenv("GEN_AI_STUDIO_API_KEY") or ""
        ).strip() or None
        if self.api_key:
            self.provider = "purdue_genai"
            self._genai_url = os.getenv(
                "GENAI_API_URL",
                "https://genai.rcac.purdue.edu/api/chat/completions",
            )
            self._genai_model = os.getenv("GENAI_MODEL", "llama3.1:latest")

    def is_available(self) -> bool:
        return bool(self.provider) and bool(self.api_key)

    def ask_json(
        self, system_prompt: str, user_prompt: str, max_tokens: int = 1000
    ) -> LLMResult:
        """Ask LLM for JSON response."""
        start_time = time.time()

        if not self.api_key:
            return LLMResult(
                ok=False,
                error="'GEN_AI_STUDIO_API_KEY' environment variable not set",
                raw_text=None,
                data={},
                latency_ms=0,
            )

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        payload = {
            "model": self._genai_model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "max_tokens": max_tokens,
            "temperature": 0.0,
        }

        try:
            response = requests.post(
                self._genai_url, headers=headers, json=payload, timeout=30
            )
            response.raise_for_status()

            result = response.json()
            latency_ms = int((time.time() - start_time) * 1000)

            # Extract content from response
            if "choices" in result and len(result["choices"]) > 0:
                content = result["choices"][0].get("message", {}).get("content", "")
                try:
                    parsed_data = json.loads(content)
                    return LLMResult(
                        ok=True,  # Fixed: should be True on success
                        raw_text=content,
                        data=parsed_data,
                        error=None,
                        latency_ms=latency_ms,
                    )
                except Exception:
                    # Content is not valid JSON, but request succeeded
                    # Try to extract using _clamp_json_object
                    parsed_data = _clamp_json_object(content)
                    return LLMResult(
                        ok=True if parsed_data else False,
                        raw_text=content,
                        data=parsed_data,
                        error=None if parsed_data else "Failed to parse JSON",
                        latency_ms=latency_ms,
                    )

            return LLMResult(
                ok=False,
                error="No content in response",
                raw_text=None,
                data={},
                latency_ms=latency_ms,
            )

        except requests.HTTPError as e:
            latency_ms = int((time.time() - start_time) * 1000)
            return LLMResult(
                ok=False, error=str(e), raw_text=None, data={}, latency_ms=latency_ms
            )
        except Exception as e:
            latency_ms = int((time.time() - start_time) * 1000)
            return LLMResult(
                ok=False,
                error=f"Request failed: {str(e)}",
                raw_text=None,
                data={},
                latency_ms=latency_ms,
            )

    # ---- providers ----

    def _call_purdue_genai(
        self, system: str, prompt: str, max_tokens: int, temperature: float
    ) -> str:
        """
        Calls Purdue GenAI OpenAI-compatible /chat/completions.
        We keep stream=False to simplify parsing.
        """
        api_key = os.environ["GEN_AI_STUDIO_API_KEY"]
        url = self._genai_url
        model = self._genai_model

        system_msg = (
            "You are a strict JSON generator. "
            "Only output a single valid JSON object, no prose."
            "\n\n" + system
        )
        body = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_msg},
                {"role": "user", "content": prompt},
            ],
            "max_tokens": max_tokens,
            "temperature": temperature,
            "stream": False,
        }
        headers = {
            "Authorization": "Bearer {}".format(api_key),
            "Content-Type": "application/json",
        }
        resp = requests.post(url, headers=headers, json=body, timeout=60)
        resp.raise_for_status()
        data = resp.json()

        # OpenAI-style shape:
        # choices.message.content is the text
        choices = data.get("choices") or []
        if not choices:
            return ""
        # Fix: Check if choices is a list before indexing
        if isinstance(choices, list) and len(choices) > 0:
            msg = choices[0].get("message") or {}
        else:
            return ""
        return msg.get("content") or ""
