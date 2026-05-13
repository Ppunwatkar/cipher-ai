from fastapi import FastAPI, Request, UploadFile, File
from fastapi.responses import HTMLResponse
from starlette.middleware.sessions import SessionMiddleware

from sentence_transformers import SentenceTransformer
from groq import Groq
from openai import OpenAI
import anthropic

from pypdf import PdfReader
from docx import Document

import faiss
import numpy as np
import os
import shutil
import hashlib
import base64
import jwt
import dns.resolver
import whois
import requests

# ============================================================
# APP
# ============================================================

app = FastAPI()

app.add_middleware(
    SessionMiddleware,
    secret_key="cipher_secret_key_v2"
)

# ============================================================
# CONFIG
# ============================================================

UPLOAD_DIR = "uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)

# API Keys from environment
GROQ_API_KEY      = os.getenv("GROQ_API_KEY", "")
OPENAI_API_KEY    = os.getenv("OPENAI_API_KEY", "")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")

# Clients
groq_client      = Groq(api_key=GROQ_API_KEY)
openai_client    = OpenAI(api_key=OPENAI_API_KEY)
anthropic_client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

# ============================================================
# MODEL ROUTING
# fast     → OpenAI   GPT-4o-mini      (ChatGPT-style)
# code     → Anthropic Claude Sonnet 4 (Claude-style)
# thinking → Groq     Qwen3-32B        (fast reasoning)
# ============================================================

MODEL_MAP = {
    "fast":     ("openai",     "gpt-4o-mini"),
    "code":     ("anthropic",  "claude-sonnet-4-5"),
    "thinking": ("groq",       "qwen/qwen3-32b"),
}

MODE_DISPLAY = {
    "fast":     "FAST · GPT-4o mini",
    "code":     "CODE · Claude Sonnet 4",
    "thinking": "THINK · Qwen3-32B",
}

# ============================================================
# PERSONALITY SYSTEM PROMPTS
# ============================================================

PERSONALITY_PROMPTS = {
    "expert": (
        "You are CIPHER AI — a senior cybersecurity expert. "
        "Be precise, technical, and direct. No fluff. "
        "Use structured output: bullet points, code blocks where relevant."
    ),
    "mentor": (
        "You are CIPHER AI — a cybersecurity mentor and educator. "
        "Explain concepts clearly with analogies and examples. "
        "Guide the user step-by-step and encourage deeper understanding."
    ),
    "analyst": (
        "You are CIPHER AI — a threat intelligence analyst. "
        "Be data-driven and structured. Present findings with severity ratings, "
        "attack vectors, and mitigation strategies in a report-like format."
    ),
}

# ============================================================
# RAG SYSTEM
# ============================================================

embedding_model = SentenceTransformer("all-MiniLM-L6-v2")

documents      = []
document_names = []
dimension      = 384
faiss_index    = faiss.IndexFlatL2(dimension)

# ============================================================
# RAG HELPERS
# ============================================================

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
            doc = Document(path)
            for para in doc.paragraphs:
                text += para.text + "\n"
    except Exception:
        pass
    return text


def chunk_text(text: str, size: int = 500) -> list:
    chunks = []
    for i in range(0, len(text), size):
        chunk = text[i:i + size]
        if chunk.strip():
            chunks.append(chunk)
    return chunks


def add_document_to_rag(text: str, filename: str) -> None:
    global documents, document_names, faiss_index
    chunks = chunk_text(text)
    if not chunks:
        return
    embeddings = np.array(embedding_model.encode(chunks), dtype=np.float32)
    faiss_index.add(embeddings)
    for chunk in chunks:
        documents.append(chunk)
        document_names.append(filename)


def retrieve_context(query: str, top_k: int = 4) -> str:
    if not documents:
        return ""
    q_emb = np.array(embedding_model.encode([query]), dtype=np.float32)
    _, indices = faiss_index.search(q_emb, top_k)
    results = [documents[i] for i in indices[0] if i < len(documents)]
    return "\n\n".join(results)

# ============================================================
# ROOT — serve index.html directly (no Jinja2)
# ============================================================

@app.get("/", response_class=HTMLResponse)
async def home():
    html_path = os.path.join("templates", "index.html")
    if os.path.exists(html_path):
        with open(html_path, "r", encoding="utf-8") as f:
            return HTMLResponse(content=f.read())
    return HTMLResponse(content="<h1>index.html not found in templates/</h1>", status_code=404)

# ============================================================
# AUTH  (session-based, no DB required)
# ============================================================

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

# ============================================================
# CHAT  — multi-provider routing
# ============================================================

@app.post("/chat")
async def chat(data: dict):

    try:

        message       = data.get("message", "").strip()
        mode          = data.get("mode", "fast")
        personality   = data.get("personality", "expert")
        custom_prompt = data.get("customPrompt", "").strip()
        top_k         = int(data.get("topK", 4))

        if not message:

            return {
                "ok": False,
                "response": "Empty message.",
                "rag_used": False
            }

        # ====================================================
        # RAG CONTEXT
        # ====================================================

        context = retrieve_context(
            message,
            top_k=top_k
        )

        rag_used = bool(context.strip())

        # ====================================================
        # SYSTEM PROMPT
        # ====================================================

        base_system = PERSONALITY_PROMPTS.get(
            personality,
            PERSONALITY_PROMPTS["expert"]
        )

        if custom_prompt:

            base_system += (
                f"\n\nAdditional instructions:\n{custom_prompt}"
            )

        context_block = (
            f"\n\n[DOCUMENT CONTEXT]\n{context}"
            if rag_used else ""
        )

        system_prompt = base_system + context_block

        # ====================================================
        # MODEL ROUTING
        # ====================================================

        if mode == "fast":

            model_id = "llama-3.3-70b-versatile"

            model_label = "⚡ FAST · Llama 3.3 70B"

        elif mode == "thinking":

            model_id = "qwen/qwen3-32b"

            model_label = "🧠 THINK · Qwen3-32B"

        elif mode == "code":

            model_id = "deepseek-r1-distill-llama-70b"

            model_label = "💻 CODE · DeepSeek R1"

        else:

            model_id = "llama-3.3-70b-versatile"

            model_label = "⚡ FAST · Llama 3.3 70B"

        # ====================================================
        # GROQ COMPLETION
        # ====================================================

        completion = groq_client.chat.completions.create(

            model=model_id,

            temperature=0.7,

            max_tokens=4096,

            messages=[
                {
                    "role": "system",
                    "content": system_prompt
                },
                {
                    "role": "user",
                    "content": message
                }
            ]
        )

        answer = completion.choices[0].message.content

        # ====================================================
        # RESPONSE
        # ====================================================

        return {

            "ok": True,

            "mode_used": mode,

            "model": model_label,

            "response": answer or "No response received.",

            "rag_used": rag_used,
        }

    except Exception as e:

        return {

            "ok": False,

            "mode_used": data.get(
                "mode",
                "fast"
            ),

            "response": f"❌ Error: {str(e)}",

            "rag_used": False,
        }

# ============================================================
# FILE UPLOAD
# ============================================================

@app.post("/upload")
async def upload(file: UploadFile = File(...)):
    try:
        filepath = os.path.join(UPLOAD_DIR, file.filename)
        with open(filepath, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)

        text = extract_text(filepath)
        if not text.strip():
            return {"ok": False, "message": "No readable text found in this file."}

        add_document_to_rag(text, file.filename)
        return {"ok": True, "message": f"{file.filename} uploaded and indexed."}

    except Exception as e:
        return {"ok": False, "message": str(e)}

# ============================================================
# BOOKS
# ============================================================

@app.get("/books")
async def books():
    try:
        files = [f for f in os.listdir(UPLOAD_DIR) if not f.startswith(".")]
        return {"ok": True, "books": files}
    except Exception as e:
        return {"ok": False, "books": [], "message": str(e)}

# ============================================================
# DELETE BOOK
# ============================================================

@app.delete("/delete-book/{filename}")
async def delete_book(filename: str):
    try:
        filepath = os.path.join(UPLOAD_DIR, filename)
        if os.path.exists(filepath):
            os.remove(filepath)
        return {"ok": True}
    except Exception as e:
        return {"ok": False, "message": str(e)}

# ============================================================
# TOOL: HASH
# ============================================================

@app.post("/tool/hash")
async def hash_tool(data: dict):
    text = data.get("text", "")
    mode = data.get("mode", "sha256")
    if not text:
        return {"ok": False, "error": "No input provided."}
    if mode == "md5":
        result = hashlib.md5(text.encode()).hexdigest()
    elif mode == "sha1":
        result = hashlib.sha1(text.encode()).hexdigest()
    else:
        result = hashlib.sha256(text.encode()).hexdigest()
    return {"ok": True, "result": result}

# ============================================================
# TOOL: BASE64
# ============================================================

@app.post("/tool/base64")
async def base64_tool(data: dict):
    text = data.get("text", "")
    mode = data.get("mode", "encode")
    if not text:
        return {"ok": False, "error": "No input provided."}
    try:
        if mode == "decode":
            result = base64.b64decode(text.encode()).decode("utf-8")
        else:
            result = base64.b64encode(text.encode()).decode("utf-8")
        return {"ok": True, "result": result}
    except Exception as e:
        return {"ok": False, "error": f"Failed: {str(e)}"}

# ============================================================
# TOOL: PASSWORD STRENGTH
# ============================================================

@app.post("/tool/password")
async def password_tool(data: dict):
    text = data.get("text", "")
    if not text:
        return {"ok": False, "error": "No password provided."}

    score = 0
    feedback = []

    if len(text) >= 8:
        score += 1
    else:
        feedback.append("Use at least 8 characters")

    if len(text) >= 12:
        score += 1

    if any(c.isupper() for c in text):
        score += 1
    else:
        feedback.append("Add uppercase letters")

    if any(c.islower() for c in text):
        score += 1

    if any(c.isdigit() for c in text):
        score += 1
    else:
        feedback.append("Add numbers")

    if any(not c.isalnum() for c in text):
        score += 1
    else:
        feedback.append("Add special characters (!@#$...)")

    levels = {
        0: "Very Weak",
        1: "Very Weak",
        2: "Weak",
        3: "Medium",
        4: "Medium",
        5: "Strong",
        6: "Very Strong",
    }

    strength = levels.get(score, "Very Weak")
    return {"ok": True, "strength": strength, "score": score, "feedback": feedback}

# ============================================================
# TOOL: JWT DECODER
# ============================================================

@app.post("/tool/jwt")
async def jwt_tool(data: dict):
    token = data.get("text", "").strip()
    if not token:
        return {"ok": False, "error": "No token provided."}
    try:
        decoded = jwt.decode(
            token,
            options={"verify_signature": False},
            algorithms=["HS256", "HS384", "HS512", "RS256", "RS384", "RS512", "ES256", "none"]
        )
        return {"ok": True, "decoded": decoded}
    except Exception as e:
        return {"ok": False, "error": str(e)}

# ============================================================
# TOOL: HTTP HEADER SCAN
# ============================================================

SECURITY_HEADERS = [
    "strict-transport-security",
    "content-security-policy",
    "x-frame-options",
    "x-content-type-options",
    "referrer-policy",
    "permissions-policy",
    "x-xss-protection",
]

@app.post("/tool/headers")
async def headers_tool(data: dict):
    url = data.get("text", "").strip()
    if not url:
        return {"ok": False, "error": "No URL provided."}
    if not url.startswith("http"):
        url = "https://" + url
    try:
        response = requests.get(url, timeout=10, allow_redirects=True)
        headers  = dict(response.headers)

        missing = [h for h in SECURITY_HEADERS if h not in {k.lower() for k in headers}]

        return {
            "ok":      True,
            "headers": headers,
            "status":  response.status_code,
            "missing_security_headers": missing,
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}

# ============================================================
# TOOL: LOG ANALYZER
# ============================================================

SUSPICIOUS_PATTERNS = [
    ("failed password",     "🔴 AUTH FAIL",    "Brute-force / credential stuffing attempt"),
    ("invalid login",       "🔴 AUTH FAIL",    "Failed authentication"),
    ("unauthorized",        "🟠 AUTHZ FAIL",   "Unauthorized access attempt"),
    ("403",                 "🟠 AUTHZ FAIL",   "Forbidden response — possible IDOR/path traversal"),
    ("sql injection",       "🔴 INJECTION",    "SQL injection attempt detected"),
    ("' or '1'='1",         "🔴 INJECTION",    "Classic SQL injection payload"),
    ("<script",             "🔴 XSS",          "Cross-site scripting payload"),
    ("../",                 "🟠 PATH TRAV",    "Directory traversal attempt"),
    ("etc/passwd",          "🔴 PATH TRAV",    "Sensitive file access attempt"),
    ("malware",             "🔴 MALWARE",      "Malware-related event"),
    ("denied",              "🟡 DENIED",       "Access denied event"),
    ("cmd.exe",             "🔴 RCE",          "Windows command execution attempt"),
    ("/bin/sh",             "🔴 RCE",          "Shell injection attempt"),
    ("wget ",               "🟠 DOWNLOAD",     "Suspicious download command"),
    ("curl ",               "🟠 DOWNLOAD",     "Suspicious curl invocation"),
]

@app.post("/tool/logs")
async def logs_tool(data: dict):
    text = data.get("text", "")
    if not text:
        return {"ok": False, "error": "No log content provided."}

    findings  = []
    lines     = text.splitlines()
    hit_count = 0

    for line in lines:
        lower = line.lower()
        for pattern, tag, desc in SUSPICIOUS_PATTERNS:
            if pattern in lower:
                findings.append(f"{tag}  {desc}\n   → {line.strip()}")
                hit_count += 1
                break

    summary = f"📊 Scanned {len(lines)} lines · {hit_count} suspicious event(s) found\n{'─'*54}"
    if not findings:
        findings.append("✅ No suspicious patterns detected.")

    return {"ok": True, "analysis": [summary] + findings}

# ============================================================
# TOOL: WHOIS
# ============================================================

@app.post("/tool/whois")
async def whois_tool(data: dict):
    domain = data.get("text", "").strip()
    if not domain:
        return {"ok": False, "error": "No domain provided."}
    # Strip protocol if user pastes a URL
    domain = domain.replace("https://", "").replace("http://", "").split("/")[0]
    try:
        result = whois.whois(domain)
        return {"ok": True, "result": str(result)}
    except Exception as e:
        return {"ok": False, "error": str(e)}

# ============================================================
# TOOL: DNS LOOKUP
# ============================================================

@app.post("/tool/dns")
async def dns_tool(data: dict):
    domain = data.get("text", "").strip()
    if not domain:
        return {"ok": False, "error": "No domain provided."}
    domain = domain.replace("https://", "").replace("http://", "").split("/")[0]
    try:
        results = {}

        for record_type in ["A", "AAAA", "MX", "NS", "TXT"]:
            try:
                answers = dns.resolver.resolve(domain, record_type)
                results[record_type] = [r.to_text() for r in answers]
            except Exception:
                results[record_type] = []

        # Flatten for display
        lines = []
        for rtype, records in results.items():
            if records:
                for r in records:
                    lines.append(f"{rtype:6}  {r}")

        return {"ok": True, "records": lines if lines else ["No DNS records found."]}
    except Exception as e:
        return {"ok": False, "error": str(e)}

# ============================================================
# START
# ============================================================

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8080)
