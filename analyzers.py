"""Deterministic analyzers for CIPHER's teaching tools: email headers and links.

Everything here is pure Python with no network access, so it is fast, free, and easy to test.
Each finding explains what was seen (detail) and how to spot it next time (teach).
The network step for following link redirects lives in app.py, behind the SSRF guard.
"""
import hashlib
import ipaddress
import random
import re
from email import message_from_string
from email.header import decode_header, make_header
from email.utils import parseaddr
from urllib.parse import urlparse

# ── shared helpers ──────────────────────────────────────────────────────────

BRANDS = {
    # brand word -> real registrable domains
    "paypal": {"paypal.com"}, "amazon": {"amazon.com", "amazon.in", "amazon.co.uk", "amazonaws.com"},
    "microsoft": {"microsoft.com", "live.com", "office.com", "outlook.com", "microsoftonline.com"},
    "google": {"google.com", "gmail.com", "googlemail.com", "youtube.com"}, "apple": {"apple.com", "icloud.com"},
    "netflix": {"netflix.com"}, "facebook": {"facebook.com", "facebookmail.com", "fb.com"},
    "instagram": {"instagram.com"}, "whatsapp": {"whatsapp.com"}, "linkedin": {"linkedin.com"},
    "hdfc": {"hdfcbank.com", "hdfcbank.net"}, "icici": {"icicibank.com"}, "sbi": {"sbi.co.in", "onlinesbi.sbi", "sbicard.com"},
    "axis": {"axisbank.com"}, "paytm": {"paytm.com"}, "phonepe": {"phonepe.com"}, "flipkart": {"flipkart.com"},
    "irctc": {"irctc.co.in"}, "dhl": {"dhl.com"}, "fedex": {"fedex.com"}, "ups": {"ups.com"},
}
SHORTENERS = {"bit.ly", "tinyurl.com", "t.co", "goo.gl", "ow.ly", "is.gd", "buff.ly", "rebrand.ly", "cutt.ly",
              "shorturl.at", "tiny.cc", "rb.gy", "lnkd.in", "wa.me", "s.id", "t.ly", "bl.ink"}
RISKY_TLDS = {"zip", "mov", "xyz", "top", "tk", "ml", "ga", "cf", "gq", "click", "support", "work", "rest",
              "country", "icu", "buzz", "cyou", "cfd", "sbs", "monster", "quest", "cam"}
TWO_PART_TLDS = {"co.uk", "co.in", "com.au", "org.in", "ac.in", "gov.in", "net.in", "nic.in", "com.br", "co.jp",
                 "co.za", "com.sg", "com.mx", "org.uk", "ac.uk", "gov.uk", "co.nz", "res.in"}
LOOKALIKE = str.maketrans({"0": "o", "1": "l", "3": "e", "5": "s", "$": "s", "@": "a"})


def registrable(host: str) -> str:
    """The part of a hostname you actually register (example.co.uk, not mail.example.co.uk). Simple on purpose."""
    labels = [l for l in (host or "").lower().strip(".").split(".") if l]
    if len(labels) <= 2:
        return ".".join(labels)
    return ".".join(labels[-3:]) if ".".join(labels[-2:]) in TWO_PART_TLDS else ".".join(labels[-2:])


def _lev(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def _normalise(label: str) -> str:
    return label.lower().translate(LOOKALIKE).replace("rn", "m").replace("vv", "w")


BRAND_SUFFIX_WORDS = ("secure", "login", "verify", "support", "help", "account", "update", "pay", "bank", "service",
                      "alert", "kyc", "refund", "care", "online", "id")


def lookalike_brand(host: str):
    """Returns (brand, kind) if the host imitates a brand it does not own, else None.
    kind is 'embedded' (paypal.com.evil.ru, paypal-secure.com) or 'typo' (paypa1.com).
    Matches whole words only, so groups.google.com is not mistaken for the brand UPS."""
    reg = registrable(host)
    labels = host.lower().split(".")
    n = len(reg.split("."))
    sub_tokens = {t for l in labels[:-n] for t in re.split(r"[-_]", l)}
    sld = reg.split(".")[0]
    sld_tokens = re.split(r"[-_]", sld)
    for brand, real in BRANDS.items():
        if reg in real:
            continue
        if brand in sub_tokens:
            return brand, "embedded"
        if len(sld_tokens) > 1 and brand in sld_tokens:
            return brand, "embedded"
        if sld.startswith(brand) and sld[len(brand):] in BRAND_SUFFIX_WORDS:
            return brand, "embedded"
        norm = _normalise(sld)
        if sld != brand and (norm == brand or (len(brand) >= 5 and _lev(norm, brand) <= 1)):
            return brand, "typo"
    return None


def _f(fid, level, title, detail, teach=""):
    return {"id": fid, "level": level, "title": title, "detail": detail, "teach": teach}


# What each check looks for, phrased as a warning sign. Used to write the quiz.
EMAIL_CHECKS = {
    "spf": "The sender's server is not authorised for the From domain (SPF fail)",
    "dkim": "The message signature is missing or broken (DKIM)",
    "dmarc": "The sender's own domain policy rejects this message (DMARC fail)",
    "reply_to": "Replies go to a different domain than the sender",
    "return_path": "The hidden bounce address belongs to a different domain",
    "display_name": "The display name shows an email address from another domain",
    "brand": "A famous brand name is used but the domain is not theirs",
    "punycode": "The sender's domain uses look-alike (non-English) characters",
    "dkim_align": "The signature was made by a different domain than the sender",
}
LINK_CHECKS = {
    "https": "The link does not use HTTPS",
    "ip_host": "The link uses a raw number address instead of a name",
    "userinfo": "The link has an @ sign that hides the real destination",
    "punycode": "The domain uses look-alike (non-English) characters",
    "brand": "A famous brand name is used but the domain is not theirs",
    "subdomains": "The domain has an unusual number of parts",
    "tld": "The ending of the domain is common in scams",
    "keywords": "The address pushes you to log in or verify",
    "port": "The link uses an unusual port",
    "redirect": "The link ends on a different site than it started",
    "long": "The address is unusually long or full of hyphens",
}


def _score(findings):
    pts = sum({"bad": 30, "warn": 13}.get(f["level"], 0) for f in findings)
    return min(100, pts)


def _verdict(score):
    if score >= 60:
        return "dangerous", "Likely dangerous"
    if score >= 25:
        return "suspicious", "Suspicious"
    return "low", "No strong warning signs"


def summary_text(out: dict) -> str:
    lines = [f"{out['verdict_label']} (risk {out['risk']} of 100)"]
    if out.get("kind") == "email":
        lines.append(f"From: {out['from']['name']} <{out['from']['address']}>  Subject: {out['subject']}")
    else:
        lines.append(f"Link: {out['url']}")
        if len(out.get("hops", [])) > 1:
            lines.append("Redirects: " + " -> ".join(out["hops"]))
    for f in out["findings"]:
        if f["level"] in ("bad", "warn"):
            lines.append(f"- [{'WARNING' if f['level'] == 'bad' else 'CAUTION'}] {f['title']}: {f['detail']}")
    lines.append(out["caveat"])
    return "\n".join(lines)


def make_quiz(findings, checks, seed_text):
    """One question: which of these is a real warning sign in the thing you just checked?
    Wrong answers are checks that did NOT flag anything here (they passed or did not apply), so every question is honest."""
    flagged_ids = {f["id"] for f in findings if f["level"] in ("bad", "warn")}
    flagged = [f for f in findings if f["id"] in flagged_ids and f["id"] in checks]
    pool = sorted(cid for cid in checks if cid not in flagged_ids)
    if not flagged or len(pool) < 2:
        return None
    rng = random.Random(int(hashlib.sha256(seed_text.encode("utf-8", "replace")).hexdigest()[:12], 16))
    right = sorted(flagged, key=lambda f: f["level"] != "bad")[0]
    wrong = rng.sample(pool, min(3, len(pool)))
    options = [{"label": checks[right["id"]], "ok": True}] + [{"label": checks[w], "ok": False} for w in wrong]
    rng.shuffle(options)
    return {"question": "Which of these is a real warning sign in this one?",
            "options": [o["label"] for o in options],
            "answer": next(i for i, o in enumerate(options) if o["ok"]),
            "explain": right["teach"] or right["detail"]}


# ── email headers ───────────────────────────────────────────────────────────

URGENT_WORDS = ("urgent", "immediately", "suspended", "verify your", "confirm your", "final notice", "action required",
                "password expire", "locked", "unusual activity", "kyc", "refund", "winner", "prize")
IP_RE = re.compile(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w.])|\[([0-9a-fA-F:]{3,39})\]")


def _decoded(value) -> str:
    try:
        return str(make_header(decode_header(str(value or ""))))
    except Exception:
        return str(value or "")


def _domain(addr: str) -> str:
    return addr.rsplit("@", 1)[1].strip().strip(">").lower() if "@" in addr else ""


def _public_ip(text: str):
    for m in IP_RE.finditer(text or ""):
        raw = m.group(1) or m.group(0)
        try:
            ip = ipaddress.ip_address(raw)
            if ip.is_global:
                return str(ip)
        except ValueError:
            continue
    return None


def analyze_email_headers(raw: str) -> dict:
    raw = (raw or "").replace("\r\n", "\n").strip()
    if len(raw) > 200_000:
        raw = raw[:200_000]
    # Accept pasted whole emails: keep only the header block
    raw = re.split(r"\n\s*\n", raw, maxsplit=1)[0]
    raw = re.sub(r"^From \S+.*\n", "", raw)
    msg = message_from_string(raw)
    if not msg.get("From") and not msg.get("Received") and not msg.get("Authentication-Results"):
        return {"ok": False, "error": "These do not look like email headers. In Gmail open the email, choose ⋮ then "
                                      "Show original, and copy everything above the message text. In Outlook use "
                                      "File, Properties, Internet headers."}
    findings, hops = [], []
    from_name, from_addr = parseaddr(_decoded(msg.get("From")))
    from_dom = _domain(from_addr)
    from_reg = registrable(from_dom)
    auth = " ".join(_decoded(v) for v in msg.get_all("Authentication-Results", []))
    rspf = _decoded(msg.get("Received-SPF")).split(" ")[0].lower() if msg.get("Received-SPF") else ""

    def result(mech):
        m = re.search(rf"\b{mech}=([a-z]+)", auth, re.I)
        return m.group(1).lower() if m else ""

    spf, dkim, dmarc = result("spf") or rspf, result("dkim"), result("dmarc")
    seen_auth = bool(auth or rspf)
    t_auth = ("These results are written by the receiving mail server. Only trust the top-most "
              "Authentication-Results line, because a scammer can add fake ones lower down.")

    for fid, label, val in (("spf", "SPF", spf), ("dkim", "DKIM", dkim), ("dmarc", "DMARC", dmarc)):
        what = {"spf": "checks that the server that sent the mail is allowed to send for the From domain",
                "dkim": "checks a digital signature, proving the message was not changed and was signed by the domain",
                "dmarc": "tells the receiver what to do when SPF and DKIM do not line up with the From address"}[fid]
        if val == "pass":
            findings.append(_f(fid, "good", f"{label} passed", f"{label} {what}. It passed.", t_auth))
        elif val in ("fail", "permerror", "temperror") or (fid == "spf" and val == "softfail"):
            lvl = "warn" if val == "softfail" else "bad"
            findings.append(_f(fid, lvl, f"{label} {val}", f"{label} {what}. Result: {val}.",
                               f"A {label} failure means the sender could not prove it is who it claims to be. "
                               "Real banks and shops almost always pass."))
        elif val:
            findings.append(_f(fid, "info" if fid == "dmarc" else "warn", f"{label} result: {val}",
                               f"{label} {what}. The result was '{val}', so nothing was proven.", t_auth))
        elif not seen_auth:
            findings.append(_f(fid, "info", f"{label} not shown", "No authentication results were in the pasted "
                               "headers, so this cannot be judged.", "Copy the full original headers, not just the top lines."))
        else:
            findings.append(_f(fid, "warn" if fid != "dmarc" else "info", f"No {label} result",
                               f"The headers do not include a {label} result.", t_auth))

    # DKIM domain vs From domain
    dk_dom = ""
    m = re.search(r"\bd=([^;\s]+)", _decoded(msg.get("DKIM-Signature")))
    if m:
        dk_dom = m.group(1).lower()
    if dk_dom and from_reg:
        if registrable(dk_dom) != from_reg:
            findings.append(_f("dkim_align", "warn", "Signed by a different domain",
                               f"The signature belongs to {dk_dom}, but the From address is {from_dom}.",
                               "Mailing services sign on a company's behalf, so this can be normal, but scammers abuse it. "
                               "Check that the From domain is really the company you expect."))
        else:
            findings.append(_f("dkim_align", "good", "Signature matches the sender", f"Signed by {dk_dom}.", ""))

    rt = parseaddr(_decoded(msg.get("Reply-To")))[1]
    if rt and from_reg and registrable(_domain(rt)) != from_reg:
        findings.append(_f("reply_to", "warn", "Replies go somewhere else",
                           f"The From address is {from_addr}, but replying would go to {rt}.",
                           "Phishers send from a spoofed address and set Reply-To to their own inbox. "
                           "Before replying, check the address your reply is actually going to."))
    elif from_reg:
        findings.append(_f("reply_to", "good", "Replies go to the sender", "No different Reply-To address.", ""))

    ret = parseaddr(_decoded(msg.get("Return-Path")))[1]
    if ret and from_reg and registrable(_domain(ret)) != from_reg:
        findings.append(_f("return_path", "warn", "Hidden bounce address differs",
                           f"Return-Path is {ret}, the From address is {from_addr}.",
                           "The Return-Path is the 'real' sender behind the scenes. A different domain is normal for "
                           "newsletters, but suspicious for a message that claims to be from a bank."))
    elif ret and from_reg:
        findings.append(_f("return_path", "good", "Bounce address matches", f"Return-Path is {ret}.", ""))

    # display name tricks
    if from_name and "@" in from_name:
        shown = re.search(r"[\w.+-]+@([\w.-]+)", from_name)
        if shown and registrable(shown.group(1).lower()) != from_reg:
            findings.append(_f("display_name", "bad", "Display name shows a different address",
                               f"It shows '{from_name}' but the real address is {from_addr}.",
                               "Mail apps often show only the display name. Anyone can type anything there, "
                               "so always tap the name to see the real address."))
    elif from_reg:
        findings.append(_f("display_name", "good", "Display name is plain", "It does not pretend to be an address.", ""))

    # look-alike characters and brand tricks
    if from_dom and (from_dom.startswith("xn--") or ".xn--" in from_dom or any(ord(c) > 127 for c in from_dom)):
        findings.append(_f("punycode", "bad", "Look-alike characters in the domain",
                           f"{from_dom} uses non-English characters that can imitate real letters.",
                           "A Cyrillic 'а' looks exactly like a Latin 'a'. Browsers show these as xn-- when risky."))
    elif from_dom:
        findings.append(_f("punycode", "good", "Domain uses ordinary letters", "", ""))
    brand_hit = lookalike_brand(from_dom) if from_dom else None
    shown_text = (from_name or "").lower()
    if brand_hit:
        findings.append(_f("brand", "bad", f"Imitates {brand_hit[0].title()}",
                           f"{from_dom} is not a {brand_hit[0].title()} domain but it looks like one.",
                           "Check the part just before the last dot. paypal.com.evil.ru belongs to evil.ru."))
    else:
        for brand, real in BRANDS.items():
            if brand in shown_text and from_reg not in real:
                findings.append(_f("brand", "bad", f"Claims to be {brand.title()}",
                                   f"The display name says '{from_name}' but the email comes from {from_dom}.",
                                   "Anyone can put a famous name in the display name. The domain is what counts."))
                break
        else:
            if from_dom:
                findings.append(_f("brand", "good", "No brand impersonation spotted", "", ""))

    subj = _decoded(msg.get("Subject"))
    hits = [w for w in URGENT_WORDS if w in subj.lower()]
    if hits:
        findings.append(_f("urgency", "info", "Pressure words in the subject", f"Words like: {', '.join(hits[:4])}.",
                           "Scams create urgency so you act before you think. Slow down and go to the real site yourself."))

    # relay path (Received headers are added top-down, so reverse for oldest first)
    for rec in reversed(msg.get_all("Received", [])):
        rec = " ".join(_decoded(rec).split())
        frm = re.search(r"from\s+(\S+)", rec, re.I)
        by = re.search(r"\bby\s+(\S+)", rec, re.I)
        when = rec.rsplit(";", 1)[1].strip() if ";" in rec else ""
        hops.append({"from": frm.group(1) if frm else "", "by": by.group(1) if by else "", "ip": _public_ip(rec) or "", "time": when})
    origin = next((h["ip"] for h in hops if h["ip"]), "")
    if hops:
        findings.append(_f("path", "info", f"Travelled through {len(hops)} mail server{'s' if len(hops) != 1 else ''}",
                           (f"The first public address in the chain is {origin}." if origin else
                            "No public address was recorded."),
                           "Read Received lines from the bottom up. The lowest one is closest to the real sender. "
                           "Lines above it were added by servers you can trust more."))

    score = _score(findings)
    key, label = _verdict(score)
    out = {"ok": True, "kind": "email", "verdict": key, "verdict_label": label, "risk": score,
           "from": {"name": from_name, "address": from_addr}, "subject": subj,
           "findings": findings, "hops": hops,
           "caveat": "This looks at technical signs only. A message can pass every check and still be a scam, "
                     "for example when sent from a hacked real account."}
    out["quiz"] = make_quiz(findings, EMAIL_CHECKS, raw)
    out["result"] = summary_text(out)
    return out


# ── links ───────────────────────────────────────────────────────────────────

KEYWORDS = ("login", "signin", "verify", "secure", "update", "account", "password", "otp", "kyc", "bank", "wallet",
            "confirm", "suspend", "billing", "reward", "claim")


def analyze_url(url: str, hops=None) -> dict:
    """hops: optional list of URLs seen while following redirects (first is the original, last is the destination)."""
    url = (url or "").strip()
    if not url:
        return {"ok": False, "error": "No link provided."}
    if "://" not in url:
        if re.match(r"^[a-z][a-z0-9+.-]*:", url, re.I) and not re.match(r"^[\w.-]+:\d+", url):
            return {"ok": False, "error": "Only web links (http or https) can be checked. Links that start with "
                                          "javascript: or data: can run code and should never be opened."}
        url = "http://" + url
    try:
        p = urlparse(url)
        host = (p.hostname or "").lower()
        port = p.port
    except ValueError:
        return {"ok": False, "error": "That link is not valid."}
    if p.scheme not in ("http", "https") or not host:
        return {"ok": False, "error": "Only web links (http or https) can be checked."}
    findings = []
    reg = registrable(host)
    if p.scheme == "https":
        findings.append(_f("https", "good", "Uses HTTPS", "The connection is encrypted.",
                           "HTTPS only means the connection is private. Scam sites use it too, so it does not prove a site is honest."))
    else:
        findings.append(_f("https", "warn", "Not encrypted (HTTP)", "Anything typed on this page can be read on the way.",
                           "Never enter a password or card number on an http:// page."))
    try:
        ipaddress.ip_address(host.strip("[]"))
        findings.append(_f("ip_host", "bad", "Raw number address", f"The link goes to {host} instead of a name.",
                           "Real companies use names. A number address is typical of throwaway phishing servers."))
        is_ip = True
    except ValueError:
        findings.append(_f("ip_host", "good", "Uses a normal name", "", ""))
        is_ip = False
    if p.username is not None:
        findings.append(_f("userinfo", "bad", "Hidden destination with @",
                           f"Everything before the @ ({p.username}) is ignored. The real site is {host}.",
                           "In http://bank.com@evil.com the browser goes to evil.com. Read the address after the @."))
    else:
        findings.append(_f("userinfo", "good", "No @ trick", "", ""))
    if host.startswith("xn--") or ".xn--" in host or any(ord(c) > 127 for c in host):
        findings.append(_f("punycode", "bad", "Look-alike characters", f"{host} can imitate a real name.",
                           "Type or search for the company's address yourself instead of following the link."))
    else:
        findings.append(_f("punycode", "good", "Ordinary letters in the domain", "", ""))
    hit = None if is_ip else lookalike_brand(host)
    if hit:
        brand, kind = hit
        findings.append(_f("brand", "bad", f"Imitates {brand.title()}",
                           (f"{brand.title()} appears in the address, but the site is really {reg}." if kind == "embedded" else
                            f"{host} is one character away from a real {brand.title()} name."),
                           "The real owner is the last two parts before the path: in paypal.com.evil.ru that is evil.ru."))
    elif not is_ip:
        findings.append(_f("brand", "good", "No brand impersonation spotted", "", ""))
    if not is_ip:
        extra = len(host.split(".")) - len(reg.split("."))
        if extra >= 3:
            findings.append(_f("subdomains", "warn", "Many parts in the domain", f"{host} has {extra} extra parts before {reg}.",
                               "Scammers stack words in front of their domain to bury it."))
        else:
            findings.append(_f("subdomains", "good", "Normal number of parts", "", ""))
        tld = host.rsplit(".", 1)[-1]
        if tld in RISKY_TLDS:
            findings.append(_f("tld", "warn", f".{tld} is common in scams", "This ending is cheap and heavily abused.",
                               "Not every .%s site is bad, but be extra careful with logins on them." % tld))
        else:
            findings.append(_f("tld", "good", "Ordinary domain ending", "", ""))
    path_q = (p.path + "?" + (p.query or "")).lower()
    if any(k in path_q for k in KEYWORDS) and not is_ip:
        found = [k for k in KEYWORDS if k in path_q][:3]
        findings.append(_f("keywords", "warn" if reg not in {r for rs in BRANDS.values() for r in rs} else "info",
                           "Pushes you to log in or verify", f"The address contains: {', '.join(found)}.",
                           "Go to the company's site or app yourself rather than through a link you were sent."))
    else:
        findings.append(_f("keywords", "good", "No pressure words in the address", "", ""))
    if port and port not in (80, 443):
        findings.append(_f("port", "warn", f"Unusual port {port}", "Normal sites use the default port.", ""))
    else:
        findings.append(_f("port", "good", "Standard port", "", ""))
    if len(url) > 120 or host.count("-") >= 3:
        findings.append(_f("long", "warn", "Long or hyphen-heavy address", f"{len(url)} characters, {host.count('-')} hyphens in the domain.",
                           "Long addresses hide the important part. Look only at the domain."))
    else:
        findings.append(_f("long", "good", "Reasonable length", "", ""))
    if host in SHORTENERS:
        findings.append(_f("shortener", "info", "Shortened link", f"{host} hides where the link really goes.",
                           "Preview a short link before opening it. This tool follows it safely for you."))
    if hops and len(hops) > 1:
        final = urlparse(hops[-1]).hostname or ""
        if registrable(final) != reg and host not in SHORTENERS:
            findings.append(_f("redirect", "warn", "Ends on a different site",
                               f"It starts at {host} but ends at {final}.", "Unexpected redirects are a common trick."))
        elif registrable(final) != reg:
            findings.append(_f("redirect", "info", "Where the short link leads", f"It ends at {final}.",
                               "Judge the destination, not the short link."))
        else:
            findings.append(_f("redirect", "good", "Stays on the same site", "", ""))
        # judge the destination too
        if registrable(final) != reg:
            sub = analyze_url(hops[-1])
            if sub.get("ok"):
                for f in sub["findings"]:
                    if f["level"] in ("bad", "warn") and f["id"] not in {x["id"] for x in findings if x["level"] in ("bad", "warn")}:
                        findings.append({**f, "title": "Destination: " + f["title"]})
    score = _score(findings)
    key, label = _verdict(score)
    out = {"ok": True, "kind": "link", "verdict": key, "verdict_label": label, "risk": score, "url": url,
           "host": host, "domain": reg, "hops": hops or [url], "findings": findings,
           "caveat": "These are address-based clues. A clean result does not prove a site is safe, and a brand-new "
                     "scam site can look perfectly normal."}
    out["quiz"] = make_quiz(findings, LINK_CHECKS, url)
    out["result"] = summary_text(out)
    return out
