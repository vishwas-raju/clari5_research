import threading

from clari5.fetch.safety import HostLimiter, RobotsCache, check_url, looks_like_teaser, page_refusal, same_site, site_of


def public(host):
    return ["93.184.216.34"]


def test_https_only():
    c = check_url("http://www.rbi.org.in/x", public)
    assert not c.ok and c.code == "refused_url" and c.reason == "not HTTPS"
    assert check_url("https://www.rbi.org.in/x", public).ok


def test_private_addresses_refused():
    assert not check_url("https://10.0.0.5/x", public).ok
    assert not check_url("https://127.0.0.1/x", public).ok
    assert not check_url("https://localhost/x", public).ok
    assert not check_url("https://intranet.example.com/", lambda h: ["192.168.1.4"]).ok
    assert not check_url("https://[::1]/x", public).ok


def test_site_rules():
    assert site_of("www.rbi.org.in") == "rbi.org.in"
    assert site_of("news.bbc.co.uk") == "bbc.co.uk"
    assert site_of("sbi.bank.in") == "sbi.bank.in"
    assert site_of("press.feedzai.com") == "feedzai.com"
    assert same_site("https://www.rbi.org.in/a", "https://rbi.org.in/b")
    assert not same_site("https://www.rbi.org.in/a", "https://evil.example.com/b")


def test_sign_in_and_captcha_detected():
    assert page_refusal("https://x.com/login?next=/a", "<html>Please log in</html>") == "sign_in"
    assert page_refusal("https://x.com/a", "<form><input type='password' name=p></form>") == "sign_in"
    assert page_refusal("https://x.com/a", "<div class='g-recaptcha'></div>Verify you are human") == "captcha"
    article = "<p>" + "word " * 600 + "</p>"
    assert page_refusal("https://x.com/a", article) is None
    assert looks_like_teaser("<p>Subscribe to continue reading</p>")


def test_host_limiter_delay_and_one_per_host():
    t = [0.0]
    slept = []

    def sleep(s):
        slept.append(s)
        t[0] += s

    lim = HostLimiter(total=4, per_host=1, delay=10, sleep=sleep, monotonic=lambda: t[0])
    with lim("a.org"):
        pass
    t[0] += 3
    with lim("a.org"):
        pass
    assert slept == [7.0]
    with lim("b.org"):
        pass
    assert slept == [7.0]  # other host: no wait


def test_host_limiter_total_concurrency():
    lim = HostLimiter(total=2, per_host=1, delay=0)
    active, peak, lock = [0], [0], threading.Lock()
    barrier = threading.Event()

    def work(h):
        with lim(h):
            with lock:
                active[0] += 1
                peak[0] = max(peak[0], active[0])
            barrier.wait(0.05)
            with lock:
                active[0] -= 1

    ts = [threading.Thread(target=work, args=(f"h{i}.org",)) for i in range(6)]
    [x.start() for x in ts]
    [x.join() for x in ts]
    assert peak[0] <= 2


def test_robots():
    robots = {"https://a.org/robots.txt": "User-agent: *\nDisallow: /private/\n"}
    rc = RobotsCache(lambda u: robots.get(u), "Clari5")
    assert rc.allowed("https://a.org/news/1")
    assert not rc.allowed("https://a.org/private/x")
    assert rc.allowed("https://b.org/anything")  # no robots file


def test_article_with_login_box_or_captcha_widget_is_not_refused():
    """Regression (first live run, 2026-12-14): 107 pages were refused as sign_in, many of them free articles
    with a login pop-up or a reCAPTCHA comment form."""
    article = "<p>" + "word " * 600 + "</p>"
    assert page_refusal("https://x.com/a", article + "<form><input type='password' name=p></form>") is None
    assert page_refusal("https://x.com/a", article + "<script src='https://www.google.com/recaptcha/api.js'></script>") is None
    assert page_refusal("https://x.com/news/authority-fines-bank", article) is None
    assert page_refusal("https://x.com/login", article) is None
