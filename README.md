# CIPHER AI
### AI Powered Cybersecurity Assistant with RAG & Threat Intelligence

CIPHER AI is an AI-powered cybersecurity assistant designed to provide threat intelligence, document analysis, vulnerability insights, security utilities, and cybersecurity-focused conversational capabilities.

The system combines:

- Large Language Models (LLMs)
- Retrieval Augmented Generation (RAG)
- Threat Intelligence APIs
- Security Utilities
- Multi-model orchestration

---

# Features

## AI Security Assistant

Supports multiple AI modes:

### FAST Mode
- Quick responses
- Low latency inference
- Uses Groq accelerated models

### THINK Mode
- Deep reasoning mode
- Longer cybersecurity analysis
- Complex technical queries

### CODE Mode
- Cybersecurity scripting assistance
- Secure coding guidance
- Vulnerability analysis

### Vision Mode (Optional)
- Document/image analysis
- Security screenshot interpretation

---

# RAG (Retrieval Augmented Generation)

CIPHER AI supports document intelligence using:

- PDF Upload
- TXT Upload
- DOCX Upload
- Vector Search
- Context Injection

Uses:

- FAISS Vector Database
- Sentence Transformers
- Embeddings based retrieval

---

# Integrated Threat Intelligence

Supports:

- VirusTotal URL Analysis
- VirusTotal Hash Scanning
- IP Reputation Checking
- CVE Lookup
- Breach Detection
- AbuseIPDB Integration
- Shodan Integration

---

# Security Utilities

Includes:

- Hash Generator
- Base64 Encoder / Decoder
- Password Strength Analyzer
- JWT Decoder

---

# Authentication

Supports:

- Login
- Signup
- Session Management

---

# Technology Stack

## Backend

- FastAPI
- Python 3.11
- Uvicorn

## Frontend

- HTML
- CSS
- JavaScript

## AI / ML

- Groq
- OpenRouter
- OpenAI (optional)
- Anthropic (optional)
- Transformers
- Sentence Transformers

## Database / Storage

- FAISS
- SQLite / Database URL

---

# Project Structure

```
cipher-ai/

├── app.py
├── database.py
├── models.py
├── llm_providers.py   # Groq + OpenRouter fallback, answer cache
├── requirements.txt

├── templates/
│   └── index.html

├── static/
│   ├── logo.png
│   └── assets

├── docs/
│   ├── PROJECT_OVERVIEW.md
│   ├── ROADMAP.md
│   └── KNOWN_ISSUES.md

├── cyberbot/

└── app/
```

---

# Installation

## Clone Repository

```bash
git clone YOUR_REPOSITORY_URL

cd cipher-ai
```

---

## Create Virtual Environment

Windows:

```bash
py -3.11 -m venv venv

venv\Scripts\activate
```

Linux / Mac:

```bash
python3.11 -m venv venv

source venv/bin/activate
```

---

## Install Dependencies

```bash
pip install -r requirements.txt
```

---

# Environment Variables

Create:

```
.env
```

Example:

```env
# Required
DATABASE_URL=        # Neon Postgres connection string
SESSION_SECRET=      # any long random string; keep it the same between deploys
GROQ_API_KEY=        # main AI provider (free at console.groq.com)

# Optional backup AI provider: used automatically when Groq is busy or at its limit
OPENROUTER_API_KEY=  # free at openrouter.ai/keys
OPENROUTER_MODEL=    # defaults to openrouter/free (any free model that is available)

# Optional answer cache for repeated identical questions (per user, in memory)
ANSWER_CACHE_TTL=    # seconds an answer is kept, default 21600 (6 hours); 0 turns it off
ANSWER_CACHE_SIZE=   # most answers kept, default 300

# Optional (the matching tools say "not configured" without them)
VIRUSTOTAL_API_KEY=
ABUSEIPDB_API_KEY=
SHODAN_API_KEY=
HIBP_API_KEY=
```

---

# Running the Project

Start backend:

```bash
py -3.11 -m uvicorn app:app --host 0.0.0.0 --port 8000
```

Open:

```
http://localhost:8000
```

---

# Public Deployment (Optional)

You may expose locally using:

Cloudflare Tunnel:

```bash
cloudflared tunnel --url http://localhost:8000
```

---

# Supported Models

Main provider is Groq (free tier). Models per mode are set in `MODEL_MAP` in `app.py`:

| Mode | Groq model |
|---|---|
| FAST | `openai/gpt-oss-20b` (low reasoning) |
| CODE | `openai/gpt-oss-120b` (medium reasoning) |
| THINK | `openai/gpt-oss-120b` (high reasoning) |
| VISION | `qwen/qwen3.8-27b` |
| Agent mode router | `openai/gpt-oss-20b` |

## Fallback

`llm_providers.py` tries each provider in order. When Groq is rate limited, out of
quota or down, the same request goes to OpenRouter's free router (`openrouter/free`),
if `OPENROUTER_API_KEY` is set. When every provider is busy, the chat shows
"CIPHER is busy or at its free limit right now. Please try again in a few minutes."

The Agent mode router and the conversation summary run on Groq only, so they never use
up OpenRouter's smaller free allowance (50 requests a day on a free account).

To add another OpenAI-compatible provider (for example Gemini), add one `Provider(...)`
entry in `build_providers()` in `llm_providers.py`; there is a commented example.

## Answer cache

Repeated identical questions from the same signed-in user are answered from memory,
without using a request. The cache key includes the user, mode, personality, document
context and recent history, so one user's answers never reach another user. Answers that
use live tool results or images are never cached. The cache is cleared on every restart.

---

# API Integrations

## VirusTotal

Used For:

- URL Scanning
- Hash Scanning

---

## Shodan

Used For:

- Host Intelligence
- Network Exposure Analysis

---

## NVD

Used For:

- CVE Lookup
- Vulnerability Information

---

## AbuseIPDB

Used For:

- IP Reputation Analysis

---

# Known Limitations

- Heavy AI dependencies require higher RAM
- Free cloud deployments may face memory constraints
- Some APIs require user-provided API keys
- Anthropic/OpenAI usage depends on available credits

---

# Future Improvements

- Android Application
- Streaming Responses
- Agentic Workflows
- Autonomous Security Agents
- SOC Dashboard
- Multi-user Support
- Fine Tuned Cybersecurity Models

---

# Recommended Python Version

```
Python 3.11
```

Avoid:

```
Python 3.13
Python 3.14
```

because some AI dependencies may fail.

---

# Author

Prasanna Punwatkar

CIPHER AI Project

---

# License

Educational / Internship Project
Modify according to organization requirements.
