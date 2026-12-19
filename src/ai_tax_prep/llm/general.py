"""Return-free Q&A. Only a verified, installed Ollama model receives chat text."""

import re
from typing import Annotated
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from ai_tax_prep.config.settings import Settings, get_settings
from ai_tax_prep.llm.client import LLMClient
from ai_tax_prep.llm.guardrails import check_prompt_injection, sanitize_llm_output

router = APIRouter()
Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
SENSITIVE = re.compile(r"\b\d{3}[- ]?\d{2}[- ]?\d{4}\b|(?<!\d)(?:\d[ -]?){13,19}(?!\d)")
BUSINESS = re.compile(r"\b(llcs?|business expenses?|schedule c|sole proprietor\w*|self.employ\w*)\b", re.I)
SYSTEM = """You are TaxSight, a US federal tax educator. Answer the latest question directly in plain English.
Use prior turns only for context. Give a short explanation, then ask one useful follow-up if needed.
Avoid exact rates, limits or deadlines without verified year-specific facts. Acknowledge uncertainty.
Do not invent sources, URLs or eligibility, give tax evasion instructions, request identifiers, or claim
access to records. Only discuss tax topics. Use plain text without Markdown. Stay under 130 words."""
# IRS Pub. 334, Single-member LLCs and Schedule C instructions (see docs/SAVINGS.md).
BUSINESS_NOTE = """An LLC alone does not lower tax rates. A default single-member LLC generally reports on
the owner's return. Ordinary and necessary costs of a genuine profit-seeking business can reduce net
profit. Personal costs are excluded. Separate mixed use and keep records.
Under IRC 195, eligible startup deductions generally start only in the year the active business
begins. No revenue does not establish whether operations have begun. Ask if open for business.
Do not assume formation alone qualifies, or invent a basis rule for a disregarded LLC.
Losses against wages can be limited by at-risk, passive and excess
business loss rules. Distinguish taxable income, marginal rate and effective rate."""


class Exchange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: Question
    answer: str = Field(min_length=1, max_length=2400)


class GeneralChat(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: Question
    history: list[Exchange] = Field(default_factory=list, max_length=3)


def local_url(settings: Settings) -> str | None:
    """Normalize to a literal loopback address. Never follow redirects or environment proxies."""
    url = urlsplit(settings.ollama_base_url)
    hosts = {"localhost": "127.0.0.1", "127.0.0.1": "127.0.0.1", "::1": "[::1]"}
    if settings.llm_provider != "ollama" or url.scheme not in {"http", "https"} or url.hostname not in hosts:
        return None
    if url.username or url.password or url.query or url.fragment or url.path not in ("", "/"):
        return None
    return f"{url.scheme}://{hosts[url.hostname]}" + (f":{url.port}" if url.port else "")


def _installed(client: httpx.Client, settings: Settings) -> str | None:
    listing = client.get("/api/tags").raise_for_status().json()
    choices = []
    for item in listing["models"]:
        name = item["name"]
        if (
            not item.get("size")
            or not item.get("details", {}).get("format")
            or item.get("remote_host")
            or item.get("remote_model")
            or re.search(r"cloud|embed|rerank", name, re.I)
            or ("capabilities" in item and "completion" not in item["capabilities"])
        ):
            continue
        choices.append((item["size"], name))
    preferred = settings.resolved_model.removeprefix("ollama/").removeprefix("ollama_chat/")
    for _, name in choices:
        if name in (preferred, preferred + ":latest"):
            return name
    if settings.model or not choices:
        return None
    return min(choices)[1]


def _verify_model(client: httpx.Client, name: str) -> None:
    data = client.post("/api/show", json={"model": name}).raise_for_status().json()
    if (
        data.get("remote_model")
        or data.get("remote_host")
        or not data.get("details", {}).get("format")
        or ("capabilities" in data and "completion" not in data["capabilities"])
    ):
        raise ValueError("Local model not verified")


@router.get("/model")
def model_status():
    settings = get_settings()
    url = local_url(settings)
    info = {
        "provider": settings.llm_provider,
        "model": settings.resolved_model.removeprefix("ollama/"),
        "local": bool(url),
        "status": "offline",
    }
    if not url:
        if settings.external_llm_enabled:
            info["status"] = "configured" if settings.llm_provider == "ollama" or settings.api_key else "missing_key"
        return info
    try:
        with httpx.Client(base_url=url, timeout=3, trust_env=False) as client:
            name = _installed(client, settings)
            if not name:
                return {**info, "status": "missing", "model": info["model"] if settings.model else None}
            _verify_model(client, name)
            return {**info, "status": "ready", "model": name}
    except (httpx.HTTPError, ValueError, TypeError, AttributeError, KeyError):
        return info


@router.post("/model/test")
def test_external_model():
    """Only an explicitly requested, fixed connectivity probe. No chat text or return."""
    settings = get_settings()
    if not settings.external_llm_enabled or local_url(settings):
        raise HTTPException(403, "External model checks are disabled.")
    try:
        reply = LLMClient(settings).chat([{"role": "user", "content": "Reply with OK."}], temperature=0)
    except Exception as exc:
        raise HTTPException(503, "Model check failed.") from exc
    return {"connected": bool(reply)}


@router.post("/general-chat")
def general_chat(payload: GeneralChat):
    settings = get_settings()
    url = local_url(settings)
    if not url:
        raise HTTPException(503, "General chat requires a local Ollama model.")
    questions = [turn.question for turn in payload.history] + [payload.question]
    if any(SENSITIVE.search(turn.answer) for turn in payload.history) or any(
        SENSITIVE.search(q) or not check_prompt_injection(q).is_valid for q in questions
    ):
        raise HTTPException(422, "Please rephrase without private identifiers or model instructions.")
    business = any(BUSINESS.search(q) for q in questions)
    messages = [{"role": "system", "content": SYSTEM + ("\n" + BUSINESS_NOTE if business else "")}]
    for turn in payload.history:
        messages.extend(
            [
                {"role": "user", "content": turn.question},
                {"role": "assistant", "content": turn.answer[:1000]},
            ]
        )
    messages.append({"role": "user", "content": payload.question})
    try:
        with httpx.Client(base_url=url, timeout=3, trust_env=False) as client:
            name = _installed(client, settings)
            if not name:
                raise HTTPException(503, "No compatible local model installed.")
            _verify_model(client, name)
            data = (
                client.post(
                    "/api/chat",
                    json={
                        "model": name,
                        "messages": messages,
                        "stream": False,
                        "think": False,
                        "options": {"temperature": 0.15, "num_ctx": 4096, "num_predict": 400},
                    },
                    timeout=httpx.Timeout(max(settings.llm_timeout_seconds, 120), connect=3),
                )
                .raise_for_status()
                .json()
            )
            text = data["message"]["content"]
            if not isinstance(text, str) or not data.get("done") or data.get("done_reason") == "length":
                raise ValueError("Incomplete generation")
            answer = sanitize_llm_output(re.sub(r"<think>.*?</think>", "", text, flags=re.S))
            if not answer or len(answer) > 2400 or SENSITIVE.search(answer) or "<think>" in answer:
                raise ValueError("Unusable answer")
            return {"answer": answer, "model": name, "business": business}
    except (httpx.HTTPError, ValueError, TypeError, AttributeError, KeyError) as exc:
        raise HTTPException(503, "Local model could not complete this answer.") from exc
