from types import SimpleNamespace

import pytest

from rewriter import GroqRewriter, enforce_just_in_prefix, normalize_ai_output


class FakeCompletions:
    def __init__(self, responses):
        self.responses = list(responses)

    async def create(self, **kwargs):
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return SimpleNamespace(
            choices=[
                SimpleNamespace(message=SimpleNamespace(content=response)),
            ]
        )


class FakeClient:
    def __init__(self, responses):
        self.chat = SimpleNamespace(completions=FakeCompletions(responses))


@pytest.mark.asyncio
async def test_rewriter_returns_none_on_skip() -> None:
    rewriter = GroqRewriter(
        api_key="unused",
        model="test-model",
        retry_delay_seconds=0,
        client=FakeClient(["SKIP"]),
    )

    assert await rewriter.rewrite_text("promo only") is None


@pytest.mark.asyncio
async def test_rewriter_falls_back_after_failures() -> None:
    rewriter = GroqRewriter(
        api_key="unused",
        model="test-model",
        retries=2,
        retry_delay_seconds=0,
        client=FakeClient([RuntimeError("down"), RuntimeError("still down")]),
    )

    assert await rewriter.rewrite_text("clean text") == "JUST IN: clean text"


def test_normalize_ai_output_decodes_unicode_escapes() -> None:
    assert normalize_ai_output("\\u26a1 Bitcoin \\U0001f4ca") == "⚡ Bitcoin 📊"


def test_enforce_just_in_prefix_normalizes_existing_prefixes() -> None:
    assert enforce_just_in_prefix("BREAKING: Bitcoin moves") == "JUST IN: Bitcoin moves"
    assert enforce_just_in_prefix("JUST IN: Ethereum moves") == "JUST IN: Ethereum moves"
    assert enforce_just_in_prefix("Market update") == "JUST IN: Market update"


def test_get_system_prompt_category_aware() -> None:
    from rewriter import get_system_prompt
    
    # Test fallback
    default_prompt = get_system_prompt(None)
    assert "You are a professional news channel editor" in default_prompt
    
    # Test crypto definition
    crypto_prompt = get_system_prompt("crypto")
    assert "You are a professional news editor for a CRYPTO" in crypto_prompt
    assert "cryptocurrency, blockchain" in crypto_prompt

    # Test AI definition
    ai_prompt = get_system_prompt("ai")
    assert "You are a professional news editor for a AI" in ai_prompt
    assert "Artificial Intelligence" in ai_prompt

