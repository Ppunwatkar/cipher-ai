# Security Policy

CIPHER AI handles user accounts, uploaded documents and API keys, so security reports are welcome and taken seriously.

## Reporting a vulnerability

Please do **not** open a public issue for a security problem.

- Use GitHub's **Report a vulnerability** button on the repository's Security tab (private advisory), or
- Email the maintainer at the address on the GitHub profile `Ppunwatkar`.

Include what you found, how to reproduce it, and the impact. You will get a first reply within 7 days. Please give a reasonable time to fix before disclosing publicly.

## What counts as a vulnerability

- Reading or changing another user's chats, documents, notes or account
- Logging in without the right password, or bypassing the login requirement
- Making the server fetch private or internal addresses (SSRF)
- Leaking API keys, session secrets or password hashes
- Running code on the server, or injecting script into pages (XSS)

## What does not count

- AI answers that are wrong or incomplete (report these as normal issues)
- Missing API keys for optional threat-intel services
- Rate limiting working as designed
- Problems that need a modified copy of the code or an already-compromised server

## Security model (short version)

- Passwords are stored as bcrypt hashes. Sessions are signed cookies; changing a password version invalidates old sessions.
- Chat, upload, tool and memory routes require login and are rate limited per user. Requests that change data must come from CIPHER's own pages (Origin check), on top of SameSite cookies.
- Failed logins are counted per email and per network address, so a stranger cannot lock you out. Unknown emails and wrong passwords take the same time and give the same message.
- Uploads accept only PDF, TXT and DOCX, are limited to 25 files per account, and the raw file is deleted after its text is saved.
- DNS and WHOIS lookups accept only public-looking domain names.
- Website-fetching tools refuse private, loopback and link-local addresses, including after redirects.
- Uploaded files are limited in size and only the base file name is used.
- The password checker sends only the first 5 characters of a SHA-1 hash to the Pwned Passwords service (k-anonymity). The password itself is never sent there and is never stored.
- The Scam Checker and other AI features send the text you paste to the configured AI providers (Groq, optionally OpenRouter). Do not paste secrets.
- Responses carry a Content-Security-Policy and other protective headers.

## Known limitations

- The page still loads Tailwind from a CDN, so the policy must allow inline scripts.
- Rate-limit counters live in memory and reset when the server restarts.
- The fetch guard resolves a hostname and then requests it again, so a hostile DNS server could in theory change the answer in between.
