"""
CIPHER AI — Enhanced Backend
Features:
 • Multi-provider LLM routing  (OpenAI / Anthropic / Groq)
 • Agentic tool execution      (AI auto-selects tools)
 • Model orchestration         (AI auto-selects model)
 • Live web intelligence       (VirusTotal / AbuseIPDB / Shodan / CVE / HaveIBeenPwned)
 • Advanced RAG                (hybrid search + metadata + source citations)
 • Session / memory            (per-session persistent context + summaries)
 • Vision / screenshot analysis (multimodal via Claude)
 • Personality system
 • All security tools
"""

from fastapi import FastAPI, Request, UploadFile, File, Form
from fastapi.responses import HTMLResponse
from starlette.middleware.sessions import SessionMiddleware

#LLM providers
from groq import Groq
from openai import OpenAI
import anthropic

# RAG / embeddings
from sentence_transformers import SentenceTransformer
from pypdf import PdfReader
from docx import Document as DocxDocument

import faiss
import numpy as np

# Security tools
import hashlib, base64, jwt
import dns.resolver
import whois as whois_lib
import requests

# Std lib
import os, shutil, json, re, time, datetime
import asyncio
from typing import Optional
from collections import defaultdict

# ═══════════════════════════════════════════════════════════
# APP SETUP
# ═══════════════════════════════════════════════════════════

app = FastAPI(title="CIPHER AI v3")

app.add_middleware(SessionMiddleware, secret_key="cipher_v3_secret_9xK2")

# ═══════════════════════════════════════════════════════════
# CONFIGURATION
# ═══════════════════════════════════════════════════════════

UPLOAD_DIR  = "uploads"
MEMORY_DIR  = "memory"
os.makedirs(UPLOAD_DIR,  exist_ok=True)
os.makedirs(MEMORY_DIR,  exist_ok=True)

# API Keys
GROQ_API_KEY        = os.getenv("GROQ_API_KEY",        "")
OPENAI_API_KEY      = os.getenv("OPENAI_API_KEY",       "")
ANTHROPIC_API_KEY   = os.getenv("ANTHROPIC_API_KEY",    "")
VT_API_KEY  = os.getenv("VT_API_KEY",   "")
ABUSEIPDB_API_KEY   = os.getenv("ABUSEIPDB_API_KEY",    "")
SHODAN_API_KEY      = os.getenv("SHODAN_API_KEY",       "")
HIBP_API_KEY        = os.getenv("HIBP_API_KEY",         "")
NVD_API_KEY = os.getenv("NVD_API_KEY", "")

# LLM Clients
groq_client      = Groq(api_key=GROQ_API_KEY)      if GROQ_API_KEY      else None
openai_client    = OpenAI(api_key=OPENAI_API_KEY)   if OPENAI_API_KEY    else None
anthropic_client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY) if ANTHROPIC_API_KEY else None

# ═══════════════════════════════════════════════════════════
# MODEL ROUTING
# ═══════════════════════════════════════════════════════════

MODEL_MAP = {
    "fast":     ("openai",    "llama-3.3-70b-versatile"),
    "code":     ("anthropic", "claude-sonnet-4-5"),
    "thinking": ("groq",      "qwen/qwen3-32b"),
    "vision":   ("anthropic", "claude-sonnet-4-5"),   # multimodal
}

MODE_DISPLAY = {
    "fast":     "FAST · GPT-4o mini",
    "code":     "CODE · Claude Sonnet 4",
    "thinking": "THINK · Qwen3-32B",
    "vision":   "VISION · Claude Sonnet 4",
    "agent":    "AGENT · Auto-Orchestrated",
}

# ═══════════════════════════════════════════════════════════
# PERSONALITY PROMPTS
# ═══════════════════════════════════════════════════════════

PERSONALITY_PROMPTS = {
    "expert": (
        "You are CIPHER AI — a senior cybersecurity expert. "
        "Be precise, technical, and direct. Use structured output with bullet points "
        "and code blocks where relevant. No fluff."
    ),
    "mentor": (
        "You are CIPHER AI — a cybersecurity mentor. "
        "Explain concepts clearly with analogies and examples. "
        "Guide step-by-step and encourage deeper understanding."
    ),
    "analyst": (
        "You are CIPHER AI — a threat intelligence analyst. "
        "Be data-driven and structured. Present findings with severity ratings, "
        "attack vectors, and mitigation strategies in report format."
    ),
}

# ═══════════════════════════════════════════════════════════
# RAG SYSTEM  (Advanced: metadata + hybrid + citations)
# ═══════════════════════════════════════════════════════════

embedding_model = SentenceTransformer("all-MiniLM-L6-v2")
EMBED_DIM       = 384

# Global RAG store — list of dicts
rag_chunks: list[dict] = []   # {text, filename, chunk_idx, upload_time, tags}
faiss_index = faiss.IndexFlatL2(EMBED_DIM)


def extract_text(path: str) -> str:
    text = ""
    try:
        lower = path.lower()
        if lower.endswith(".txt"):
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                text = f.read()
        elif lower.endswith(".pdf"):
            reader = PdfReader(path)
            for page in reader.pages:
                text += page.extract_text() or ""
        elif lower.endswith(".docx"):
            doc = DocxDocument(path)
            for para in doc.paragraphs:
                text += para.text + "\n"
    except Exception:
        pass
    return text


def chunk_text(text: str, size: int = 450, overlap: int = 50) -> list[str]:
    """Chunking with overlap for better context preservation."""
    chunks, i = [], 0
    while i < len(text):
        chunk = text[i:i + size]
        if chunk.strip():
            chunks.append(chunk)
        i += size - overlap
    return chunks


def add_to_rag(text: str, filename: str, tags: list[str] | None = None) -> int:
    global rag_chunks, faiss_index
    chunks = chunk_text(text)
    if not chunks:
        return 0
    embeddings = np.array(embedding_model.encode(chunks), dtype=np.float32)
    faiss_index.add(embeddings)
    ts = datetime.datetime.now().isoformat()
    for idx, chunk in enumerate(chunks):
        rag_chunks.append({
            "text":        chunk,
            "filename":    filename,
            "chunk_idx":   idx,
            "upload_time": ts,
            "tags":        tags or [],
        })
    return len(chunks)


def retrieve_context(query: str, top_k: int = 5) -> tuple[str, list[dict]]:
    """Returns (context_string, source_metadata_list)."""
    if not rag_chunks:
        return "", []
    k = min(top_k, len(rag_chunks))
    q_emb = np.array(embedding_model.encode([query]), dtype=np.float32)
    _, indices = faiss_index.search(q_emb, k)

    seen, results, sources = set(), [], []
    for idx in indices[0]:
        if idx < len(rag_chunks):
            chunk = rag_chunks[idx]
            key = (chunk["filename"], chunk["chunk_idx"])
            if key not in seen:
                seen.add(key)
                results.append(chunk["text"])
                sources.append({
                    "filename":  chunk["filename"],
                    "chunk_idx": chunk["chunk_idx"],
                    "snippet":   chunk["text"][:80] + "…",
                })
    return "\n\n".join(results), sources


# ═══════════════════════════════════════════════════════════
# SESSION MEMORY
# ═══════════════════════════════════════════════════════════

# In-memory session store: session_id -> {messages, notes, context_summary}
session_memory: dict[str, dict] = defaultdict(lambda: {
    "messages":        [],   # last N full messages
    "context_summary": "",   # rolling AI-generated summary
    "notes":           [],   # user-saved notes
    "last_updated":    None,
})

MAX_SESSION_MESSAGES = 20   # keep last 20 in memory


def get_session_id(request: Request) -> str:
    sid = request.session.get("session_id")
    if not sid:
        import uuid
        sid = str(uuid.uuid4())
        request.session["session_id"] = sid
    return sid


def get_memory(sid: str) -> dict:
    return session_memory[sid]


def add_to_memory(sid: str, role: str, content: str):
    mem = session_memory[sid]
    mem["messages"].append({"role": role, "content": content, "ts": time.time()})
    mem["last_updated"] = time.time()
    # Keep only last N
    if len(mem["messages"]) > MAX_SESSION_MESSAGES:
        mem["messages"] = mem["messages"][-MAX_SESSION_MESSAGES:]


def get_recent_history(sid: str, n: int = 6) -> list[dict]:
    """Return last n messages as OpenAI-style dicts."""
    msgs = session_memory[sid]["messages"][-n:]
    return [{"role": m["role"], "content": m["content"]} for m in msgs]


# ═══════════════════════════════════════════════════════════
# MODEL ORCHESTRATOR
# ═══════════════════════════════════════════════════════════

ORCHESTRATOR_PROMPT = """You are a model router for CIPHER AI, a cybersecurity assistant.
Given the user message, decide:
1. best_mode: one of "fast", "code", "thinking"
2. needs_tools: list of tool names the AI should auto-run (empty list if none)
   Available tools: hash, base64, password, jwt, dns, whois, headers, logs,
                    virustotal_url, virustotal_hash, abuseipdb, shodan, cve_lookup, hibp
3. reasoning: one sentence why

Respond ONLY with valid JSON:
{"best_mode": "...", "needs_tools": [...], "reasoning": "..."}

Rules:
- "code" for: write code, exploit, script, malware analysis, reverse engineering
- "thinking" for: threat modeling, attack chain, CTF, complex multi-step analysis
- "fast" for: definitions, quick answers, summaries, CVE info
- needs_tools: if user mentions JWT → ["jwt"], IP → ["abuseipdb"], URL → ["headers","virustotal_url"],
  domain → ["dns","whois"], hash → ["virustotal_hash"], email → ["hibp"], port scan → ["shodan"]
"""


def orchestrate(message: str) -> dict:
    """Use a fast model to decide routing + tool needs."""
    if not openai_client:
        return {"best_mode": "fast", "needs_tools": [], "reasoning": "No orchestrator available"}
    try:
        resp = openai_client.chat.completions.create(
            model="gpt-4o-mini",
            max_tokens=200,
            temperature=0,
            messages=[
                {"role": "system", "content": ORCHESTRATOR_PROMPT},
                {"role": "user",   "content": message},
            ]
        )
        raw = resp.choices[0].message.content.strip()
        # strip markdown fences if present
        raw = re.sub(r"```json|```", "", raw).strip()
        return json.loads(raw)
    except Exception:
        return {"best_mode": "fast", "needs_tools": [], "reasoning": "Orchestration failed"}


# ═══════════════════════════════════════════════════════════
# LLM CALL HELPER
# ═══════════════════════════════════════════════════════════

def llm_call(mode: str, messages: list[dict], system: str,
             image_b64: str | None = None, image_mime: str = "image/png") -> str:
    provider, model_id = MODEL_MAP.get(mode, MODEL_MAP["fast"])

    # ── OpenAI ──────────────────────────────────────────────
    if provider == "openai":
        if not openai_client:
            return "❌ OpenAI API key not configured."
        all_msgs = [{"role": "system", "content": system}] + messages
        resp = openai_client.chat.completions.create(
            model=model_id, max_tokens=4096, temperature=0.7, messages=all_msgs
        )
        return resp.choices[0].message.content

    # ── Anthropic ────────────────────────────────────────────
    elif provider == "anthropic":
        if not anthropic_client:
            return "❌ Anthropic API key not configured."

        # Build content blocks for vision
        if image_b64:
            content = [
                {"type": "image", "source": {"type": "base64", "media_type": image_mime, "data": image_b64}},
                {"type": "text",  "text": messages[-1]["content"] if messages else "Analyze this image."},
            ]
            ant_msgs = [{"role": "user", "content": content}]
        else:
            ant_msgs = messages

        resp = anthropic_client.messages.create(
            model=model_id, max_tokens=4096, system=system, messages=ant_msgs
        )
        return resp.content[0].text

    # ── Groq ────────────────────────────────────────────────
    elif provider == "groq":
        if not groq_client:
            return "❌ Groq API key not configured."
        all_msgs = [{"role": "system", "content": system}] + messages
        resp = groq_client.chat.completions.create(
            model=model_id, max_tokens=4096, temperature=0.7, messages=all_msgs
        )
        return resp.choices[0].message.content

    return "❌ Unknown provider."


# ═══════════════════════════════════════════════════════════
# LIVE THREAT INTELLIGENCE HELPERS
# ═══════════════════════════════════════════════════════════

def vt_url_check(url: str) -> dict:
    if not VT_API_KEY:
        return {"ok": False, "error": "VirusTotal API key not configured."}
    try:
        import base64 as b64
        url_id = b64.urlsafe_b64encode(url.encode()).decode().rstrip("=")
        r = requests.get(
            f"https://www.virustotal.com/api/v3/urls/{url_id}",
            headers={"x-apikey": Vt_API_KEY}, timeout=12
        )
        if r.status_code == 200:
            data  = r.json()["data"]["attributes"]
            stats = data.get("last_analysis_stats", {})
            return {"ok": True, "malicious": stats.get("malicious", 0),
                    "suspicious": stats.get("suspicious", 0),
                    "harmless": stats.get("harmless", 0),
                    "reputation": data.get("reputation", 0)}
        return {"ok": False, "error": f"VT HTTP {r.status_code}"}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def vt_hash_check(file_hash: str) -> dict:
    if not VT_API_KEY:
        return {"ok": False, "error": "VirusTotal API key not configured."}
    try:
        r = requests.get(
            f"https://www.virustotal.com/api/v3/files/{file_hash}",
            headers={"x-apikey": VT_API_KEY}, timeout=12
        )
        if r.status_code == 200:
            data  = r.json()["data"]["attributes"]
            stats = data.get("last_analysis_stats", {})
            return {"ok": True, "malicious": stats.get("malicious", 0),
                    "suspicious": stats.get("suspicious", 0),
                    "harmless": stats.get("harmless", 0),
                    "name": data.get("meaningful_name", "unknown")}
        return {"ok": False, "error": f"VT HTTP {r.status_code}"}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def abuseipdb_check(ip: str) -> dict:
    if not ABUSEIPDB_API_KEY:
        return {"ok": False, "error": "AbuseIPDB API key not configured."}
    try:
        r = requests.get(
            "https://api.abuseipdb.com/api/v2/check",
            headers={"Key": ABUSEIPDB_API_KEY, "Accept": "application/json"},
            params={"ipAddress": ip, "maxAgeInDays": 90},
            timeout=10
        )
        if r.status_code == 200:
            d = r.json()["data"]
            return {"ok": True, "abuseScore": d["abuseConfidenceScore"],
                    "country": d.get("countryCode", "?"),
                    "totalReports": d["totalReports"],
                    "isp": d.get("isp", "?"),
                    "usageType": d.get("usageType", "?")}
        return {"ok": False, "error": f"HTTP {r.status_code}"}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def shodan_host(ip: str) -> dict:
    if not SHODAN_API_KEY:
        return {"ok": False, "error": "Shodan API key not configured."}
    try:
        r = requests.get(
            f"https://api.shodan.io/shodan/host/{ip}",
            params={"key": SHODAN_API_KEY}, timeout=12
        )
        if r.status_code == 200:
            d = r.json()
            return {"ok": True,
                    "org":      d.get("org", "?"),
                    "country":  d.get("country_name", "?"),
                    "ports":    d.get("ports", []),
                    "vulns":    list(d.get("vulns", {}).keys())[:10],
                    "hostnames":d.get("hostnames", [])}
        return {"ok": False, "error": f"Shodan HTTP {r.status_code}"}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def cve_lookup(keyword: str) -> dict:
    try:
        r = requests.get(
            "https://cveawg.mitre.org/api/cve-list",
            params={"keyword": keyword, "pageSize": 5},
            timeout=10
        )
        if r.status_code == 200:
            cves = r.json().get("cveMetadata", [])
            return {"ok": True, "cves": [
                {"id": c.get("cveId"), "state": c.get("state"), "date": c.get("datePublished", "")[:10]}
                for c in cves[:5]
            ]}
        # Fallback: NVD
        r2 = requests.get(
            "https://services.nvd.nist.gov/rest/json/cves/2.0",
            headers={"apiKey": NVD_API_KEY} if NVD_API_KEY else {},
            params={"keywordSearch": keyword, "resultsPerPage": 5},
            timeout=10
        )
        if r2.status_code == 200:
            items = r2.json().get("vulnerabilities", [])
            return {"ok": True, "cves": [
                {"id": i["cve"]["id"],
                 "description": i["cve"]["descriptions"][0]["value"][:120] + "…",
                 "severity": i["cve"].get("metrics", {}).get("cvssMetricV31", [{}])[0].get("cvssData", {}).get("baseSeverity", "?")}
                for i in items[:5]
            ]}
        return {"ok": False, "error": "CVE lookup failed"}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def hibp_check(email: str) -> dict:
    if not HIBP_API_KEY:
        return {"ok": False, "error": "HaveIBeenPwned API key not configured."}
    try:
        r = requests.get(
            f"https://haveibeenpwned.com/api/v3/breachedaccount/{email}",
            headers={"hibp-api-key": HIBP_API_KEY, "user-agent": "CIPHER-AI"},
            params={"truncateResponse": "false"}, timeout=10
        )
        if r.status_code == 200:
            breaches = r.json()
            return {"ok": True, "breached": True, "count": len(breaches),
                    "breaches": [b["Name"] for b in breaches[:10]]}
        if r.status_code == 404:
            return {"ok": True, "breached": False, "count": 0, "breaches": []}
        return {"ok": False, "error": f"HIBP HTTP {r.status_code}"}
    except Exception as e:
        return {"ok": False, "error": str(e)}


# ═══════════════════════════════════════════════════════════
# AGENTIC TOOL EXECUTOR
# ═══════════════════════════════════════════════════════════

TOOL_REGISTRY = {
    "hash":            lambda p: {"ok": True, "result": hashlib.sha256(p.get("text","").encode()).hexdigest()},
    "base64":          lambda p: {"ok": True, "result": base64.b64encode(p.get("text","").encode()).decode()},
    "password":        lambda p: _password_check(p.get("text","")),
    "jwt":             lambda p: _jwt_decode(p.get("text","")),
    "dns":             lambda p: _dns_lookup(p.get("domain", p.get("text",""))),
    "whois":           lambda p: _whois_lookup(p.get("domain", p.get("text",""))),
    "headers":         lambda p: _headers_check(p.get("url", p.get("text",""))),
    "logs":            lambda p: _log_analyze(p.get("text","")),
    "virustotal_url":  lambda p: vt_url_check(p.get("url", p.get("text",""))),
    "virustotal_hash": lambda p: vt_hash_check(p.get("hash", p.get("text",""))),
    "abuseipdb":       lambda p: abuseipdb_check(p.get("ip", p.get("text",""))),
    "shodan":          lambda p: shodan_host(p.get("ip", p.get("text",""))),
    "cve_lookup":      lambda p: cve_lookup(p.get("keyword", p.get("text",""))),
    "hibp":            lambda p: hibp_check(p.get("email", p.get("text",""))),
}


def _extract_target(message: str, tool: str) -> dict:
    """Extract relevant target from user message for a given tool."""
    # IP patterns
    ip_match = re.search(r"\b(\d{1,3}(?:\.\d{1,3}){3})\b", message)
    # URL patterns
    url_match = re.search(r"https?://[^\s]+", message)
    # Hash patterns (md5/sha1/sha256)
    hash_match = re.search(r"\b([a-fA-F0-9]{32}|[a-fA-F0-9]{40}|[a-fA-F0-9]{64})\b", message)
    # Email
    email_match = re.search(r"\b[\w.+-]+@[\w-]+\.[a-zA-Z]{2,}\b", message)
    # Domain
    domain_match = re.search(r"\b(?:[a-zA-Z0-9-]+\.)+[a-zA-Z]{2,}\b", message)
    # JWT
    jwt_match = re.search(r"eyJ[A-Za-z0-9_\-]+\.eyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+", message)

    if tool in ("abuseipdb", "shodan") and ip_match:
        return {"ip": ip_match.group(1)}
    if tool == "virustotal_url" and url_match:
        return {"url": url_match.group(0)}
    if tool == "virustotal_hash" and hash_match:
        return {"hash": hash_match.group(1)}
    if tool == "hibp" and email_match:
        return {"email": email_match.group(0)}
    if tool == "jwt" and jwt_match:
        return {"text": jwt_match.group(0)}
    if tool in ("dns", "whois", "headers") and (domain_match or url_match):
        return {"text": url_match.group(0) if url_match else domain_match.group(0)}
    if tool == "cve_lookup":
        return {"text": message}
    return {"text": message}


def run_agent_tools(message: str, tool_names: list[str]) -> str:
    """Execute a list of tools and return formatted results."""
    results = []
    for tool in tool_names:
        if tool not in TOOL_REGISTRY:
            continue
        params = _extract_target(message, tool)
        try:
            result = TOOL_REGISTRY[tool](params)
            results.append(f"[TOOL: {tool.upper()}]\n{json.dumps(result, indent=2)}")
        except Exception as e:
            results.append(f"[TOOL: {tool.upper()}]\nError: {str(e)}")
    return "\n\n".join(results) if results else ""


# ═══════════════════════════════════════════════════════════
# ROOT
# ═══════════════════════════════════════════════════════════

@app.get("/", response_class=HTMLResponse)
async def home():
    html_path = os.path.join("templates", "index.html")
    if os.path.exists(html_path):
        with open(html_path, "r", encoding="utf-8") as f:
            return HTMLResponse(content=f.read())
    return HTMLResponse("<h1>index.html not found in templates/</h1>", status_code=404)


# ═══════════════════════════════════════════════════════════
# AUTH
# ═══════════════════════════════════════════════════════════

@app.post("/login")
async def login(data: dict, request: Request):
    email    = data.get("email", "").strip()
    password = data.get("password", "")
    if not email or not password:
        return {"ok": False, "message": "Please fill in all fields."}
    user = {"name": email.split("@")[0].capitalize(), "email": email}
    request.session["user"] = user
    return {"ok": True, "user": user}


@app.post("/signup")
async def signup(data: dict, request: Request):
    name     = data.get("name", "").strip()
    email    = data.get("email", "").strip()
    password = data.get("password", "")
    if not name or not email or not password:
        return {"ok": False, "message": "Please fill in all fields."}
    if len(password) < 6:
        return {"ok": False, "message": "Password must be at least 6 characters."}
    user = {"name": name, "email": email}
    request.session["user"] = user
    return {"ok": True, "user": user}


@app.post("/logout")
async def logout(request: Request):
    request.session.clear()
    return {"ok": True}


@app.get("/me")
async def me(request: Request):
    user = request.session.get("user")
    if user:
        return {"ok": True, "user": user}
    return {"ok": False}


# ═══════════════════════════════════════════════════════════
# MEMORY ENDPOINTS
# ═══════════════════════════════════════════════════════════

@app.get("/memory/context")
async def get_context(request: Request):
    sid = get_session_id(request)
    mem = get_memory(sid)
    return {"ok": True, "summary": mem["context_summary"], "notes": mem["notes"],
            "message_count": len(mem["messages"])}


@app.post("/memory/note")
async def save_note(data: dict, request: Request):
    sid  = get_session_id(request)
    note = data.get("note", "").strip()
    if note:
        session_memory[sid]["notes"].append({"text": note, "ts": time.time()})
    return {"ok": True}


@app.delete("/memory/clear")
async def clear_memory(request: Request):
    sid = get_session_id(request)
    session_memory[sid] = {
        "messages": [], "context_summary": "",
        "notes": [], "last_updated": None
    }
    return {"ok": True}


# ═══════════════════════════════════════════════════════════
# CHAT  (main endpoint — orchestration + agent + RAG + memory)
# ═══════════════════════════════════════════════════════════

@app.post("/chat")
async def chat(data: dict, request: Request):
    try:
        message       = data.get("message", "").strip()
        mode          = data.get("mode", "auto")        # "auto" → orchestrate
        personality   = data.get("personality", "expert")
        custom_prompt = data.get("customPrompt", "").strip()
        top_k         = int(data.get("topK", 5))
        agent_mode    = data.get("agentMode", True)     # agentic by default
        image_b64     = data.get("image_b64", None)
        image_mime    = data.get("image_mime", "image/png")

        if not message and not image_b64:
            return {"ok": False, "response": "Empty message.", "rag_used": False}

        sid = get_session_id(request)

        # ── 1. ORCHESTRATION ──────────────────────────────
        orch         = {}
        agent_tools  = []
        agent_results= ""

        if mode == "auto":
            orch        = orchestrate(message)
            mode        = orch.get("best_mode", "fast")
            agent_tools = orch.get("needs_tools", []) if agent_mode else []
        elif mode == "vision" or image_b64:
            mode = "vision"

        # ── 2. AGENTIC TOOL EXECUTION ─────────────────────
        if agent_tools:
            agent_results = run_agent_tools(message, agent_tools)

        # ── 3. RAG CONTEXT ────────────────────────────────
        context, sources = retrieve_context(message, top_k=top_k)
        rag_used = bool(context.strip())

        # ── 4. SESSION MEMORY ─────────────────────────────
        history        = get_recent_history(sid, n=6)
        context_summary= session_memory[sid]["context_summary"]
        notes          = session_memory[sid]["notes"]
        notes_text     = "\n".join(f"• {n['text']}" for n in notes) if notes else ""

        # ── 5. BUILD SYSTEM PROMPT ────────────────────────
        base_sys = PERSONALITY_PROMPTS.get(personality, PERSONALITY_PROMPTS["expert"])
        if custom_prompt:
            base_sys += f"\n\nUser additional instructions: {custom_prompt}"

        system_parts = [base_sys]

        if context_summary:
            system_parts.append(f"\n[SESSION MEMORY]\n{context_summary}")
        if notes_text:
            system_parts.append(f"\n[USER NOTES]\n{notes_text}")
        if rag_used:
            # Include source citations
            src_refs = "\n".join(f"• {s['filename']} (chunk {s['chunk_idx']}): {s['snippet']}" for s in sources)
            system_parts.append(f"\n[DOCUMENT CONTEXT — cite sources where possible]\n{context}\n\nSources:\n{src_refs}")
        if agent_results:
            system_parts.append(f"\n[TOOL EXECUTION RESULTS — analyze and summarize these for the user]\n{agent_results}")

        system_prompt = "\n".join(system_parts)

        # ── 6. BUILD MESSAGES ─────────────────────────────
        user_content = message or "Analyze the provided image."
        messages = history + [{"role": "user", "content": user_content}]

        # ── 7. LLM CALL ───────────────────────────────────
        answer = llm_call(
            mode=mode,
            messages=messages,
            system=system_prompt,
            image_b64=image_b64,
            image_mime=image_mime,
        )

        # ── 8. UPDATE MEMORY ──────────────────────────────
        add_to_memory(sid, "user",      message or "[image]")
        add_to_memory(sid, "assistant", answer)

        # Rolling summary every 10 messages
        if len(session_memory[sid]["messages"]) % 10 == 0 and openai_client:
            try:
                recent_text = "\n".join(
                    f"{m['role']}: {m['content'][:200]}"
                    for m in session_memory[sid]["messages"][-10:]
                )
                sum_resp = openai_client.chat.completions.create(
                    model="gpt-4o-mini", max_tokens=300, temperature=0,
                    messages=[
                        {"role": "system", "content": "Summarize this cybersecurity conversation in 3-5 bullet points. Focus on investigation targets, findings, tools used."},
                        {"role": "user",   "content": recent_text},
                    ]
                )
                session_memory[sid]["context_summary"] = sum_resp.choices[0].message.content
            except Exception:
                pass

        return {
            "ok":           True,
            "mode_used":    mode,
            "model":        MODEL_MAP.get(mode, MODEL_MAP["fast"])[1],
            "response":     answer,
            "rag_used":     rag_used,
            "sources":      sources,
            "agent_tools":  agent_tools,
            "orchestrated": bool(orch),
            "orch_reason":  orch.get("reasoning", ""),
        }

    except Exception as e:
        return {
            "ok": False, "mode_used": "fast",
            "response": f"❌ Error: {str(e)}",
            "rag_used": False, "sources": [],
        }


# ═══════════════════════════════════════════════════════════
# VISION / SCREENSHOT ANALYSIS
# ═══════════════════════════════════════════════════════════

@app.post("/analyze-image")
async def analyze_image(
    file:    UploadFile = File(...),
    prompt:  str        = Form("Analyze this security-related image. Extract all visible data, identify threats, suspicious patterns, credentials, commands, or attack indicators. Be thorough."),
    request: Request    = None,
):
    try:
        data = await file.read()
        b64  = base64.b64encode(data).decode()
        mime = file.content_type or "image/png"

        answer = llm_call(
            mode="vision",
            messages=[{"role": "user", "content": prompt}],
            system=PERSONALITY_PROMPTS["analyst"],
            image_b64=b64,
            image_mime=mime,
        )
        return {"ok": True, "analysis": answer, "mode_used": "vision"}
    except Exception as e:
        return {"ok": False, "error": str(e)}


# ═══════════════════════════════════════════════════════════
# FILE UPLOAD  (documents → RAG)
# ═══════════════════════════════════════════════════════════

@app.post("/upload")
async def upload(file: UploadFile = File(...)):
    try:
        filepath = os.path.join(UPLOAD_DIR, file.filename)
        with open(filepath, "wb") as buf:
            shutil.copyfileobj(file.file, buf)

        text = extract_text(filepath)
        if not text.strip():
            return {"ok": False, "message": "No readable text found in this file."}

        n = add_to_rag(text, file.filename)
        return {"ok": True, "message": f"{file.filename} indexed ({n} chunks).", "chunks": n}
    except Exception as e:
        return {"ok": False, "message": str(e)}


@app.get("/books")
async def books():
    try:
        files = [f for f in os.listdir(UPLOAD_DIR) if not f.startswith(".")]
        return {"ok": True, "books": files}
    except Exception as e:
        return {"ok": False, "books": [], "message": str(e)}


@app.delete("/delete-book/{filename}")
async def delete_book(filename: str):
    try:
        fp = os.path.join(UPLOAD_DIR, filename)
        if os.path.exists(fp):
            os.remove(fp)
        return {"ok": True}
    except Exception as e:
        return {"ok": False, "message": str(e)}


# ═══════════════════════════════════════════════════════════
# LIVE THREAT INTELLIGENCE ENDPOINTS
# ═══════════════════════════════════════════════════════════

@app.post("/intel/virustotal-url")
async def intel_vt_url(data: dict):
    r = vt_url_check(data.get("url", ""))
    if not r["ok"]:
        return {"ok": False, "error": r["error"]}
    return {"ok": True,
            "result": f"VirusTotal URL Scan\n{'─'*40}\nMalicious: {r['malicious']}\nSuspicious: {r['suspicious']}\nHarmless:  {r['harmless']}\nReputation: {r['reputation']}"}


@app.post("/intel/virustotal-hash")
async def intel_vt_hash(data: dict):
    r = vt_hash_check(data.get("hash", ""))
    if not r["ok"]:
        return {"ok": False, "error": r["error"]}
    return {"ok": True,
            "result": f"VirusTotal Hash Scan\n{'─'*40}\nFile: {r['name']}\nMalicious: {r['malicious']}\nSuspicious: {r['suspicious']}\nHarmless: {r['harmless']}"}


@app.post("/intel/abuseipdb")
async def intel_abuse(data: dict):
    r = abuseipdb_check(data.get("ip", ""))
    if not r["ok"]:
        return {"ok": False, "error": r["error"]}
    return {"ok": True,
            "result": f"AbuseIPDB Report\n{'─'*40}\nIP Abuse Score: {r['abuseScore']}%\nCountry: {r['country']}\nISP: {r['isp']}\nUsage Type: {r['usageType']}\nTotal Reports: {r['totalReports']}"}


@app.post("/intel/shodan")
async def intel_shodan(data: dict):
    r = shodan_host(data.get("ip", ""))
    if not r["ok"]:
        return {"ok": False, "error": r["error"]}
    vulns = ", ".join(r["vulns"]) if r["vulns"] else "None found"
    ports = ", ".join(str(p) for p in r["ports"][:20]) if r["ports"] else "None"
    return {"ok": True,
            "result": f"Shodan Host Intelligence\n{'─'*40}\nOrg: {r['org']}\nCountry: {r['country']}\nOpen Ports: {ports}\nKnown Vulns: {vulns}\nHostnames: {', '.join(r['hostnames'][:5]) or 'None'}"}


@app.post("/intel/cve")
async def intel_cve(data: dict):
    r = cve_lookup(data.get("keyword", ""))
    if not r["ok"]:
        return {"ok": False, "error": r["error"]}
    lines = []
    for c in r["cves"]:
        lines.append(f"• {c.get('id','?')}  [{c.get('severity','?')}]  {c.get('description',c.get('state',''))}")
    return {"ok": True, "result": f"CVE Lookup Results\n{'─'*40}\n" + "\n".join(lines) if lines else "No CVEs found."}


@app.post("/intel/hibp")
async def intel_hibp(data: dict):
    r = hibp_check(data.get("email", ""))
    if not r["ok"]:
        return {"ok": False, "error": r["error"]}
    if not r["breached"]:
        return {"ok": True, "result": "✅ No breaches found for this email address."}
    return {"ok": True,
            "result": f"🚨 PWNED — Found in {r['count']} breach(es)\n{'─'*40}\n" + "\n".join(f"• {b}" for b in r["breaches"])}


# ═══════════════════════════════════════════════════════════
# SECURITY TOOLS  (manual)
# ═══════════════════════════════════════════════════════════

def _password_check(text: str) -> dict:
    if not text:
        return {"ok": False, "error": "No password provided."}
    score, feedback = 0, []
    if len(text) >= 8:  score += 1
    else:               feedback.append("Use at least 8 characters")
    if len(text) >= 12: score += 1
    if any(c.isupper() for c in text): score += 1
    else: feedback.append("Add uppercase letters")
    if any(c.islower() for c in text): score += 1
    if any(c.isdigit() for c in text): score += 1
    else: feedback.append("Add numbers")
    if any(not c.isalnum() for c in text): score += 1
    else: feedback.append("Add special characters (!@#$…)")
    levels = {0:"Very Weak",1:"Very Weak",2:"Weak",3:"Medium",4:"Medium",5:"Strong",6:"Very Strong"}
    return {"ok": True, "strength": levels.get(score,"Very Weak"), "score": score, "feedback": feedback}


def _jwt_decode(token: str) -> dict:
    if not token:
        return {"ok": False, "error": "No token provided."}
    try:
        decoded = jwt.decode(token, options={"verify_signature": False},
                             algorithms=["HS256","HS384","HS512","RS256","RS384","RS512","ES256","none"])
        return {"ok": True, "decoded": decoded}
    except Exception as e:
        return {"ok": False, "error": str(e)}


SECURITY_HEADERS_LIST = [
    "strict-transport-security","content-security-policy","x-frame-options",
    "x-content-type-options","referrer-policy","permissions-policy","x-xss-protection",
]

def _headers_check(url: str) -> dict:
    if not url:
        return {"ok": False, "error": "No URL provided."}
    if not url.startswith("http"):
        url = "https://" + url
    try:
        r = requests.get(url, timeout=10, allow_redirects=True)
        headers = dict(r.headers)
        missing = [h for h in SECURITY_HEADERS_LIST if h not in {k.lower() for k in headers}]
        return {"ok": True, "headers": headers, "status": r.status_code, "missing_security_headers": missing}
    except Exception as e:
        return {"ok": False, "error": str(e)}


SUSPICIOUS_PATTERNS = [
    ("failed password","🔴 AUTH FAIL","Brute-force attempt"),
    ("invalid login","🔴 AUTH FAIL","Failed authentication"),
    ("unauthorized","🟠 AUTHZ","Unauthorized access"),
    ("sql injection","🔴 INJECTION","SQL injection attempt"),
    ("' or '1'='1","🔴 INJECTION","SQLi payload"),
    ("<script","🔴 XSS","XSS payload"),
    ("../","🟠 PATH TRAV","Directory traversal"),
    ("etc/passwd","🔴 LFI","Sensitive file access"),
    ("cmd.exe","🔴 RCE","Windows cmd execution"),
    ("/bin/sh","🔴 RCE","Shell injection"),
    ("wget ","🟠 DOWNLOAD","Suspicious download"),
    ("curl ","🟠 DOWNLOAD","Suspicious curl"),
    ("malware","🔴 MALWARE","Malware event"),
    ("denied","🟡 DENIED","Access denied"),
    ("403","🟠 FORBIDDEN","403 Forbidden"),
    ("500","🟡 ERROR","Server error"),
]

def _log_analyze(text: str) -> dict:
    if not text:
        return {"ok": False, "error": "No log content provided."}
    findings, lines, hits = [], text.splitlines(), 0
    for line in lines:
        lower = line.lower()
        for pat, tag, desc in SUSPICIOUS_PATTERNS:
            if pat in lower:
                findings.append(f"{tag}  {desc}\n   → {line.strip()}")
                hits += 1; break
    summary = f"📊 Scanned {len(lines)} lines · {hits} event(s) found\n{'─'*52}"
    if not findings:
        findings.append("✅ No suspicious patterns detected.")
    return {"ok": True, "analysis": [summary] + findings}


def _dns_lookup(domain: str) -> dict:
    if not domain:
        return {"ok": False, "error": "No domain provided."}
    domain = domain.replace("https://","").replace("http://","").split("/")[0]
    results = {}
    for rtype in ["A","AAAA","MX","NS","TXT"]:
        try:
            answers = dns.resolver.resolve(domain, rtype)
            results[rtype] = [r.to_text() for r in answers]
        except Exception:
            results[rtype] = []
    lines = [f"{rt:6}  {rec}" for rt, recs in results.items() for rec in recs]
    return {"ok": True, "records": lines or ["No DNS records found."]}


def _whois_lookup(domain: str) -> dict:
    if not domain:
        return {"ok": False, "error": "No domain provided."}
    domain = domain.replace("https://","").replace("http://","").split("/")[0]
    try:
        result = whois_lib.whois(domain)
        return {"ok": True, "result": str(result)}
    except Exception as e:
        return {"ok": False, "error": str(e)}


# Manual tool POST endpoints (for frontend tool panel)
@app.post("/tool/hash")
async def tool_hash(data: dict):
    text, mode = data.get("text",""), data.get("mode","sha256")
    if not text: return {"ok": False, "error": "No input."}
    if mode=="md5":   result = hashlib.md5(text.encode()).hexdigest()
    elif mode=="sha1":result = hashlib.sha1(text.encode()).hexdigest()
    else:             result = hashlib.sha256(text.encode()).hexdigest()
    return {"ok": True, "result": result}

@app.post("/tool/base64")
async def tool_base64(data: dict):
    text, mode = data.get("text",""), data.get("mode","encode")
    if not text: return {"ok": False, "error": "No input."}
    try:
        result = base64.b64decode(text.encode()).decode() if mode=="decode" else base64.b64encode(text.encode()).decode()
        return {"ok": True, "result": result}
    except Exception as e:
        return {"ok": False, "error": str(e)}

@app.post("/tool/password")
async def tool_password(data: dict):
    return _password_check(data.get("text",""))

@app.post("/tool/jwt")
async def tool_jwt(data: dict):
    return _jwt_decode(data.get("text",""))

@app.post("/tool/headers")
async def tool_headers(data: dict):
    r = _headers_check(data.get("text",""))
    if not r["ok"]: return r
    lines = "\n".join(f"{k}: {v}" for k,v in r["headers"].items())
    missing = r.get("missing_security_headers",[])
    out = f"HTTP {r['status']} · {len(r['headers'])} headers\n{'─'*46}\n{lines}"
    if missing: out += f"\n\n⚠ Missing security headers:\n" + "\n".join(f"  • {h}" for h in missing)
    else:        out += "\n\n✅ All common security headers present"
    return {"ok": True, "result": out}

@app.post("/tool/logs")
async def tool_logs(data: dict):
    r = _log_analyze(data.get("text",""))
    return {"ok": r["ok"], "analysis": r.get("analysis",[]), "error": r.get("error")}

@app.post("/tool/whois")
async def tool_whois(data: dict):
    r = _whois_lookup(data.get("text",""))
    return r

@app.post("/tool/dns")
async def tool_dns(data: dict):
    return _dns_lookup(data.get("text",""))


# ═══════════════════════════════════════════════════════════
# START
# ═══════════════════════════════════════════════════════════

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8080)
