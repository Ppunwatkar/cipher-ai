import pytest

PAGES = ["/", "/landing", "/login", "/tools", "/knowledge", "/settings"]


@pytest.mark.parametrize("path", PAGES)
def test_pages_load_with_security_headers(client, path):
    r = client.get(path)
    assert r.status_code == 200
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert r.headers["x-content-type-options"] == "nosniff"


def test_no_guest_buttons_left(client):
    for path in ("/landing", "/login"):
        text = client.get(path).text.lower()
        assert "try as guest" not in text and "continue as guest" not in text


# ---- authentication ----
def test_signup_login_logout(client):
    body = {"name": "A", "email": "auth@example.com", "password": "secret-pass-1"}
    assert client.post("/signup", json=body).json()["ok"]
    assert client.post("/signup", json=body).json()["ok"] is False            # duplicate email
    client.post("/logout")
    assert client.post("/login", json={"email": body["email"], "password": "wrong"}).json()["ok"] is False
    assert client.post("/login", json={"email": body["email"], "password": body["password"]}).json()["ok"]
    assert client.get("/me").json()["ok"]


def test_password_too_short_rejected(client):
    r = client.post("/signup", json={"name": "A", "email": "short@example.com", "password": "123"})
    assert r.json()["ok"] is False


@pytest.mark.parametrize("path,body", [
    ("/chat", {"message": "hi"}), ("/tool/hash", {"text": "a"}), ("/tool/passgen", {"length": 20}),
    ("/intel/cve", {"keyword": "log4j"}), ("/memory/note", {"note": "x"}),
])
def test_protected_routes_need_login(client, path, body):
    r = client.post(path, json=body)
    assert r.json()["ok"] is False
    assert "log in" in r.json()["message"].lower()


# ---- tools ----
def test_hash_tool(user):
    client, _ = user
    r = client.post("/tool/hash", json={"text": "a", "mode": "md5"}).json()
    assert r["result"] == "0cc175b9c0f1b6a831c399e269772661"


def test_base64_roundtrip(user):
    client, _ = user
    enc = client.post("/tool/base64", json={"text": "hello", "mode": "encode"}).json()["result"]
    assert client.post("/tool/base64", json={"text": enc, "mode": "decode"}).json()["result"] == "hello"


def test_jwt_decode_does_not_claim_verification(user):
    client, _ = user
    token = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxIiwiZXhwIjoxfQ.sig"
    r = client.post("/tool/jwt", json={"text": token}).json()
    assert r["ok"] and r["payload"]["sub"] == "1" and r["expiry"] == "EXPIRED"


def test_ssrf_guard_blocks_private_addresses(user):
    client, _ = user
    for url in ("http://127.0.0.1", "http://localhost", "http://169.254.169.254/latest/meta-data", "http://10.0.0.1"):
        r = client.post("/tool/headers", json={"text": url}).json()
        assert r["ok"] is False and "public" in r["error"].lower()


# ---- password tools ----
def test_password_checker_flags_common_and_sequences(app_module):
    weak = app_module._password_check("password1")
    assert weak["strength"] == "Very Weak" and any("common" in f.lower() for f in weak["feedback"])
    run = app_module._password_check("Abcd1234!xyz")
    assert any("runs" in f for f in run["feedback"])


def test_password_checker_rewards_length(app_module):
    strong = app_module._password_check("t7#Kq9!vLm2@Rz8$Wp")
    assert strong["strength"] in ("Strong", "Very Strong")
    assert strong["entropy_bits"] > 90 and strong["breach_count"] is None


def test_password_checker_reports_breach(app_module, monkeypatch):
    monkeypatch.setattr(app_module, "pwned_count", lambda p: 12345)
    r = app_module._password_check("t7#Kq9!vLm2@Rz8$Wp")
    assert r["strength"] == "Very Weak" and "12,345" in r["feedback"][0]


def test_pwned_count_sends_only_hash_prefix(app_module, monkeypatch):
    import hashlib
    seen = {}
    full = hashlib.sha1(b"hunter2").hexdigest().upper()

    class R:
        status_code = 200
        text = f"0000000000000000000000000000000000A:1\r\n{full[5:]}:42\r\n"

    def fake_get(url, **kw):
        seen["url"] = url
        return R()
    monkeypatch.setattr(app_module.requests, "get", fake_get)
    assert app_module.REAL_PWNED("hunter2") == 42
    assert seen["url"].endswith("/range/" + full[:5])
    assert "hunter2" not in seen["url"] and full[5:] not in seen["url"]


def test_pwned_count_handles_outage(app_module, monkeypatch):
    def boom(*a, **k):
        raise OSError("offline")
    monkeypatch.setattr(app_module.requests, "get", boom)
    assert app_module.REAL_PWNED("anything") is None


def test_generator_options_and_randomness(app_module):
    a = app_module.generate_password(24)
    b = app_module.generate_password(24)
    assert a["password"] != b["password"] and len(a["password"]) == 24
    plain = app_module.generate_password(30, digits=False, symbols=False)["password"]
    assert plain.isalpha()
    assert len(app_module.generate_password(500)["password"]) == 64       # capped
    assert len(app_module.generate_password(1)["password"]) == 8          # raised to minimum


def test_generator_route(user):
    client, _ = user
    r = client.post("/tool/passgen", json={"length": 16}).json()
    assert r["ok"] and len(r["password"]) == 16 and "bits" in r["result"]
    assert client.post("/tool/passgen", json={"length": "abc"}).json()["ok"] is False


# ---- limits and isolation ----
def test_rate_limit_is_per_user(app_module, client):
    from fastapi.testclient import TestClient
    app_module.HITS.clear()
    a, b = TestClient(app_module.app), TestClient(app_module.app)
    a.post("/signup", json={"name": "A", "email": "rl-a@example.com", "password": "secret-pass-1"})
    b.post("/signup", json={"name": "B", "email": "rl-b@example.com", "password": "secret-pass-1"})
    for _ in range(25):
        last = a.post("/tool/hash", json={"text": "x"}).json()
    assert last["ok"] is False and "too many" in last["message"].lower()
    assert b.post("/tool/hash", json={"text": "x"}).json()["ok"] is True       # user B unaffected


def test_upload_uses_base_name_only(user):
    client, _ = user
    r = client.post("/upload", files={"file": ("../../evil.txt", b"hello world " * 50)}).json()
    assert r["ok"] and "/" not in r["message"].split(" ")[0]


def test_chats_are_private_between_users(app_module):
    from fastapi.testclient import TestClient
    a, b = TestClient(app_module.app), TestClient(app_module.app)
    app_module.HITS.clear()
    a.post("/signup", json={"name": "A", "email": "iso-a@example.com", "password": "secret-pass-1"})
    b.post("/signup", json={"name": "B", "email": "iso-b@example.com", "password": "secret-pass-1"})
    a.post("/chat", json={"message": "private question", "chat_id": "secret1"})
    assert b.get("/chats/secret1").json()["ok"] is False


# ---- motion layer ----
@pytest.mark.parametrize("path", PAGES)
def test_pages_load_motion_layer(client, path):
    html = client.get(path).text
    assert "/static/motion.css" in html and "/static/motion.js" in html


def test_static_assets_served(client):
    js = client.get("/static/motion.js")
    assert js.status_code == 200 and "prefers-reduced-motion" in js.text
    assert client.get("/static/motion.css").status_code == 200
    assert client.get("/static/logo.png").status_code == 200
    assert client.get("/static/../app.py").status_code in (404, 400)


def test_pages_are_briefly_cacheable_but_api_is_not(client):
    assert "max-age" in client.get("/tools").headers["cache-control"]
    assert "max-age" in client.get("/static/motion.js").headers["cache-control"]
    assert "cache-control" not in client.get("/me").headers or "max-age" not in client.get("/me").headers["cache-control"]


# ---- hardening added after the full audit ----
def test_cross_site_post_is_blocked(client):
    r = client.post("/signup", json={"name": "X", "email": "x@example.com", "password": "secret-pass-1"},
                    headers={"Origin": "https://evil.example"})
    assert r.status_code == 403 and r.json()["ok"] is False
    ok = client.post("/signup", json={"name": "X", "email": "x2@example.com", "password": "secret-pass-1"},
                     headers={"Origin": "http://testserver"})
    assert ok.json()["ok"] is True


def test_cross_site_delete_is_blocked(user):
    client, _ = user
    r = client.delete("/memory/clear", headers={"Origin": "https://evil.example"})
    assert r.status_code == 403


def test_signup_validates_email_and_password_length(client):
    bad_email = client.post("/signup", json={"name": "A", "email": "not-an-email", "password": "secret-pass-1"}).json()
    assert bad_email["ok"] is False and "email" in bad_email["message"].lower()
    short = client.post("/signup", json={"name": "A", "email": "short2@example.com", "password": "1234567"}).json()
    assert short["ok"] is False and "8" in short["message"]


def test_signup_handles_non_string_input(client):
    r = client.post("/signup", json={"name": 5, "email": ["a"], "password": {"x": 1}})
    assert r.status_code == 200 and r.json()["ok"] is False


def test_login_lockout_is_per_email_not_global(app_module, client):
    client.post("/signup", json={"name": "L", "email": "lock-a@example.com", "password": "secret-pass-1"})
    client.post("/logout")
    client.post("/signup", json={"name": "L", "email": "lock-b@example.com", "password": "secret-pass-1"})
    client.post("/logout")
    for _ in range(6):
        last = client.post("/login", json={"email": "lock-a@example.com", "password": "wrong-password"}).json()
    assert "too many" in last["message"].lower()
    other = client.post("/login", json={"email": "lock-b@example.com", "password": "secret-pass-1"}).json()
    assert other["ok"] is True


def test_unknown_email_and_wrong_password_look_the_same(client):
    a = client.post("/login", json={"email": "nobody@example.com", "password": "whatever-1"}).json()
    client.post("/signup", json={"name": "L", "email": "same@example.com", "password": "secret-pass-1"})
    client.post("/logout")
    b = client.post("/login", json={"email": "same@example.com", "password": "whatever-1"}).json()
    assert a["message"] == b["message"] == "Wrong email or password."


def test_jwt_tool_reads_tokens_with_bad_signature(user):
    client, _ = user
    r = client.post("/tool/jwt", json={"text": "Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.x"}).json()
    assert r["ok"] and r["payload"] == {"sub": "1"} and r["expiry"] == "No exp claim"


def test_jwt_tool_flags_unsigned_tokens_and_rejects_junk(user):
    client, _ = user
    import base64, json as j
    enc = lambda d: base64.urlsafe_b64encode(j.dumps(d).encode()).decode().rstrip("=")
    r = client.post("/tool/jwt", json={"text": f"{enc({'alg': 'none'})}.{enc({'a': 1})}."}).json()
    assert r["ok"] and any("none" in w for w in r["warnings"])
    for junk in ("hello", "a.b.c", "....", "eyJ.eyJ.x"):
        out = client.post("/tool/jwt", json={"text": junk}).json()
        assert out["ok"] is False and out["error"] != "Something went wrong. Please try again."


@pytest.mark.parametrize("bad", ["localhost", "10.0.0.1", "metadata.google.internal", "a b", "http://", "server.local", "x"])
def test_dns_and_whois_refuse_non_public_names(user, bad):
    client, _ = user
    for path in ("/tool/dns", "/tool/whois"):
        r = client.post(path, json={"text": bad}).json()
        assert r["ok"] is False and "domain" in r["error"].lower()


def test_clean_domain_accepts_normal_input(app_module):
    assert app_module._clean_domain("https://Example.com/path?x=1") == "example.com"
    assert app_module._clean_domain("sub.example.co.uk") == "sub.example.co.uk"


def test_upload_rejects_unsupported_types_and_hidden_names(user):
    client, _ = user
    for name in ("run.exe", ".htaccess", "page.html", "noext"):
        r = client.post("/upload", files={"file": (name, b"x" * 100)}).json()
        assert r["ok"] is False and "PDF, TXT and DOCX" in r["message"]


def test_upload_works_and_leaves_no_file_on_disk(user, app_module):
    import os
    client, _ = user
    r = client.post("/upload", files={"file": ("notes.txt", b"CIPHER keeps notes about phishing. " * 40)}).json()
    assert r["ok"] is True
    leftovers = [f for _, _, fs in os.walk(app_module.UPLOAD_DIR) for f in fs if f == "notes.txt"]
    assert leftovers == []
    assert "notes.txt" in client.get("/books").json()["books"]


def test_upload_document_cap(user, app_module, monkeypatch):
    client, _ = user
    monkeypatch.setattr(app_module, "MAX_DOCS_PER_USER", 2)
    for i in range(2):
        assert client.post("/upload", files={"file": (f"d{i}.txt", b"some readable text here " * 20)}).json()["ok"]
    r = client.post("/upload", files={"file": ("d9.txt", b"some readable text here " * 20)}).json()
    assert r["ok"] is False and "up to 2" in r["message"]


def test_image_endpoint_rejects_non_images(user):
    client, _ = user
    r = client.post("/analyze-image", files={"file": ("x.txt", b"hello", "text/plain")}).json()
    assert r["ok"] is False and "image" in r["error"].lower()


def test_memory_eviction_drops_old_entries(app_module):
    import time
    app_module.session_memory.clear()
    app_module.add_to_memory("old", "user", "hi")
    app_module.session_memory["old"]["last_updated"] = time.time() - 7 * 3600
    app_module.add_to_memory("new", "user", "hi")
    app_module.evict_old_memory()
    assert "old" not in app_module.session_memory and "new" in app_module.session_memory


def test_scrub_removes_api_keys(app_module, monkeypatch):
    monkeypatch.setattr(app_module, "SHODAN_API_KEY", "super-secret-key-123")
    assert "super-secret" not in app_module.scrub("GET https://api.shodan.io/x?key=super-secret-key-123 failed")


def test_permissions_policy_header(client):
    h = client.get("/").headers
    assert "camera=()" in h["permissions-policy"] and h["cross-origin-opener-policy"] == "same-origin"
