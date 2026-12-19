# Known issues

- Free-tier hosting sleeps when idle; the first request can take about a minute.
- Rate-limit counters are kept in memory and reset on restart (and are per instance if you scale out).
- Tailwind loads from a CDN, so the Content-Security-Policy still allows inline scripts.
- The background image on some pages is hosted by Google; copy it into `static/` for full offline control.
- `app.py` is large (about 1,400 lines). Splitting it into routers is on the roadmap.
- Replies are not streamed yet, so long answers appear all at once.
- The Scam Checker returns plain text without a risk level, so the Case File verdict stamp is not data-driven yet.
- The URL fetch guard checks the address and then requests it again, so DNS rebinding is theoretically possible.
- AI provider calls (Groq, OpenRouter) and the breach-check service are not covered by automated tests; they are stubbed.
- The marked and DOMPurify scripts load from a CDN without integrity hashes; self-hosting them (with Tailwind) would remove that dependency.
- Logging out ends the session on every device (by design, so a copied cookie stops working).
- The search index and conversation memory live in server memory, so they reset when Render restarts (documents are rebuilt from the database).
- Rate limits are counted in memory per server instance.
- QR reading uses the browser's built-in detector where available; otherwise it loads the jsQR script from a CDN (the image itself never leaves the device).
- Link tracing visits the link from the server (never reading the page), so a site can see the server's address. Only public addresses are allowed at every hop.
- Header results can only be trusted as far as the Authentication-Results line, which the receiving mail server writes. Headers pasted from a forwarded email may not include it.
