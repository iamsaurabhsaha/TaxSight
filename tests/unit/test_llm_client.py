"""LLM client privacy and output-boundary tests."""

from types import SimpleNamespace

from ai_tax_prep.config.settings import Settings
from ai_tax_prep.llm.client import LLMClient


def test_stream_is_sanitized_before_first_visible_chunk(monkeypatch):
    chunks = [SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="Please send your SSN."))])]
    fake_litellm = SimpleNamespace(completion=lambda **_kwargs: iter(chunks))
    monkeypatch.setattr("ai_tax_prep.llm.client._litellm", lambda: fake_litellm)
    client = LLMClient(Settings(_env_file=None))

    visible = list(client.chat_stream([{"role": "user", "content": "hello"}]))

    assert len(visible) == 1
    assert "SSN" not in visible[0]
    assert "do not need" in visible[0]


def test_secrets_are_passed_per_request_not_exported_to_environment(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    settings = Settings(
        llm_provider="openai",
        allow_external_services=True,
        OPENAI_API_KEY="example-secret",
        _env_file=None,
    )
    client = LLMClient(settings)

    assert client._completion_kwargs()["api_key"] == "example-secret"
    assert "OPENAI_API_KEY" not in __import__("os").environ
