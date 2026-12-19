"""LiteLLM wrapper with explicit privacy consent and bounded requests."""

import json
import logging
import re
import time

from ai_tax_prep.config.settings import Settings, get_settings

logger = logging.getLogger("ai_tax_prep.llm")

MAX_RETRIES = 3
RETRY_DELAY_SECONDS = 1


class LLMError(Exception):
    """Raised when LLM call fails after retries."""

    pass


def _litellm():
    """Import LiteLLM only when a model call is made.

    LiteLLM performs non-trivial module initialization. Keeping it out of the
    import path makes local CLI/UI startup deterministic and offline-friendly.
    """
    import litellm

    litellm.suppress_debug_info = True
    return litellm


class LLMClient:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()

    def _completion_kwargs(self) -> dict:
        """Build request options without copying secrets into process globals."""
        kwargs = {
            "model": self.settings.resolved_model,
            "timeout": self.settings.llm_timeout_seconds,
        }
        if self.settings.api_key:
            kwargs["api_key"] = self.settings.api_key
        if self.settings.llm_provider == "ollama":
            kwargs["api_base"] = self.settings.ollama_base_url
        return kwargs

    def _call_with_retry(self, fn, *args, **kwargs):
        """Call a function with retry logic for transient failures."""
        last_error = None
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                return fn(*args, **kwargs)
            except Exception as e:
                last_error = e
                error_str = str(e).lower()

                # Authentication, validation, and policy errors are not transient.
                if any(
                    term in error_str
                    for term in [
                        "api key",
                        "authentication",
                        "unauthorized",
                        "invalid_api_key",
                        "bad request",
                        "invalid request",
                        "unsupported",
                        "400",
                        "401",
                        "403",
                        "404",
                    ]
                ):
                    raise LLMError(
                        f"The {self.settings.llm_provider} request was rejected. "
                        "Check the configured provider, model, consent, and API key."
                    ) from e

                if "rate_limit" in error_str or "429" in error_str:
                    wait = RETRY_DELAY_SECONDS * attempt
                    logger.warning(f"Rate limited, waiting {wait}s before retry {attempt}/{MAX_RETRIES}")
                    time.sleep(wait)
                    continue

                if attempt < MAX_RETRIES:
                    logger.warning(
                        "LLM call failed (attempt %s/%s, %s)",
                        attempt,
                        MAX_RETRIES,
                        type(e).__name__,
                    )
                    time.sleep(RETRY_DELAY_SECONDS)
                    continue

        raise LLMError(
            f"The {self.settings.llm_provider} service did not respond after {MAX_RETRIES} attempts."
        ) from last_error

    def chat(
        self,
        messages: list[dict],
        json_mode: bool = False,
        temperature: float = 0.3,
    ) -> str:
        kwargs = self._completion_kwargs()
        kwargs.update({"messages": messages, "temperature": temperature})

        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}

        def _do_call():
            response = _litellm().completion(**kwargs)
            return response.choices[0].message.content

        return self._call_with_retry(_do_call)

    def chat_stream(
        self,
        messages: list[dict],
        temperature: float = 0.3,
    ):
        from ai_tax_prep.llm.guardrails import sanitize_llm_output

        kwargs = self._completion_kwargs()
        kwargs.update({"messages": messages, "temperature": temperature, "stream": True})

        try:
            response = _litellm().completion(**kwargs)
            chunks = []
            for chunk in response:
                delta = chunk.choices[0].delta
                if delta and delta.content:
                    chunks.append(delta.content)
            # The previous implementation yielded untrusted text before its
            # guardrails ran. Buffer one model response, sanitize it, and only
            # then expose it to the CLI or local UI.
            sanitized = sanitize_llm_output("".join(chunks))
            if sanitized:
                yield sanitized
        except Exception as e:
            logger.error("LLM streaming failed for provider %s", self.settings.llm_provider)
            raise LLMError(f"Streaming failed for {self.settings.llm_provider}.") from e

    def chat_json(
        self,
        messages: list[dict],
        temperature: float = 0.2,
    ) -> dict:
        content = self.chat(messages, json_mode=True, temperature=temperature)
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            # Fallback: extract JSON from markdown code block
            match = re.search(r"```(?:json)?\s*([\s\S]*?)```", content)
            if match:
                try:
                    return json.loads(match.group(1).strip())
                except json.JSONDecodeError:
                    pass
            # Last resort: try to find any JSON object in the response
            match = re.search(r"\{[\s\S]*\}", content)
            if match:
                try:
                    return json.loads(match.group(0))
                except json.JSONDecodeError:
                    pass
            raise ValueError("The model response was not valid structured JSON")

    def count_tokens(self, text: str) -> int:
        try:
            import tiktoken

            enc = tiktoken.get_encoding("cl100k_base")
            return len(enc.encode(text))
        except Exception:
            return len(text) // 4

    def test_connection(self) -> dict:
        try:
            response = self.chat(
                messages=[{"role": "user", "content": "Say 'connected' in one word."}],
                temperature=0.0,
            )
            return {"status": "ok", "provider": self.settings.llm_provider, "response": response}
        except Exception as e:
            return {"status": "error", "provider": self.settings.llm_provider, "error": str(e)}

    def check_provider_available(self) -> dict:
        """Check if the configured provider is available and has a valid key."""
        provider = self.settings.llm_provider
        issues = []

        if provider == "ollama":
            try:
                import httpx

                r = httpx.get(self.settings.ollama_base_url, timeout=5.0)
                if r.status_code != 200:
                    issues.append(f"Ollama not responding at {self.settings.ollama_base_url}")
            except Exception:
                issues.append(f"Cannot connect to Ollama at {self.settings.ollama_base_url}. Is it running?")
        else:
            if not self.settings.api_key:
                issues.append(f"No API key set for {provider}. Set it in .env or as environment variable.")

        return {"provider": provider, "issues": issues, "ok": len(issues) == 0}
