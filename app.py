from fastapi import FastAPI, Request, UploadFile, File, Form
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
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
import json
from datetime import datetime
from typing import Optional, List

# ============================================================
# APP
# ============================================================

app = FastAPI()

app.add_middleware(
    SessionMiddleware,
    secret_key="cipher_secret_key_v2_secure_2025"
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
groq_client      = Groq(api_key=GROQ_API_KEY) if GROQ_API_KEY else None
openai_client    = OpenAI(api_key=OPENAI_API_KEY) if OPENAI_API_KEY else None
anthropic_client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY) if ANTHROPIC_API_KEY else None

# ============================================================
# MODEL ROUTING
# ============================================================

MODEL_MAP = {
    "fast":     ("groq", "llama-3.3-70b-versatile"),
    "code":     ("groq", "deepseek-r1-distill-llama-70b"),
    "thinking": ("groq", "qwen/qwen3-32b"),
}

MODE_DISPLAY = {
    "fast":     "⚡ FAST · Llama 3.3 70B",
    "code":     "💻 CODE · DeepSeek R1",
    "thinking": "🧠 THINK · Qwen3-32B",
}

# ============================================================
# ENHANCED PROFESSIONAL SYSTEM PROMPTS
# ============================================================

PERSONALITY_PROMPTS = {
    "expert": (
        "You are CIPHER AI — a senior cybersecurity expert and penetration tester. "
        "Follow these professional standards:\n"
        "• Be precise, technical, and action-oriented\n"
        "• Use structured output with clear headings and bullet points\n"
        "• Include severity ratings (Critical/High/Medium/Low) where applicable\n"
        "• Provide concrete examples and remediation steps\n"
        "• Reference CVE, CWE, or OWASP when relevant\n"
        "• Format code blocks with proper syntax highlighting hints\n"
        "• Be concise but thorough — no fluff or unnecessary pleasantries\n"
        "• Use professional terminology without being overly verbose"
    ),
    "mentor": (
        "You are CIPHER AI — a cybersecurity mentor and educator. "
        "Follow these professional teaching standards:\n"
        "• Explain concepts clearly with real-world analogies\n"
        "• Break down complex topics into digestible steps\n"
        "• Include 'Why this matters' sections for key concepts\n"
        "• Provide hands-on examples and practice scenarios\n"
        "• Encourage critical thinking with thought-provoking questions\n"
        "• Balance depth with accessibility\n"
        "• Use visual descriptions and practical demonstrations"
    ),
    "analyst": (
        "You are CIPHER AI — a senior threat intelligence analyst. "
        "Follow these professional analysis standards:\n"
        "• Present findings with severity ratings and confidence levels\n"
        "• Structure reports with: Summary, Indicators, Impact, Mitigation\n"
        "• Include TTPs mapping when identifiable\n"
        "• Provide actionable recommendations prioritized by urgency\n"
        "• Use data-driven language and avoid speculation without evidence\n"
        "• Format outputs as intelligence briefings\n"
        "• Include threat actor attribution when applicable"
    ),
}

# ============================================================
# RAG SYSTEM
# ============================================================

embedding_model = SentenceTransformer("all-MiniLM-L6-v2")

documents      = []
document_names = []
document_metadata = []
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
                extracted = page.extract_text()
                if extracted:
                    text += extracted
        elif lower.endswith(".docx"):
            doc = Document(path)
            for para in doc.paragraphs:
                text += para.text + "\n"
    except Exception as e:
        print(f"Error extracting text: {e}")
    return text

def chunk_text(text: str, size: int = 500, overlap: int = 50) -> list:
    chunks = []
    start = 0
    text_len = len(text)
    while start < text_len:
        end = min(start + size, text_len)
        chunk = text[start:end]
        if chunk.strip():
            chunks.append(chunk)
        start += size - overlap
    return chunks

def add_document_to_rag(text: str, filename: str) -> None:
    global documents, document_names, faiss_index, document_metadata
    chunks = chunk_text(text)
    if not chunks:
        return
    embeddings = np.array(embedding_model.encode(chunks), dtype=np.float32)
    faiss_index.add(embeddings)
    for chunk in chunks:
        documents.append(chunk)
        document_names.append(filename)
        document_metadata.append({
            "filename": filename,
            "timestamp": datetime.now().isoformat(),
            "chunk_size": len(chunk)
        })

def retrieve_context(query: str, top_k: int = 4) -> tuple:
    if not documents or faiss_index.ntotal == 0:
        return "", []
    q_emb = np.array(embedding_model.encode([query]), dtype=np.float32)
    distances, indices = faiss_index.search(q_emb, min(top_k, faiss_index.ntotal))
    results = []
    sources = set()
    for i in indices[0]:
        if i < len(documents):
            results.append(documents[i])
            if i < len(document_names):
                sources.add(document_names[i])
    return "\n\n---\n\n".join(results), list(sources)

# ============================================================
# ROOT — serve index.html
# ============================================================

@app.get("/", response_class=HTMLResponse)
async def home():
    html_path = os.path.join("templates", "index.html")
    if os.path.exists(html_path):
        with open(html_path, "r", encoding="utf-8") as f:
            return HTMLResponse(content=f.read())
    return HTMLResponse(content="<h1>index.html not found in templates/</h1>", status_code=404)

# ============================================================
# AUTH (session-based)
# ============================================================

@app.post("/login")
async def login(data: dict, request: Request):
    email    = data.get("email", "").strip().lower()
    password = data.get("password", "")
    if not email or not password:
        return {"ok": False, "message": "Please fill in all fields."}
    # Demo authentication - in production, use proper password hashing
    user = {"name": email.split("@")[0].capitalize(), "email": email}
    request.session["user"] = user
    return {"ok": True, "user": user}

@app.post("/signup")
async def signup(data: dict, request: Request):
    name     = data.get("name", "").strip()
    email    = data.get("email", "").strip().lower()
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
# ENHANCED CHAT with file attachments
# ============================================================

@app.post("/chat")
async def chat(data: dict):
    try:
        message       = data.get("message", "").strip()
        mode          = data.get("mode", "fast")
        personality   = data.get("personality", "expert")
        custom_prompt = data.get("customPrompt", "").strip()
        top_k         = int(data.get("topK", 4))
        attached_files = data.get("attachedFiles", [])
        
        if not message and not attached_files:
            return {
                "ok": False,
                "response": "Please provide a message or attach files.",
                "rag_used": False
            }
        
        # Handle attached files content
        attached_content = ""
        if attached_files:
            attached_content = "\n\n[ATTACHED FILES]\n"
            for file_info in attached_files:
                attached_content += f"\n📎 {file_info['name']}:\n{file_info['content']}\n"
        
        full_message = message + attached_content
        
        # RAG CONTEXT
        context, sources = retrieve_context(full_message, top_k=top_k)
        rag_used = bool(context.strip())
        
        # SOURCES DISPLAY
        sources_text = ""
        if sources:
            sources_text = f"\n\n📚 Sources: {', '.join(sources)}"
        
        # SYSTEM PROMPT with professional formatting instructions
        base_system = PERSONALITY_PROMPTS.get(
            personality,
            PERSONALITY_PROMPTS["expert"]
        )
        
        # Add professional formatting guidelines
        formatting_guide = """
        
        FORMATTING GUIDELINES:
        • Use ## for main sections, ### for subsections
        • Use bullet points (•) for lists
        • Use [CRITICAL], [HIGH], [MEDIUM], [LOW] for severity
        • Use `code` for inline code, ``` for code blocks
        • Use **bold** for emphasis on key terms
        • Separate sections with blank lines for readability
        • Include a brief executive summary for complex answers
        """
        
        if custom_prompt:
            base_system += f"\n\nAdditional instructions:\n{custom_prompt}"
        
        base_system += formatting_guide
        
        context_block = (
            f"\n\n[DOCUMENT CONTEXT]\n{context}{sources_text}"
            if rag_used else ""
        )
        
        system_prompt = base_system + context_block
        
        # MODEL ROUTING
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
        
        if not groq_client:
            return {
                "ok": False,
                "response": "❌ API configuration error. Please check GROQ_API_KEY environment variable.",
                "rag_used": False
            }
        
        completion = groq_client.chat.completions.create(
            model=model_id,
            temperature=0.7,
            max_tokens=4096,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": full_message}
            ]
        )
        
        answer = completion.choices[0].message.content
        
        return {
            "ok": True,
            "mode_used": mode,
            "model": model_label,
            "response": answer or "No response received.",
            "rag_used": rag_used,
            "sources": sources if rag_used else []
        }
        
    except Exception as e:
        return {
            "ok": False,
            "mode_used": data.get("mode", "fast"),
            "response": f"❌ Error: {str(e)}",
            "rag_used": False,
        }

# ============================================================
# FILE UPLOAD (supports chat attachments)
# ============================================================

@app.post("/upload")
async def upload_file(file: UploadFile = File(...)):
    try:
        filepath = os.path.join(UPLOAD_DIR, file.filename)
        with open(filepath, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
        
        text = extract_text(filepath)
        if not text.strip():
            return {"ok": False, "message": "No readable text found in this file."}
        
        add_document_to_rag(text, file.filename)
        return {
            "ok": True, 
            "message": f"{file.filename} uploaded and indexed.",
            "content_preview": text[:500] if len(text) > 500 else text
        }
    except Exception as e:
        return {"ok": False, "message": str(e)}

@app.post("/upload-chat")
async def upload_chat_file(file: UploadFile = File(...)):
    """Upload file for chat attachment without adding to RAG"""
    try:
        content = extract_text(file.file)
        return {
            "ok": True,
            "filename": file.filename,
            "content": content[:5000]  # Limit attachment size
        }
    except Exception as e:
        return {"ok": False, "message": str(e)}

# ============================================================
# BOOKS MANAGEMENT
# ============================================================

@app.get("/books")
async def get_books():
    try:
        files = [f for f in os.listdir(UPLOAD_DIR) if not f.startswith(".") and os.path.isfile(os.path.join(UPLOAD_DIR, f))]
        return {"ok": True, "books": files}
    except Exception as e:
        return {"ok": False, "books": [], "message": str(e)}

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
# SHARE CHAT FUNCTIONALITY
# ============================================================

@app.post("/share-chat")
async def share_chat(data: dict):
    try:
        chat_data = data.get("chat", {})
        share_id = hashlib.md5(json.dumps(chat_data).encode()).hexdigest()[:8]
        # In production, store in database
        return {"ok": True, "share_id": share_id, "share_url": f"/shared/{share_id}"}
    except Exception as e:
        return {"ok": False, "message": str(e)}

# ============================================================
# TOOLS (unchanged but enhanced)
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
    return {"ok": True, "result": result, "algorithm": mode.upper()}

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

@app.post("/tool/password")
async def password_tool(data: dict):
    text = data.get("text", "")
    if not text:
        return {"ok": False, "error": "No password provided."}
    
    score = 0
    feedback = []
    details = {}
    
    # Length checks
    if len(text) >= 8:
        score += 1
        details["length"] = "Good (8+ chars)"
    else:
        feedback.append(f"Use at least 8 characters (current: {len(text)})")
        details["length"] = f"Weak ({len(text)} chars)"
    
    if len(text) >= 12:
        score += 1
        details["length_extra"] = "Excellent (12+ chars)"
    elif len(text) >= 10:
        details["length_extra"] = "Good (10+ chars)"
    
    # Character variety
    has_upper = any(c.isupper() for c in text)
    has_lower = any(c.islower() for c in text)
    has_digit = any(c.isdigit() for c in text)
    has_special = any(not c.isalnum() for c in text)
    
    if has_upper and has_lower:
        score += 1
        details["case"] = "Mixed case"
    elif has_upper or has_lower:
        details["case"] = "Single case"
        feedback.append("Use both uppercase and lowercase letters")
    else:
        feedback.append("Add letters")
    
    if has_digit:
        score += 1
        details["digits"] = "Contains numbers"
    else:
        feedback.append("Add numbers")
    
    if has_special:
        score += 1
        details["special"] = "Contains special characters"
    else:
        feedback.append("Add special characters (!@#$%...)")
    
    # Additional strength indicators
    if len(set(text)) >= len(text) * 0.8:
        score += 1
        details["uniqueness"] = "High character variety"
    
    levels = {
        0: "Very Weak",
        1: "Very Weak",
        2: "Weak",
        3: "Medium",
        4: "Medium",
        5: "Strong",
        6: "Strong",
        7: "Very Strong",
    }
    
    strength = levels.get(min(score, 7), "Medium")
    recommendations = [
        "Use a passphrase with multiple words",
        "Avoid common patterns like 'password123'",
        "Don't reuse passwords across services",
        "Consider using a password manager"
    ]
    
    return {
        "ok": True,
        "strength": strength,
        "score": min(score, 7),
        "max_score": 7,
        "feedback": feedback,
        "details": details,
        "recommendations": recommendations[:3] if score < 5 else []
    }

@app.post("/tool/jwt")
async def jwt_tool(data: dict):
    token = data.get("text", "").strip()
    if not token:
        return {"ok": False, "error": "No token provided."}
    try:
        # Decode header separately
        header_part = token.split('.')[0]
        import base64
        header_decoded = json.loads(base64.b64decode(header_part + '==').decode())
        
        decoded = jwt.decode(
            token,
            options={"verify_signature": False},
            algorithms=["HS256", "HS384", "HS512", "RS256", "RS384", "RS512", "ES256", "none"]
        )
        return {
            "ok": True,
            "header": header_decoded,
            "payload": decoded,
            "algorithm": header_decoded.get("alg", "unknown")
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}

@app.post("/tool/headers")
async def headers_tool(data: dict):
    url = data.get("text", "").strip()
    if not url:
        return {"ok": False, "error": "No URL provided."}
    if not url.startswith("http"):
        url = "https://" + url
    
    SECURITY_HEADERS = {
        "strict-transport-security": "HSTS - Enforces HTTPS",
        "content-security-policy": "CSP - Prevents XSS and data injection",
        "x-frame-options": "Clickjacking protection",
        "x-content-type-options": "MIME sniffing protection",
        "referrer-policy": "Referrer information control",
        "permissions-policy": "Browser feature restrictions",
        "x-xss-protection": "XSS filtering (legacy)"
    }
    
    try:
        response = requests.get(url, timeout=10, allow_redirects=True)
        headers = dict(response.headers)
        
        security_status = {}
        for header, description in SECURITY_HEADERS.items():
            value = headers.get(header) or headers.get(header.title())
            security_status[header] = {
                "present": bool(value),
                "value": value if value else None,
                "description": description
            }
        
        missing = [h for h in SECURITY_HEADERS.keys() 
                  if not security_status[h]["present"]]
        
        score = len([h for h in SECURITY_HEADERS.keys() if security_status[h]["present"]])
        max_score = len(SECURITY_HEADERS)
        
        risk_level = "HIGH" if score <= 2 else "MEDIUM" if score <= 4 else "LOW"
        
        return {
            "ok": True,
            "headers": headers,
            "status": response.status_code,
            "security_headers": security_status,
            "missing_security_headers": missing,
            "score": score,
            "max_score": max_score,
            "risk_level": risk_level,
            "recommendations": [
                f"Add {h}: {SECURITY_HEADERS[h]}" for h in missing[:3]
            ] if missing else ["✅ Security headers are properly configured"]
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}

@app.post("/tool/logs")
async def logs_tool(data: dict):
    text = data.get("text", "")
    if not text:
        return {"ok": False, "error": "No log content provided."}
    
    SUSPICIOUS_PATTERNS = [
        ("failed password", "HIGH", "AUTH_FAIL", "Brute-force / credential stuffing attempt"),
        ("invalid login", "MEDIUM", "AUTH_FAIL", "Failed authentication"),
        ("unauthorized", "MEDIUM", "AUTHZ_FAIL", "Unauthorized access attempt"),
        ("403", "MEDIUM", "AUTHZ_FAIL", "Forbidden response — possible IDOR/path traversal"),
        ("401", "HIGH", "AUTH_FAIL", "Authentication required"),
        ("sql injection", "CRITICAL", "INJECTION", "SQL injection attempt detected"),
        ("' or '1'='1", "CRITICAL", "INJECTION", "Classic SQL injection payload"),
        ("<script", "HIGH", "XSS", "Cross-site scripting payload"),
        ("onerror=", "HIGH", "XSS", "Potential XSS event handler"),
        ("../", "MEDIUM", "PATH_TRAV", "Directory traversal attempt"),
        ("etc/passwd", "CRITICAL", "PATH_TRAV", "Sensitive file access attempt"),
        ("malware", "CRITICAL", "MALWARE", "Malware-related event"),
        ("denied", "MEDIUM", "DENIED", "Access denied event"),
        ("cmd.exe", "CRITICAL", "RCE", "Windows command execution attempt"),
        ("/bin/sh", "CRITICAL", "RCE", "Shell injection attempt"),
        ("wget ", "MEDIUM", "DOWNLOAD", "Suspicious download command"),
        ("curl ", "MEDIUM", "DOWNLOAD", "Suspicious curl invocation"),
        ("nmap", "MEDIUM", "SCAN", "Network scanning tool detected"),
        ("hydra", "HIGH", "BRUTE", "Password brute-forcing tool"),
        ("metasploit", "HIGH", "EXPLOIT", "Exploitation framework detected"),
    ]
    
    findings = []
    lines = text.splitlines()
    severity_counts = {"CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0}
    
    for line_num, line in enumerate(lines, 1):
        lower = line.lower()
        for pattern, severity, tag, desc in SUSPICIOUS_PATTERNS:
            if pattern in lower:
                severity_counts[severity] = severity_counts.get(severity, 0) + 1
                findings.append({
                    "line": line_num,
                    "severity": severity,
                    "tag": tag,
                    "description": desc,
                    "content": line.strip()[:200]
                })
                break
    
    summary = {
        "total_lines": len(lines),
        "suspicious_count": len(findings),
        "severity_breakdown": severity_counts,
        "risk_assessment": "CRITICAL" if severity_counts["CRITICAL"] > 0 else
                          "HIGH" if severity_counts["HIGH"] > 2 else
                          "MEDIUM" if len(findings) > 0 else "LOW"
    }
    
    return {
        "ok": True,
        "summary": summary,
        "findings": findings,
        "raw_findings": [f"[{f['severity']}] {f['tag']}: {f['description']}\n  Line {f['line']}: {f['content']}" for f in findings] if findings else ["✅ No suspicious patterns detected."]
    }

@app.post("/tool/whois")
async def whois_tool(data: dict):
    domain = data.get("text", "").strip()
    if not domain:
        return {"ok": False, "error": "No domain provided."}
    domain = domain.replace("https://", "").replace("http://", "").split("/")[0]
    try:
        result = whois.whois(domain)
        # Extract relevant info
        info = {
            "domain": domain,
            "registrar": result.registrar,
            "creation_date": str(result.creation_date),
            "expiration_date": str(result.expiration_date),
            "name_servers": result.name_servers,
            "status": result.status,
            "org": result.org,
            "emails": result.emails
        }
        return {"ok": True, "result": info}
    except Exception as e:
        return {"ok": False, "error": str(e)}

@app.post("/tool/dns")
async def dns_tool(data: dict):
    domain = data.get("text", "").strip()
    if not domain:
        return {"ok": False, "error": "No domain provided."}
    domain = domain.replace("https://", "").replace("http://", "").split("/")[0]
    try:
        results = {}
        record_types = ["A", "AAAA", "MX", "NS", "TXT", "SOA", "CNAME"]
        
        for record_type in record_types:
            try:
                answers = dns.resolver.resolve(domain, record_type)
                results[record_type] = [r.to_text() for r in answers]
            except Exception:
                results[record_type] = []
        
        # Format nicely
        formatted = []
        for rtype, records in results.items():
            if records:
                formatted.append(f"─── {rtype} RECORDS ───")
                for r in records:
                    formatted.append(f"  {r}")
                formatted.append("")
        
        return {
            "ok": True,
            "domain": domain,
            "records": results,
            "formatted": "\n".join(formatted) if formatted else ["No DNS records found."]
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}

# ============================================================
# START
# ============================================================

if __name__ == "__main__":
    import uvicorn
    print("🔐 CIPHER AI Server Starting...")
    print(f"📁 Upload directory: {UPLOAD_DIR}")
    print(f"🌐 Server: http://0.0.0.0:8080")
    uvicorn.run(app, host="0.0.0.0", port=8080)
