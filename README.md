# CIPHER AI

A cybersecurity chat assistant for students and junior analysts. CIPHER does not only give a verdict. It shows the evidence and teaches you how to spot the problem next time.

## Quick start

```bash
git clone https://github.com/Ppunwatkar/cipher-ai && cd cipher-ai
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env          # fill in DATABASE_URL, SESSION_SECRET, GROQ_API_KEY
export $(grep -v '^#' .env | xargs)
uvicorn app:app --reload      # http://127.0.0.1:8000
pytest                        # run the tests
```

## Features

- **Chat assistant** with saved chats per account, answer cache, Groq with OpenRouter fallback
- **Knowledge base**: upload PDF, DOCX or text and ask questions about it (local embeddings, FAISS)
- **Security Control Center tools**: password strength (with breach check), password generator, email header analyzer, link and QR checker, hash, Base64, JWT decoder, URL and header checks, Scam Checker, DNS and WHOIS
- **Learning mode**: a quiz after each email or link check, with a daily streak
- **Threat intelligence** (optional keys): VirusTotal, AbuseIPDB, Shodan, Have I Been Pwned, CVE lookup

## Configuration

See `.env.example`. Only `DATABASE_URL`, `SESSION_SECRET` and one AI key are required. Optional keys switch on the matching tools; tools show a clear message when a key is missing.

## Deploy on Render

Build command `pip install -r requirements.txt`, start command from `Procfile`, and set the environment variables above plus `PYTHON_VERSION`. Use a Neon Postgres connection string for `DATABASE_URL`. The free tier sleeps when idle, so the first request after a pause is slow.

## Security

See [SECURITY.md](SECURITY.md) for how to report a problem and for the security model. Never commit `.env` or API keys.

## Generative AI statement

CIPHER uses AI models to answer questions, and parts of the code were written with AI assistance and then reviewed and tested by the maintainer. AI answers can be wrong. Treat them as a starting point and verify anything important, especially before acting on a security decision.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Changes are listed in [CHANGELOG.md](CHANGELOG.md).

## License

No license has been chosen yet, which means all rights are reserved by default. Add a `LICENSE` file (for example MIT or Apache-2.0) to let others use and contribute to the code.
