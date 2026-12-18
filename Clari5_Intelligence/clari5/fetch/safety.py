"""URL safety, page refusal checks, host limits and robots rules (architecture spec §7 Search and fetch).

Refuse sign-in pages, CAPTCHA, non-HTTPS, private network addresses and redirects to another site.
Never go around a refusal.
"""

from __future__ import annotations

import ipaddress
import re
import socket
import threading
import time
from dataclasses import dataclass
from typing import Callable
from urllib import robotparser
from urllib.parse import urlparse

SECOND_LEVEL = {"co", "com", "org", "gov", "ac", "net", "edu", "bank", "gob", "go", "or", "ne", "nic", "res", "mil"}


def host_of(url: str) -> str:
    return (urlparse(url).hostname or "").lower()


def site_of(host: str) -> str:
    """Registrable domain (eTLD+1) by a simple rule: example.co.uk, rbi.org.in, sbi.bank.in, fca.org.uk."""
    parts = host.lower().strip(".").split(".")
    if len(parts) >= 3 and len(parts[-1]) == 2 and parts[-2] in SECOND_LEVEL:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def same_site(a: str, b: str) -> bool:
    return site_of(host_of(a)) == site_of(host_of(b))


@dataclass(frozen=True)
class UrlCheck:
    ok: bool
    code: str = ""
    reason: str = ""


Resolver = Callable[[str], list[str]]


def system_resolver(host: str) -> list[str]:
    return list({ai[4][0] for ai in socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)})


def _private(ip: str) -> bool:
    a = ipaddress.ip_address(ip)
    return a.is_private or a.is_loopback or a.is_link_local or a.is_reserved or a.is_multicast or a.is_unspecified


def check_url(url: str, resolver: Resolver | None = system_resolver) -> UrlCheck:
    p = urlparse(url)
    if p.scheme != "https":
        return UrlCheck(False, "refused_url", "not HTTPS")
    host = (p.hostname or "").lower()
    if not host:
        return UrlCheck(False, "refused_url", "no host")
    try:
        ipaddress.ip_address(host)
        ips = [host]
    except ValueError:
        if host == "localhost" or host.endswith((".local", ".internal", ".localhost")):
            return UrlCheck(False, "refused_url", "private network address")
        ips = []
        if resolver is not None:
            try:
                ips = resolver(host)
            except OSError:
                return UrlCheck(False, "server_error", "host does not resolve")
    if any(_private(ip) for ip in ips):
        return UrlCheck(False, "refused_url", "private network address")
    return UrlCheck(True)


# ---- page refusals -----------------------------------------------------------

_SIGNIN_URL = re.compile(r"/(login|log-in|signin|sign-in|sso|auth|account/login|users/sign_in)\b", re.I)
_PASSWORD = re.compile(r"<input[^>]+type=[\"']?password", re.I)
_CAPTCHA = re.compile(
    r"(g-recaptcha|h-captcha|hcaptcha|cf-challenge|challenge-platform|verify you are (a )?human|are you a robot|captcha)",
    re.I,
)
# Paywall phrases are matched in the text a reader sees, never in scripts, CSS, class names or menu links:
# on the first live run (2026-12-14) 10 of 13 "paywalled" pages were free articles whose code merely
# contained the word "paywall" (CSS classes, "premiumPaywall":"false") or a "For Subscribers" menu link.
_PAYWALL_TEXT = re.compile(
    r"(subscribe (now )?to (continue|keep) reading|subscribe to (continue|read)|subscribers only|"
    r"for subscribers only|(log|sign) in to (continue|read)|to continue reading,? (please )?(subscribe|log in|sign in)|"
    r"this (article|story|content) is (available )?(only|exclusively )?(to|for) (subscribers|members|premium)|"
    r"already a subscriber\??\s*(log|sign) in|unlock (this|the full) (article|story))",
    re.I,
)
# schema.org paywall markup (used by publishers for search engines): the page says part of it is not free.
_NOT_FREE = re.compile(r"[\"']isAccessibleForFree[\"']\s*:\s*(false|[\"']false[\"'])", re.I)
_SCRIPT_STYLE = re.compile(r"(?is)<(script|style|noscript|nav|header|footer)\b[^>]*>.*?</\1\s*>")
_JSON_LD = re.compile(r"(?is)<script[^>]+application/ld\+json[^>]*>(.*?)</script\s*>")
_TAG = re.compile(r"<[^>]+>")


def visible_text(html: str) -> str:
    return re.sub(r"\s+", " ", _TAG.sub(" ", _SCRIPT_STYLE.sub(" ", html)))


# A page with this much visible text is an article, even if it also has a login box or a CAPTCHA widget
# (comment forms, newsletter pop-ups). Only short pages that are mostly a form or a challenge are refused.
_ARTICLE_WORDS = 250
_CAPTCHA_PHRASE = re.compile(r"verify you are (a )?human|are you a robot|checking your browser|"
                             r"complete the security check|press (and|&) hold", re.I)


def page_refusal(url: str, html: str) -> str | None:
    """``sign_in`` or ``captcha`` when the page is a sign-in or challenge page, else None. Never bypassed."""
    head = html[:300_000]
    text = visible_text(head)
    short = len(text.split()) < _ARTICLE_WORDS
    if _CAPTCHA_PHRASE.search(text) and short:
        return "captcha"
    if short and _CAPTCHA.search(head):
        return "captcha"
    path = urlparse(url).path + ("?" + urlparse(url).query if urlparse(url).query else "")
    if _SIGNIN_URL.search(path) and short:
        return "sign_in"
    if _PASSWORD.search(head) and short:
        return "sign_in"
    return None


def looks_like_teaser(html: str) -> bool:
    """True when the page shows only part of the article: a subscriber phrase in the visible text,
    or schema.org markup saying the page is not free to read."""
    head = html[:300_000]
    if any(_NOT_FREE.search(block) for block in _JSON_LD.findall(head)):
        return True
    return bool(_PAYWALL_TEXT.search(visible_text(head)))


# ---- host limiter ---------------------------------------------------------------


class HostLimiter:
    """At most ``total`` fetches at a time, ``per_host`` per host, and ``delay`` seconds between calls to a host."""

    def __init__(self, total: int = 4, per_host: int = 1, delay: float = 10.0,
                 sleep: Callable[[float], None] = time.sleep, monotonic: Callable[[], float] = time.monotonic):
        self._total = threading.Semaphore(total)
        self._per_host = per_host
        self._hosts: dict[str, threading.Semaphore] = {}
        self._last: dict[str, float] = {}
        self._lock = threading.Lock()
        self.delay = delay
        self.sleep = sleep
        self.monotonic = monotonic
        self.waits: list[float] = []

    def _host_sem(self, host: str) -> threading.Semaphore:
        with self._lock:
            if host not in self._hosts:
                self._hosts[host] = threading.Semaphore(self._per_host)
            return self._hosts[host]

    def __call__(self, host: str):
        limiter = self

        class _Slot:
            def __enter__(self_):
                limiter._host_sem(host).acquire()
                limiter._total.acquire()
                with limiter._lock:
                    last = limiter._last.get(host)
                wait = 0.0 if last is None else max(0.0, limiter.delay - (limiter.monotonic() - last))
                if wait > 0:
                    limiter.waits.append(wait)
                    limiter.sleep(wait)
                return self_

            def __exit__(self_, *exc):
                with limiter._lock:
                    limiter._last[host] = limiter.monotonic()
                limiter._total.release()
                limiter._host_sem(host).release()
                return False

        return _Slot()


# ---- robots -------------------------------------------------------------------------


class RobotsCache:
    """Caches robots.txt per site. ``fetch_text(url) -> str | None``; None means no robots file (allow)."""

    def __init__(self, fetch_text: Callable[[str], str | None], user_agent: str):
        self.fetch_text = fetch_text
        self.user_agent = user_agent
        self._cache: dict[str, robotparser.RobotFileParser] = {}
        self._lock = threading.Lock()

    def allowed(self, url: str) -> bool:
        p = urlparse(url)
        root = f"{p.scheme}://{p.netloc}"
        with self._lock:
            rp = self._cache.get(root)
        if rp is None:
            rp = robotparser.RobotFileParser()
            try:
                text = self.fetch_text(root + "/robots.txt")
            except Exception:
                text = None
            rp.parse((text or "").splitlines())
            with self._lock:
                self._cache[root] = rp
        return rp.can_fetch(self.user_agent, url)
