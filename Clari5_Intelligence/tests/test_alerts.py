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
