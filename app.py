from fastapi import FastAPI, Request, UploadFile, File
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from sentence_transformers import SentenceTransformer
from groq import Groq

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

# ============================================
# APP
# ============================================

app = FastAPI()

app.add_middleware(
    SessionMiddleware,
    secret_key="cipher_secret_key"
)

templates = Jinja2Templates(directory="templates")

# ============================================
# CONFIG
# ============================================

UPLOAD_DIR = "uploads"

os.makedirs(
    UPLOAD_DIR,
    exist_ok=True
)

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")

groq_client = Groq(
    api_key=GROQ_API_KEY
)

# ============================================
# RAG SYSTEM
# ============================================

embedding_model = SentenceTransformer(
    "all-MiniLM-L6-v2"
)

documents = []
document_names = []

dimension = 384

faiss_index = faiss.IndexFlatL2(dimension)

# ============================================
# HELPERS
# ============================================

def extract_text(path):

    text = ""

    try:

        lower = path.lower()

        if lower.endswith(".txt"):

            with open(
                path,
                "r",
                encoding="utf-8",
                errors="ignore"
            ) as f:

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


def chunk_text(text, size=500):

    chunks = []

    for i in range(0, len(text), size):

        chunk = text[i:i + size]

        if chunk.strip():

            chunks.append(chunk)

    return chunks


def add_document_to_rag(text, filename):

    global documents
    global document_names
    global faiss_index

    chunks = chunk_text(text)

    if not chunks:
        return

    embeddings = embedding_model.encode(chunks)

    embeddings = np.array(
        embeddings,
        dtype=np.float32
    )

    faiss_index.add(embeddings)

    for chunk in chunks:

        documents.append(chunk)

        document_names.append(filename)


def retrieve_context(query, top_k=4):

    global documents

    if len(documents) == 0:
        return ""

    query_embedding = embedding_model.encode([query])

    query_embedding = np.array(
        query_embedding,
        dtype=np.float32
    )

    distances, indices = faiss_index.search(
        query_embedding,
        top_k
    )

    results = []

    for idx in indices[0]:

        if idx < len(documents):

            results.append(documents[idx])

    return "\n\n".join(results)

# ============================================
# ROOT
# ============================================

@app.get("/", response_class=HTMLResponse)
async def home(request: Request):

    return templates.TemplateResponse(
        "index.html",
        {
            "request": request
        }
    )

# ============================================
# AUTH
# ============================================

@app.post("/login")
async def login(data: dict, request: Request):

    email = data.get("email", "")
    password = data.get("password", "")

    if not email or not password:

        return {
            "ok": False,
            "message": "Missing credentials"
        }

    user = {
        "name": email.split("@")[0],
        "email": email
    }

    request.session["user"] = user

    return {
        "ok": True,
        "user": user
    }


@app.post("/signup")
async def signup(data: dict, request: Request):

    name = data.get("name", "")
    email = data.get("email", "")
    password = data.get("password", "")

    if not name or not email or not password:

        return {
            "ok": False,
            "message": "Missing fields"
        }

    user = {
        "name": name,
        "email": email
    }

    request.session["user"] = user

    return {
        "ok": True,
        "user": user
    }


@app.post("/logout")
async def logout(request: Request):

    request.session.clear()

    return {
        "ok": True
    }


@app.get("/me")
async def me(request: Request):

    user = request.session.get("user")

    if user:

        return {
            "ok": True,
            "user": user
        }

    return {
        "ok": False
    }

# ============================================
# CHAT
# ============================================

@app.post("/chat")
async def chat(data: dict):

    try:

        message = data.get("message", "")
        mode = data.get("mode", "fast")

        context = retrieve_context(message)

        rag_used = bool(context.strip())

        full_prompt = f"""
You are CIPHER AI.

Use the provided context when relevant.

Context:
{context}

User:
{message}
"""

        model_map = {
            "fast": "llama3-8b-8192",
            "thinking": "mixtral-8x7b-32768",
            "code": "llama3-70b-8192"
        }

        selected_model = model_map.get(
            mode,
            "llama3-8b-8192"
        )

        completion = groq_client.chat.completions.create(
            model=selected_model,
            messages=[
                {
                    "role": "user",
                    "content": full_prompt
                }
            ]
        )

        answer = completion.choices[0].message.content

        return {
            "ok": True,
            "model": selected_model,
            "response": answer,
            "rag_used": rag_used
        }

    except Exception as e:

        return {
            "ok": False,
            "response": str(e),
            "rag_used": False
        }

# ============================================
# FILE UPLOAD
# ============================================

@app.post("/upload")
async def upload(file: UploadFile = File(...)):

    try:

        filepath = os.path.join(
            UPLOAD_DIR,
            file.filename
        )

        with open(filepath, "wb") as buffer:

            shutil.copyfileobj(
                file.file,
                buffer
            )

        text = extract_text(filepath)

        if not text.strip():

            return {
                "ok": False,
                "message": "No readable text found"
            }

        add_document_to_rag(
            text,
            file.filename
        )

        return {
            "ok": True,
            "message": f"{file.filename} uploaded successfully"
        }

    except Exception as e:

        return {
            "ok": False,
            "message": str(e)
        }

# ============================================
# BOOKS
# ============================================

@app.get("/books")
async def books():

    try:

        files = os.listdir(UPLOAD_DIR)

        return {
            "ok": True,
            "books": files
        }

    except Exception:

        return {
            "ok": False,
            "books": []
        }

# ============================================
# DELETE BOOK
# ============================================

@app.delete("/delete-book/{filename}")
async def delete_book(filename: str):

    try:

        filepath = os.path.join(
            UPLOAD_DIR,
            filename
        )

        if os.path.exists(filepath):

            os.remove(filepath)

        return {
            "ok": True
        }

    except Exception as e:

        return {
            "ok": False,
            "message": str(e)
        }

# ============================================
# HASH TOOL
# ============================================

@app.post("/tool/hash")
async def hash_tool(data: dict):

    text = data.get("text", "")
    mode = data.get("mode", "sha256")

    if mode == "md5":

        result = hashlib.md5(
            text.encode()
        ).hexdigest()

    else:

        result = hashlib.sha256(
            text.encode()
        ).hexdigest()

    return {
        "ok": True,
        "result": result
    }

# ============================================
# BASE64 TOOL
# ============================================

@app.post("/tool/base64")
async def base64_tool(data: dict):

    text = data.get("text", "")
    mode = data.get("mode", "encode")

    try:

        if mode == "decode":

            result = base64.b64decode(
                text.encode()
            ).decode()

        else:

            result = base64.b64encode(
                text.encode()
            ).decode()

        return {
            "ok": True,
            "result": result
        }

    except Exception as e:

        return {
            "ok": False,
            "error": str(e)
        }

# ============================================
# PASSWORD TOOL
# ============================================

@app.post("/tool/password")
async def password_tool(data: dict):

    text = data.get("text", "")

    score = 0

    if len(text) >= 8:
        score += 1

    if any(c.isupper() for c in text):
        score += 1

    if any(c.isdigit() for c in text):
        score += 1

    if any(not c.isalnum() for c in text):
        score += 1

    levels = [
        "Very Weak",
        "Weak",
        "Medium",
        "Strong",
        "Very Strong"
    ]

    return {
        "ok": True,
        "strength": levels[score]
    }

# ============================================
# JWT TOOL
# ============================================

@app.post("/tool/jwt")
async def jwt_tool(data: dict):

    token = data.get("text", "")

    try:

        decoded = jwt.decode(
            token,
            options={
                "verify_signature": False
            }
        )

        return {
            "ok": True,
            "decoded": decoded
        }

    except Exception as e:

        return {
            "ok": False,
            "error": str(e)
        }

# ============================================
# HEADERS TOOL
# ============================================

@app.post("/tool/headers")
async def headers_tool(data: dict):

    url = data.get("text", "")

    try:

        response = requests.get(
            url,
            timeout=10
        )

        return {
            "ok": True,
            "headers": dict(response.headers)
        }

    except Exception as e:

        return {
            "ok": False,
            "error": str(e)
        }

# ============================================
# LOG ANALYZER
# ============================================

@app.post("/tool/logs")
async def logs_tool(data: dict):

    text = data.get("text", "")

    findings = []

    suspicious = [
        "failed password",
        "unauthorized",
        "sql injection",
        "xss",
        "malware",
        "denied",
        "invalid login"
    ]

    lines = text.splitlines()

    for line in lines:

        lower = line.lower()

        for word in suspicious:

            if word in lower:

                findings.append(
                    f"⚠ Suspicious activity detected: {line}"
                )

    if not findings:

        findings.append(
            "✅ No suspicious patterns found"
        )

    return {
        "ok": True,
        "analysis": findings
    }

# ============================================
# WHOIS TOOL
# ============================================

@app.post("/tool/whois")
async def whois_tool(data: dict):

    domain = data.get("text", "")

    try:

        result = whois.whois(domain)

        return {
            "ok": True,
            "result": str(result)
        }

    except Exception as e:

        return {
            "ok": False,
            "error": str(e)
        }

# ============================================
# DNS TOOL
# ============================================

@app.post("/tool/dns")
async def dns_tool(data: dict):

    domain = data.get("text", "")

    try:

        answers = dns.resolver.resolve(
            domain,
            "A"
        )

        records = [
            x.to_text()
            for x in answers
        ]

        return {
            "ok": True,
            "records": records
        }

    except Exception as e:

        return {
            "ok": False,
            "error": str(e)
        }

# ============================================
# START
# ============================================

if __name__ == "__main__":

    import uvicorn

    uvicorn.run(
        app,
        host="0.0.0.0",
        port=8080
    )
