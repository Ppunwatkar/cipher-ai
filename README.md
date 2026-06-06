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
├── rag_engine.py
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

OPENAI_API_KEY=

OPENROUTER_API_KEY=

GROQ_API_KEY=

ANTHROPIC_API_KEY=

VT_API_KEY=

SHODAN_API_KEY=

HIBP_API_KEY=

NVD_API_KEY=

ABUSEIPDB_API_KEY=

DATABASE_URL=

GOOGLE_CLIENT_ID=

GOOGLE_CLIENT_SECRET=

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

Current recommended configuration:

### FAST

```
llama-3.3-70b-versatile
```

### THINK

```
deepseek-r1-distill-llama-70b
```

### CODE

```
deepseek/deepseek-r1
```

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
