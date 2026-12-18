import pytest
import yaml

from clari5.rules import COVERAGE_VALUES, RULES_PATH, load_rules, load_rules_from, rules_version


def test_rules_load_and_menu_has_12_entries():
    r = load_rules()
    assert len(r.categories) == 10 and len(r.views) == 2
    assert r.limits.max_cards == 25
    assert r.window.slack_days == 1
    assert rules_version().startswith("v1-")


def test_every_result_code_from_spec_present():
    spec_codes = {
        "found", "unchanged", "no_new_items", "rate_limited", "server_error", "redirect_offsite",
        "sign_in", "captcha", "robots", "paywall_teaser", "no_date", "too_large", "parse_failed",
        "kimi_invalid_json", "kimi_refused", "kimi_error", "quote_not_found", "cap_reached",
        "duplicate", "correction",
    }
    r = load_rules()
    assert spec_codes <= set(r.result_codes)
    assert all(rc.coverage in COVERAGE_VALUES for rc in r.result_codes.values())
    assert r.coverage_for("unchanged") == "nothing_new"
    assert r.coverage_for("cap_reached") == "not_searched"
    assert r.coverage_for("sign_in") == "not_checked"


def test_best_coverage_precedence():
    r = load_rules()
    assert r.best_coverage(["failed", "found"]) == "found"
    assert r.best_coverage(["not_checked", "failed"]) == "failed"
    assert r.best_coverage(["no_change"]) == "nothing_new"


def test_paid_domain_and_licence():
    r = load_rules()
    assert r.is_paid_domain("www.risk.net")
    assert not r.is_paid_domain("rbi.org.in")


def test_bad_rules_file_rejected(tmp_path):
    data = yaml.safe_load(RULES_PATH.read_text(encoding="utf-8"))
    data["result_codes"]["found"]["coverage"] = "maybe"
    p = tmp_path / "rules.yaml"
    p.write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(Exception):
        load_rules_from(p)
