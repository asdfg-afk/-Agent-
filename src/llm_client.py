from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any


class LlmClientError(RuntimeError):
    pass


@dataclass
class SiliconFlowClient:
    api_key: str
    model: str
    base_url: str = "https://api.siliconflow.cn/v1"
    temperature: float = 0.1
    timeout_seconds: int = 60
    max_retries: int = 2
    use_response_format: bool = True

    @classmethod
    def from_env(
        cls,
        model: str | None = None,
        temperature: float = 0.1,
        timeout_seconds: int = 60,
        max_retries: int = 2,
        use_response_format: bool = True,
    ) -> "SiliconFlowClient":
        api_key = os.environ.get("SILICONFLOW_API_KEY")
        resolved_model = model or os.environ.get("SILICONFLOW_MODEL")
        if not api_key:
            raise LlmClientError("Missing SILICONFLOW_API_KEY environment variable.")
        if not resolved_model:
            raise LlmClientError("Missing model. Set SILICONFLOW_MODEL or pass --model.")
        return cls(
            api_key=api_key,
            model=resolved_model,
            temperature=temperature,
            timeout_seconds=timeout_seconds,
            max_retries=max_retries,
            use_response_format=use_response_format,
        )

    def chat_json(self, system_prompt: str, user_prompt: str) -> dict:
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                content = self._chat(system_prompt=system_prompt, user_prompt=user_prompt)
                return self._parse_json_content(content)
            except Exception as exc:
                last_error = exc
                if attempt < self.max_retries:
                    time.sleep(min(2**attempt, 8))
        raise LlmClientError(f"SiliconFlow JSON call failed after retries: {last_error}") from last_error

    def _chat(self, system_prompt: str, user_prompt: str) -> str:
        url = f"{self.base_url.rstrip('/')}/chat/completions"
        body: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": self.temperature,
        }
        if self.use_response_format:
            body["response_format"] = {"type": "json_object"}

        request = urllib.request.Request(
            url=url,
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )

        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise LlmClientError(f"SiliconFlow HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise LlmClientError(f"SiliconFlow request failed: {exc}") from exc

        try:
            return payload["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LlmClientError(f"Unexpected SiliconFlow response shape: {payload}") from exc

    @staticmethod
    def _parse_json_content(content: str) -> dict:
        text = content.strip()
        if text.startswith("```"):
            lines = [line for line in text.splitlines() if not line.strip().startswith("```")]
            text = "\n".join(lines).strip()
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise LlmClientError(f"Model did not return valid JSON: {content[:500]}") from exc
        if not isinstance(data, dict):
            raise LlmClientError("Model JSON response must be an object.")
        return data
