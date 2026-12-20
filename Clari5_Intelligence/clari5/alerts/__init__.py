"""Alerts to the reviewer and the backup person (architecture spec §8 A3).

Email (SMTP) or a Teams webhook, chosen by ALERT_CHANNEL in data/.env. Alerts go only to the
configured internal recipients and are recorded in the Store.
"""

from __future__ import annotations

import logging
import smtplib
import ssl
from email.message import EmailMessage
from typing import Protocol

import httpx

log = logging.getLogger(__name__)


class Alerter(Protocol):
    channel: str

    def send(self, kind: str, message: str, run_key: str = "") -> bool: ...


class _Base:
    channel = "none"

    def __init__(self, store, secrets=None):
        self.store = store
        self.secrets = secrets

    def _deliver(self, subject: str, body: str) -> None:  # pragma: no cover - overridden
        raise NotImplementedError

    def send(self, kind: str, message: str, run_key: str = "") -> bool:
        subject = f"[Clari5 Weekly Intelligence] {kind}" + (f" ({run_key})" if run_key else "")
        try:
            self._deliver(subject, message)
            ok = True
        except Exception as e:
            ok = False
            err = str(e)
            if self.secrets is not None:
                err = self.secrets.redact(err)
            message = f"{message} [delivery failed: {err[:200]}]"
        self.store.add_alert(run_key, kind, message, self.channel, ok)
        return ok


class RecordingAlerter(_Base):
    """Records alerts in the Store only (tests, fixture runs, or no channel configured)."""

    channel = "record"

    def __init__(self, store, undelivered_reason: str = ""):
        super().__init__(store)
        self.sent: list[tuple[str, str]] = []
        # Set when this is a fallback for a channel that is not set up: nobody will read the alert.
        self.undelivered_reason = undelivered_reason

    def send(self, kind: str, message: str, run_key: str = "") -> bool:
        if self.undelivered_reason:
            log.warning("alert %r was only recorded, not delivered: %s", kind, self.undelivered_reason)
            message = f"{message} [not delivered: {self.undelivered_reason}]"
        return super().send(kind, message, run_key)

    def _deliver(self, subject: str, body: str) -> None:
        self.sent.append((subject, body))


class SmtpAlerter(_Base):
    channel = "email"

    def __init__(self, store, secrets, recipients: list[str]):
        super().__init__(store, secrets)
        self.recipients = recipients

    def _deliver(self, subject: str, body: str) -> None:
        if not self.recipients:
            raise RuntimeError("no ALERT_TO recipients")
        host = self.secrets.get("SMTP_HOST")
        port = int(self.secrets.get("SMTP_PORT", "587"))
        user = self.secrets.get("SMTP_USER")
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = self.secrets.get("SMTP_FROM", user)
        msg["To"] = ", ".join(self.recipients)
        msg.set_content(body)
        with smtplib.SMTP(host, port, timeout=30) as s:
            # Verify the server certificate and host name before the password is sent.
            s.starttls(context=ssl.create_default_context())
            if user:
                s.login(user, self.secrets.get("SMTP_PASSWORD"))
            s.send_message(msg)


class TeamsAlerter(_Base):
    channel = "teams"

    def __init__(self, store, secrets, client: httpx.Client | None = None):
        super().__init__(store, secrets)
        self.client = client or httpx.Client(timeout=20)

    def _deliver(self, subject: str, body: str) -> None:
        url = self.secrets.get("TEAMS_WEBHOOK_URL")
        if not url:
            raise RuntimeError("no TEAMS_WEBHOOK_URL")
        r = self.client.post(url, json={"text": f"**{subject}**\n\n{body}"})
        r.raise_for_status()


def make_alerter(settings, store) -> Alerter:
    sec = settings.secrets
    channel = sec.get("ALERT_CHANNEL", "email").lower()
    recipients = [x.strip() for x in sec.get("ALERT_TO").split(",") if x.strip()]
    if channel == "teams" and sec.has("TEAMS_WEBHOOK_URL"):
        return TeamsAlerter(store, sec)
    if channel == "email" and sec.has("SMTP_HOST"):
        return SmtpAlerter(store, sec, recipients)
    if channel == "teams":
        why = "ALERT_CHANNEL is teams but TEAMS_WEBHOOK_URL is not set"
    elif channel == "email":
        why = "ALERT_CHANNEL is email but SMTP_HOST is not set"
    else:
        why = f"unknown ALERT_CHANNEL {channel!r}"
    return RecordingAlerter(store, undelivered_reason=why)
