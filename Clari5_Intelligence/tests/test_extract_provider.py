"""Research extraction settings (OpenRouter, then Claude Haiku) and the pre-run check, without network."""
import httpx
import pytest

from clari5.check import extract_check
from clari5.config import DEFAULT_OPENROUTER_MODELS, Secrets, extract_endpoint
from clari5.claude import SECRET_ENV_PREFIXES


class Svc:
    def __init__(self, values):
        self.settings = type("S", (), {"secrets": Secrets(values)})()


def test_default_models_muse_free_muse_paid_glm_flash():
    ep = extract_endpoint(Secrets({"OPENROUTER_API_KEY": "sk-or-x"}))
    assert (ep.provider, ep.base_url, ep.key_name) == ("openrouter", "https://openrouter.ai/api/v1", "OPENROUTER_API_KEY")
    assert ep.models == ("meta/muse-ember-1.1:free", "meta/muse-ember", "z-ai/glm-5.3-flash")
    assert not any("kimi" in m for m in ep.models)
    assert ep.extra_body() == {"provider": {"data_collection": "deny", "require_parameters": True}}


def test_models_list_override():
    ep = extract_endpoint(Secrets({"OPENROUTER_MODELS": " a/b:free , c/d ", "OPENROUTER_BASE_URL": "https://x.test/v1/"}))
    assert ep.models == ("a/b:free", "c/d") and ep.model == "a/b:free" and ep.base_url == "https://x.test/v1"


@pytest.mark.parametrize("provider", ["kimi", "glm", "other"])
def test_other_providers_are_refused(provider):
    with pytest.raises(ValueError):
        extract_endpoint(Secrets({"EXTRACT_PROVIDER": provider}))
    ok, why = extract_check(Svc({"EXTRACT_PROVIDER": provider}))
    assert not ok and "EXTRACT_PROVIDER" in why


def test_openrouter_key_is_secret_and_kept_from_claude():
    assert any("OPENROUTER_API_KEY".startswith(p) for p in SECRET_ENV_PREFIXES)
    assert "sk-or-secret" not in Secrets({"OPENROUTER_API_KEY": "sk-or-secret"}).redact("x sk-or-secret")


def test_missing_key():
    ok, why = extract_check(Svc({}))
    assert not ok and "OPENROUTER_API_KEY missing" in why


def _or_client(credits, usage, limit_remaining=None, offered=DEFAULT_OPENROUTER_MODELS):
    def handler(req):
        p = req.url.path
        if p.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": m} for m in offered]})
        if p.endswith("/key"):
            return httpx.Response(200, json={"data": {"limit_remaining": limit_remaining}})
        if p.endswith("/credits"):
            return httpx.Response(200, json={"data": {"total_credits": credits, "total_usage": usage}})
        raise AssertionError(p)
    return httpx.Client(transport=httpx.MockTransport(handler))


@pytest.mark.parametrize("models,credits,usage,limit,offered,ok,text", [
    ("", 10, 2.5, None, DEFAULT_OPENROUTER_MODELS, True, ""),
    ("", 1, 0, None, DEFAULT_OPENROUTER_MODELS, True, "below the 2.00 USD budget"),
    ("", 0, 0, 0, DEFAULT_OPENROUTER_MODELS, True, ""),                        # free models need no credit
    ("", 10, 0, None, DEFAULT_OPENROUTER_MODELS[1:], True, "not offered now: " + DEFAULT_OPENROUTER_MODELS[0]),
    ("", 10, 0, None, ("x/y",), False, "none of OPENROUTER_MODELS is offered"),
    ("paid/model", 5, 5, None, ("paid/model",), False, "OpenRouter credit 0.00"),
    ("a:free,paid/model", 1, 0, None, ("a:free", "paid/model"), True, "below the 2.00 USD budget"),
])
def test_openrouter_check(models, credits, usage, limit, offered, ok, text):
    svc = Svc({"OPENROUTER_API_KEY": "sk-or-x", "OPENROUTER_MODELS": models})
    got, why = extract_check(svc, client=_or_client(credits, usage, limit, offered))
    assert got is ok and text in why and "sk-or-x" not in why
