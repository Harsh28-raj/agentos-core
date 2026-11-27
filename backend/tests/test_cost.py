"""Turn cost and cache tokens (app/core/pricing.py, turn_metrics.cost_usd, /system/metrics)."""
import pytest
from langchain_core.messages import AIMessage
from test_fixes import chat, eventually

from app.core import pricing
from conftest import ScriptedChatModel, route


class PricedModel(ScriptedChatModel):
    """A scripted worker that reports a real model name, so its calls can be priced."""
    model_name: str = "openai/gpt-oss-20b"


@pytest.fixture
def llms():
    return ScriptedChatModel(), PricedModel()


def test_call_cost_uses_list_prices_and_the_cache_discount():
    # gpt-oss-20b: $0.075 in, $0.30 out per 1M; cached input 50% off
    assert pricing.call_cost("openai/gpt-oss-20b", 1_000_000, 0) == pytest.approx(0.075)
    assert pricing.call_cost("openai/gpt-oss-20b", 0, 1_000_000) == pytest.approx(0.30)
    # 1000 input of which 400 cached, 200 output: 600*0.075 + 400*0.0375 + 200*0.30 = 120 per 1M tokens
    assert pricing.call_cost("openai/gpt-oss-20b", 1000, 200, cache_read_tokens=400) == pytest.approx(120e-6)
    # no caching discount listed: cached tokens cost the full input price
    assert pricing.call_cost("qwen/qwen3.8-27b", 1000, 0, cache_read_tokens=1000) == pytest.approx(800e-6)


def test_unpriced_models_are_unknown_not_guessed():
    assert pricing.call_cost("some/unknown-model", 1000, 1000) is None
    assert pricing.call_cost(None, 1000, 1000) is None


def test_cache_tokens_never_exceed_input():
    assert pricing.call_cost("openai/gpt-oss-20b", 100, 0, cache_read_tokens=500) == pytest.approx(100 * 0.0375e-6)


def test_usage_parts_reads_langchain_usage_metadata():
    usage = {"input_tokens": 1000, "output_tokens": 200, "input_token_details": {"cache_read": 400, "cache_creation": 50}}
    assert pricing.usage_parts(usage) == (1000, 200, 400, 50)
    assert pricing.usage_parts({}) == (0, 0, 0, 0)


def test_every_priced_model_has_input_and_output():
    for model, price in pricing.prices().items():
        assert price["input"] >= 0 and price["output"] >= 0, model
        assert 0 <= price.get("cached_input_discount", 0) < 1, model


def test_turn_cost_is_recorded_and_reported(client, llms, make_user):
    router_llm, worker_llm = llms
    user = make_user()
    router_llm.script += [route("research_agent"), route("FINISH")]
    worker_llm.script += [AIMessage(content="hello!", usage_metadata={
        "input_tokens": 1000, "output_tokens": 200, "total_tokens": 1200, "input_token_details": {"cache_read": 400}})]
    assert chat(client, user, "hi").json()["reply"] == "hello!"

    def ready():
        m = client.get("/api/v1/system/metrics?days=7", headers=user["headers"]).json()
        return m if m["totals"].get("turns") == 1 else None
    m = eventually(ready)
    assert m["totals"]["cost_usd"] == pytest.approx(120e-6)
    assert m["totals"]["cache_read_tokens"] == 400 and m["totals"]["cost_unknown_turns"] == 0
    assert m["days"][-1]["cost_usd"] == pytest.approx(120e-6)
