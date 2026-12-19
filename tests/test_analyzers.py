import pytest
from analyzers import analyze_email_headers, analyze_url, lookalike_brand, registrable

GOOD = """Received: from mail-sor-f41.google.com (mail-sor-f41.google.com [209.85.220.41])
 by mx.example.org with ESMTPS; Tue, 15 Dec 2026 10:00:00 +0000
Authentication-Results: mx.example.org; spf=pass smtp.mailfrom=google.com; dkim=pass header.d=google.com; dmarc=pass header.from=google.com
DKIM-Signature: v=1; a=rsa-sha256; d=google.com; s=20230601; b=abc
Return-Path: <noreply@google.com>
From: Google <noreply@google.com>
Subject: Security alert
"""

PHISH = """Received: from mail.evil-host.ru (unknown [185.220.101.5])
 by mx.example.org with SMTP; Tue, 15 Dec 2026 09:00:00 +0000
Authentication-Results: mx.example.org; spf=fail smtp.mailfrom=evil-host.ru; dkim=none; dmarc=fail header.from=paypa1-secure.ru
Return-Path: <bounce@evil-host.ru>
Reply-To: collect@gmail.com
From: "PayPal Support support@paypal.com" <alerts@paypa1-secure.ru>
Subject: URGENT: verify your account immediately
"""


def ids(result, level=None):
    return {f["id"] for f in result["findings"] if level is None or f["level"] == level}


def test_legitimate_email_has_no_strong_warnings():
    r = analyze_email_headers(GOOD)
    assert r["ok"] and r["verdict"] == "low" and r["risk"] < 25
    assert {"spf", "dkim", "dmarc"} <= ids(r, "good")
    assert r["from"]["address"] == "noreply@google.com"


def test_phishing_email_is_flagged_with_reasons():
    r = analyze_email_headers(PHISH)
    assert r["verdict"] == "dangerous" and r["risk"] >= 60
    assert {"spf", "dmarc", "display_name", "brand"} <= ids(r, "bad")
    assert {"reply_to", "return_path"} <= ids(r, "warn")
    assert "urgency" in ids(r)
    assert all(f["teach"] for f in r["findings"] if f["level"] in ("bad", "warn") and f["id"] != "dkim")
    assert r["hops"] and r["hops"][0]["ip"] == "185.220.101.5"


def test_email_rejects_non_headers_with_help():
    r = analyze_email_headers("hello, please pay me")
    assert r["ok"] is False and "Show original" in r["error"]


def test_email_survives_garbage_and_huge_input():
    assert analyze_email_headers("")["ok"] is False
    assert analyze_email_headers("From: \x00\x01 <<<>>>\n" * 5000)["ok"] in (True, False)
    assert analyze_email_headers("From: a@b.co\n" + "X-Junk: " + "a" * 500_000)["ok"] is True


def test_email_handles_whole_message_and_unicode_names():
    r = analyze_email_headers(GOOD + "\nBody text here\nFrom: fake@x.com\n")
    assert r["ok"] and r["from"]["address"] == "noreply@google.com"
    r = analyze_email_headers("From: =?utf-8?b?w4TDtsO8?= <a@xn--e1afmkfd.xn--p1ai>\nReceived: from a by b; Tue, 1 Jan 2030 00:00:00 +0000\n")
    assert "punycode" in ids(r, "bad")


def test_quiz_uses_only_honest_answers():
    r = analyze_email_headers(PHISH)
    q = r["quiz"]
    assert q and len(q["options"]) >= 3 and 0 <= q["answer"] < len(q["options"])
    from analyzers import EMAIL_CHECKS
    correct = q["options"][q["answer"]]
    flagged_labels = {EMAIL_CHECKS[f["id"]] for f in r["findings"] if f["level"] in ("bad", "warn") and f["id"] in EMAIL_CHECKS}
    assert correct in flagged_labels
    wrong = [o for i, o in enumerate(q["options"]) if i != q["answer"]]
    assert not (set(wrong) & flagged_labels)           # no flagged item can be a "wrong" answer
    assert analyze_email_headers(PHISH)["quiz"] == q   # same input, same question


@pytest.mark.parametrize("url,expected", [
    ("http://paypal.com.secure-login.evil.ru/verify", {"brand"}),
    ("https://paypa1.com/login", {"brand"}),
    ("http://bank.com@evil.example/", {"userinfo"}),
    ("http://192.168.1.5/login", {"ip_host"}),
    ("https://xn--pypal-4ve.com", {"punycode"}),
    ("https://a.b.c.d.example.xyz/", {"subdomains", "tld"}),
])
def test_bad_links_are_caught(url, expected):
    r = analyze_url(url)
    assert r["ok"] and expected <= ids(r, "bad") | ids(r, "warn")
    assert r["verdict"] in ("suspicious", "dangerous")


@pytest.mark.parametrize("url", ["https://www.google.com/search?q=cats", "https://accounts.google.com/signin",
                                 "https://groups.google.com/forum", "https://www.amazon.in/dp/123", "https://github.com/a/b"])
def test_normal_links_are_not_flagged(url):
    r = analyze_url(url)
    assert r["ok"] and r["verdict"] == "low", (url, [(f["id"], f["level"]) for f in r["findings"] if f["level"] != "good"])


def test_link_without_scheme_and_unsafe_schemes():
    assert analyze_url("example.com/path")["ok"]
    for bad in ("javascript:alert(1)", "data:text/html,<script>1</script>", "file:///etc/passwd", "ftp://x.com"):
        r = analyze_url(bad)
        assert r["ok"] is False


def test_link_with_host_and_port_without_scheme():
    r = analyze_url("example.com:8080/x")
    assert r["ok"] and "port" in ids(r, "warn")


def test_redirect_chain_is_judged_by_destination():
    r = analyze_url("https://bit.ly/abc", ["https://bit.ly/abc", "https://paypal.com.evil.ru/login"])
    assert r["ok"] and "shortener" in ids(r) and r["verdict"] in ("suspicious", "dangerous")
    assert any(f["title"].startswith("Destination:") for f in r["findings"])
    same = analyze_url("https://example.com/a", ["https://example.com/a", "https://example.com/b"])
    assert "redirect" in ids(same, "good")


def test_registrable_and_brand_helpers():
    assert registrable("mail.example.co.uk") == "example.co.uk" and registrable("a.b.example.com") == "example.com"
    assert lookalike_brand("accounts.google.com") is None and lookalike_brand("paypal.com") is None
    assert lookalike_brand("groups.google.com") is None
    assert lookalike_brand("rnicrosoft.com") == ("microsoft", "typo")


# ---- routes ----
def test_routes_need_login(client):
    for path, body in (("/tool/email", {"text": GOOD}), ("/tool/link", {"url": "https://example.com"})):
        assert client.post(path, json=body).json()["ok"] is False


def test_email_route(user):
    client, _ = user
    r = client.post("/tool/email", json={"text": PHISH}).json()
    assert r["ok"] and r["verdict"] == "dangerous"


def test_link_route_does_not_trace_private_addresses(user, app_module, monkeypatch):
    client, _ = user
    calls = []
    monkeypatch.setattr(app_module.requests, "get", lambda *a, **k: calls.append(a) or (_ for _ in ()).throw(AssertionError("must not fetch")))
    r = client.post("/tool/link", json={"url": "http://127.0.0.1:8000/admin"}).json()
    assert r["ok"] and "ip_host" in {f["id"] for f in r["findings"] if f["level"] == "bad"}
    assert calls == []


def test_link_route_follows_redirects_hop_by_hop(user, app_module, monkeypatch):
    client, _ = user
    monkeypatch.setattr(app_module, "_assert_public", lambda url: None)

    class Resp:
        def __init__(self, loc=None):
            self.headers = {"location": loc} if loc else {}
            self.is_redirect = bool(loc)
        def close(self): pass
    chain = {"https://bit.ly/x": "https://mid.example.net/r", "https://mid.example.net/r": "https://paypal.com.evil.ru/login"}
    monkeypatch.setattr(app_module.requests, "get", lambda url, **k: Resp(chain.get(url)))
    r = client.post("/tool/link", json={"url": "https://bit.ly/x"}).json()
    assert r["hops"] == ["https://bit.ly/x", "https://mid.example.net/r", "https://paypal.com.evil.ru/login"]
    assert r["verdict"] in ("suspicious", "dangerous")


def test_link_route_stops_when_a_hop_is_private(user, app_module, monkeypatch):
    client, _ = user
    seen = []
    def fake_public(url):
        seen.append(url)
        if "169.254" in url:
            raise ValueError("That address is not a public website.")
    class Resp:
        headers = {"location": "http://169.254.169.254/latest/meta-data"}
        is_redirect = True
        def close(self): pass
    monkeypatch.setattr(app_module, "_assert_public", fake_public)
    monkeypatch.setattr(app_module.requests, "get", lambda url, **k: Resp())
    r = client.post("/tool/link", json={"url": "https://bit.ly/evil"}).json()
    assert r["ok"] and "not followed" in r.get("note", "")
    assert all("169.254" not in u or u == seen[-1] for u in seen)
