"""OpenRouter models in order (a paid one up to a budget) -> Claude Haiku (2026-12-14)."""
from clari5.extraction import ModelRequest, ModelResponse
from clari5.extraction.tiers import Tier, TieredClient, openrouter_prices

REQ = ModelRequest([{"role": "user", "content": "x"}], "h" * 64, "rbi")


class Fake:
    def __init__(self, model, answers, tin=1000, tout=1000):
        self.model, self.answers, self.calls, self.tin, self.tout = model, list(answers), 0, tin, tout

    def complete(self, req):
        self.calls += 1
        a = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if a.startswith("ERR:"):
            return ModelResponse("", model=self.model, error=a[4:])
        return ModelResponse(a, self.tin, self.tout, self.model)


def chain(free_answers, paid_answers, budget=0.02):
    logs = []
    free = Fake("meta/muse-ember-1.1:free", free_answers)
    paid = Fake("paid/model", paid_answers)
    haiku = Fake("claude-haiku", ['{"findings": []}'])
    c = TieredClient([Tier(free, "muse free"), Tier(paid, "paid", budget_usd=budget, price_in=1.5e-6, price_out=7.5e-6),
                      Tier(haiku, "haiku")], logs.append)
    return c, free, paid, haiku, logs


def test_free_model_used_first():
    c, free, paid, haiku, _ = chain(['{"findings": []}'], ['{}'])
    assert c.complete(REQ).model == "meta/muse-ember-1.1:free" and paid.calls == 0 and haiku.calls == 0


def test_free_rate_limit_closes_free_tier_for_the_run():
    c, free, paid, haiku, logs = chain(["ERR:RateLimitError: 429 free-models-per-day"], ['{"findings": []}'])
    assert c.complete(REQ).model == "paid/model"
    c.complete(REQ)
    assert free.calls == 1 and paid.calls == 2 and any("muse free closed" in m for m in logs)


def test_paid_budget_switches_to_haiku():
    # each paid call costs 1000*1.5e-6 + 1000*7.5e-6 = 0.009 USD; budget 0.02 -> closes after the 3rd call
    c, free, paid, haiku, logs = chain(["ERR:429"], ['{"findings": []}'], budget=0.02)
    models = [c.complete(REQ).model for _ in range(5)]
    assert models == ["paid/model", "paid/model", "paid/model", "claude-haiku", "claude-haiku"]
    assert any("budget 0.02 USD reached" in m for m in logs) and c.model == "claude-haiku"


def test_passing_error_tries_next_tier_for_that_page_only():
    c, free, paid, haiku, _ = chain(["ERR:APITimeoutError: timed out", '{"findings": []}'], ['{"findings": []}'])
    assert c.complete(REQ).model == "paid/model"       # this page went on
    assert c.complete(REQ).model == "meta/muse-ember-1.1:free"      # free tier still open
    assert not c.tiers[0].closed


def test_resumed_run_keeps_its_spend(store):
    store.log_usage("2026-12-20", "kimi", 2_000_000, 200_000, "paid/model", "p", "x")   # 3 + 1.5 = 4.5 USD
    c, free, paid, haiku, logs = chain(['{"findings": []}'], ['{}'], budget=4.0)
    c.start_run(store, "2026-12-20")
    assert c.tiers[1].closed.startswith("budget 4.00 USD reached") and abs(c.tiers[1].spent_usd - 4.5) < 1e-9


def test_openrouter_prices_from_list():
    got = openrouter_prices(["a/b", "c/d"], fetch=lambda: [{"id": "a/b", "pricing": {"prompt": "0.0000015", "completion": "0.0000075"}}])
    assert got == {"a/b": (1.5e-6, 7.5e-6), "c/d": (0.0, 0.0)}


def _settings(tmp_path):
    from clari5.config import load_settings
    return load_settings(data_dir=tmp_path / "d", vault_dir=tmp_path / "v", env={}, secrets=False)


def test_chain_order_from_settings(tmp_path, monkeypatch):
    from clari5.config import Secrets
    from clari5.rules import load_rules
    from clari5.run.services import build_extraction_chain

    monkeypatch.setattr("shutil.which", lambda n: "claude")
    sec = Secrets({"OPENROUTER_API_KEY": "sk-or-x",
                   "OPENROUTER_MODELS": "meta/muse-ember-1.1:free, paid/model", "OPENROUTER_PAID_BUDGET_USD": "4"})
    c = build_extraction_chain(_settings(tmp_path), sec, load_rules(), "high", prices={})
    assert [t.model for t in c.tiers] == ["meta/muse-ember-1.1:free", "paid/model", "claude-haiku"]
    assert c.tiers[0].budget_usd is None and c.tiers[1].budget_usd == 4.0 and c.tiers[1].price_in == 1.5e-6
    assert c.tiers[2].client.effort == "high" and c.tiers[2].client.alias == "haiku"


def test_default_is_a_reader_panel_with_medium_thinking(tmp_path, monkeypatch):
    from clari5.config import DEFAULT_OPENROUTER_MODELS, Secrets
    from clari5.extraction.panel import ReaderPanel
    from clari5.rules import load_rules
    from clari5.run.services import build_extraction_chain

    monkeypatch.setattr("shutil.which", lambda n: "claude")
    cat = {m: {"supported_parameters": ["reasoning", "response_format"],
               "pricing": {"prompt": "0.0000001", "completion": "0.0000005"}} for m in DEFAULT_OPENROUTER_MODELS}
    c = build_extraction_chain(_settings(tmp_path), Secrets({"OPENROUTER_API_KEY": "k"}), load_rules(), catalog=cat)
    assert isinstance(c, ReaderPanel)
    assert [t.model for t in c.readers] == list(DEFAULT_OPENROUTER_MODELS) and c.fallback.model == "claude-haiku"
    assert [t.budget_usd for t in c.readers] == [None, 2.0, 2.0] and c.readers[1].price_in == 1e-7
    assert all(t.client.extra_body["reasoning"] == {"effort": "medium"} for t in c.readers)
    assert c.readers[0].client.extra_body["provider"]["data_collection"] == "deny"


def test_chain_mode_still_available(tmp_path, monkeypatch):
    from clari5.config import Secrets
    from clari5.rules import load_rules
    from clari5.run.services import build_extraction_chain

    monkeypatch.setattr("shutil.which", lambda n: "claude")
    s = _settings(tmp_path)
    s.run.models.extract_mode = "chain"
    c = build_extraction_chain(s, Secrets({"OPENROUTER_API_KEY": "k"}), load_rules(), catalog={})
    assert isinstance(c, TieredClient) and c.tiers[-1].model == "claude-haiku"


def test_haiku_only_and_no_fallback(tmp_path, monkeypatch):
    from clari5.config import Secrets
    from clari5.rules import load_rules
    from clari5.run.services import build_extraction_chain

    monkeypatch.setattr("shutil.which", lambda n: "claude")
    s, rules = _settings(tmp_path), load_rules()
    c = build_extraction_chain(s, Secrets({"EXTRACT_PROVIDER": "claude-haiku", "OPENROUTER_API_KEY": "k"}), rules)
    assert [t.model for t in c.tiers] == ["claude-haiku"]
    c = build_extraction_chain(s, Secrets({"OPENROUTER_API_KEY": "k", "EXTRACT_FALLBACK": "none"}), rules)
    assert "claude-haiku" not in [t.model for t in c.tiers]
    assert build_extraction_chain(s, Secrets({"EXTRACT_FALLBACK": "none"}), rules) is None


def test_empty_answer_goes_to_next_tier_for_that_page_only():
    c, free, paid, haiku, logs = chain(["", '{"findings": []}'], ['{"findings": []}'])
    r = c.complete(REQ)
    assert r.model == "paid/model" and not c.tiers[0].closed      # the empty page went on
    assert c.complete(REQ).model == "meta/muse-ember-1.1:free"    # the free tier stays open


def test_empty_answer_on_paid_tier_still_counts_its_cost():
    c, free, paid, haiku, logs = chain(["ERR:429"], [""], budget=0.02)
    c.complete(REQ)
    assert abs(c.tiers[1].spent_usd - 0.009) < 1e-9 and c.complete(REQ).model == "claude-haiku"
