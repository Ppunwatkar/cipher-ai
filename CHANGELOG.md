# Changelog

## Unreleased

### Security
- Password checker now estimates randomness, flags common passwords, repeats and keyboard runs, and checks the Pwned Passwords breach list with k-anonymity
- Rate limits are now per user per hour, with a looser shared cap, so one account cannot lock everyone out

### Security (full audit)
- Cross-site requests that change data are refused (Origin check)
- Login lockout is per email and network address instead of per email, so it cannot be used to lock someone out; unknown emails no longer answer faster than wrong passwords
- Signup checks email format, requires 8 or more characters, and is limited per network address instead of globally
- Uploads accept only PDF, TXT and DOCX, are capped at 25 files per account, and no longer leave a copy on the small disk; image analysis accepts images only
- Deleting a chat can no longer clear another user's conversation memory; conversation memory is evicted after hours of inactivity
- API keys are scrubbed from error text before it can reach the AI model
- DNS and WHOIS refuse internal or malformed names; `Permissions-Policy` and `Cross-Origin-Opener-Policy` headers added
- Server now trusts the proxy's forwarded address (`--proxy-headers` in the Procfile) so limits apply per visitor

### New features
- Email Header Analyzer: checks SPF, DKIM and DMARC, mismatched Reply-To and Return-Path, display-name tricks, look-alike domains and brand impersonation, and shows the route the email took. Every finding explains how to spot it next time
- Link & QR Checker: unshortens links safely one hop at a time (every hop checked against the private-address guard), flags raw-number addresses, the `@` trick, look-alike characters, brand imitation and risky endings, and reads QR codes from an image on your own device
- Learning mode: a one-question quiz after each email or link check, built only from that result, with a daily streak and score kept in your browser
- Motion layer: hold-to-confirm for destructive actions, sliding tab pill, dialogs that expand from their button, focus staging, skeleton-to-result handoff, rubber-band scrolling, magnetic buttons, slider bubble, scroll reveals and a progress line for slow requests (see `docs/MOTION.md`)
- Password Generator tool using the operating system's secure random source

### Fixes
- JWT decoder no longer fails on tokens with a damaged signature, and rejects junk with a clear message (PyJWT dependency removed)
- WHOIS and CVE tools give specific errors instead of "Something went wrong"
- Signup strength meter matches the new 8 character minimum
- Sidebar chat list no longer spills out of its panel when there are many chats; it scrolls inside
- Moving between sections is smoother: page transitions, link prefetch and short browser caching
- `/static` was not being served, so the logo and other static files returned 404
- Removed the "guest" buttons, because guests cannot use any feature
- Removed the duplicate `landing.html` in the repository root

### Project
- Added SECURITY.md, CONTRIBUTING.md, issue and pull request templates
- Added automated tests and a GitHub Actions workflow (tests, CodeQL, dependency audit)
- Added Dependabot for Python and GitHub Actions updates

## Earlier work (11 to 15 December 2026)
- Real login with bcrypt and Neon Postgres, chats saved per account
- Groq with OpenRouter fallback and an answer cache
- Stitch-based frontend with tools, knowledge base, settings and login pages
- Scam Checker, request size limits, security headers, SSRF guard
