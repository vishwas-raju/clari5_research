"""Email alerts verify the SMTP server's certificate before the password is sent."""

import ssl

from clari5 import alerts


class FakeSMTP:
    last = None

    def __init__(self, host, port, timeout=None):
        self.host, self.port, self.calls = host, port, []
        FakeSMTP.last = self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self, context=None):
        self.calls.append(("starttls", context))

    def login(self, user, password):
        self.calls.append(("login", user))

    def send_message(self, msg):
        self.calls.append(("send", msg["To"]))


def test_smtp_starttls_verifies_certificate_before_login(monkeypatch):
    monkeypatch.setattr(alerts.smtplib, "SMTP", FakeSMTP)
    secrets = {"SMTP_HOST": "smtp.example.test", "SMTP_USER": "bot@example.test", "SMTP_PASSWORD": "x"}
    a = alerts.SmtpAlerter(None, secrets, ["reviewer@example.test"])
    a._deliver("subject", "body")
    calls = FakeSMTP.last.calls
    assert [c[0] for c in calls] == ["starttls", "login", "send"]
    ctx = calls[0][1]
    assert isinstance(ctx, ssl.SSLContext)
    assert ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname


def test_fallback_alerter_says_it_was_not_delivered(tmp_path):
    from types import SimpleNamespace
    from clari5.alerts import RecordingAlerter, make_alerter

    class Sec:
        def get(self, k, d=""):
            return {"ALERT_CHANNEL": "email", "ALERT_TO": "a@x.test"}.get(k, d)
        def has(self, k):
            return False

    rows = []
    store = SimpleNamespace(add_alert=lambda *a: rows.append(a))
    al = make_alerter(SimpleNamespace(secrets=Sec()), store)
    assert isinstance(al, RecordingAlerter)
    al.send("test", "hello", "2026-12-20")
    assert "not delivered" in rows[0][2] and "SMTP_HOST" in rows[0][2]


def test_vault_host_check():
    from clari5.vaultsearch import _host_ok
    assert _host_ok("127.0.0.1:8765") and _host_ok("localhost") and _host_ok("[::1]:80")
    assert not _host_ok("evil.example:8765") and not _host_ok(None)
