from fastapi import FastAPI, Request, UploadFile, File
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from sentence_transformers import SentenceTransformer
from groq import Groq

from pypdf import PdfReader
from docx import Document

import faiss
import numpy as np
import os
import shutil
import requests
import dns.resolver
import whois
import hashlib
import base64
import jwt

# =========================
# APP
# =========================

app = FastAPI()

app.add_middleware(
    SessionMiddleware,
    secret_key="cipher_secret"
)

templates = Jinja2Templates(directory="templates")

# =========================
# CONFIG
# =========================

UPLOAD_DIR = "uploads"

os.makedirs(UPLOAD_DIR, exist_ok=True)

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")

groq_client = Groq(api_key=GROQ_API_KEY)

# =========================
# RAG
# =========================

embedding_model = SentenceTransformer(
    "all-MiniLM-L6-v2"
)

documents = []
doc_names = []

dimension = 384

index = faiss.IndexFlatL2(dimension)

# =========================
# HELPERS
# =========================

def extract_text(path):

    text = ""

    filename = path.lower()

    try:

        if filename.endswith(".txt"):

            with open(path, "r", encoding="utf-8") as f:
                text = f.read()

        elif filename.endswith(".pdf"):

            reader = PdfReader(path)

            for page in reader.pages:
                text += page.extract_text() or ""

        elif filename.endswith(".docx"):

            doc = Document(path)

            for para in doc.paragraphs:
                text += para.text + "\n"

    except Exception:
        pass

    return text


def add_to_rag(text, filename):

    global documents
    global doc_names

    chunks = []

    size = 500

    for i in range(0, len(text), size):

        chunk = text[i:i + size]

        if chunk.strip():
            chunks.append(chunk)

    if not chunks:
        return

    embeddings = embedding_model.encode(chunks)

    embeddings = np.array(
        embeddings,
        dtype=np.float32
    )

    index.add(embeddings)

    for chunk in chunks:
        documents.append(chunk)
        doc_names.append(filename)


def retrieve_context(query, top_k=4):

    if len(documents) == 0:
        return ""

    q_embedding = embedding_model.encode([query])

    q_embedding = np.array(
        q_embedding,
        dtype=np.float32
    )

    distances, indices = index.search(
        q_embedding,
        top_k
    )

    context = []

    for idx in indices[0]:

        if idx < len(documents):
            context.append(documents[idx])

    return "\n\n".join(context)

# =========================
# ROOT
# =========================

@app.get("/", response_class=HTMLResponse)
async def home(request: Request):

    return templates.TemplateResponse(
        "index.html",
        {"request": request}
    )

# =========================
# AUTH
# =========================

@app.post("/login")
async def login(data: dict, request: Request):

    email = data.get("email")
    password = data.get("password")

    request.session["user"] = {
        "name": email.split("@")[0],
        "email": email
    }

    return {
        "ok": True,
        "user": request.session["user"]
    }


@app.post("/signup")
async def signup(data: dict, request: Request):

    name = data.get("name")
    email = data.get("email")

    request.session["user"] = {
        "name": name,
        "email": email
    }

    return {
        "ok": True,
        "user": request.session["user"]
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

# =========================
# CHAT
# =========================

@app.post("/chat")
async def chat(data: dict):

    try:

        message = data.get("message", "")
        mode = data.get("mode", "fast")

        context = retrieve_context(message)

        prompt = f"""
You are CIPHER AI.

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

        model_name = model_map.get(
            mode,
            "llama3-8b-8192"
        )

        response = groq_client.chat.completions.create(
            model=model_name,
            messages=[
                {
                    "role": "user",
                    "content": prompt
                }
            ]
        )

        answer = response.choices[0].message.content

        return {
            "ok": True,
            "model": model_name,
            "response": answer
        }

    except Exception as e:

        return {
            "ok": False,
            "response": str(e)
        }

# =========================
# FILE UPLOAD
# =========================

@app.post("/upload")
async def upload(file: UploadFile = File(...)):

    try:

        path = os.path.join(
            UPLOAD_DIR,
            file.filename
        )

        with open(path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)

        text = extract_text(path)

        if not text.strip():

            return {
                "ok": False,
                "message": "No readable text found"
            }

        add_to_rag(
            text,
            file.filename
        )

        return {
            "ok": True,
            "message": f"{file.filename} uploaded"
        }

    except Exception as e:

        return {
            "ok": False,
            "message": str(e)
        }

# =========================
# BOOKS
# =========================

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

# =========================
# DELETE BOOK
# =========================

@app.delete("/delete-book/{filename}")
async def delete_book(filename: str):

    try:

        path = os.path.join(
            UPLOAD_DIR,
            filename
        )

        if os.path.exists(path):
            os.remove(path)

        return {
            "ok": True
        }

    except Exception as e:

        return {
            "ok": False,
            "message": str(e)
        }

# =========================
# TOOLS
# =========================

@app.post("/tool/hash")
async def hash_tool(data: dict):

    text = data.get("text", "")

    return {
        "ok": True,
        "md5": hashlib.md5(text.encode()).hexdigest(),
        "sha1": hashlib.sha1(text.encode()).hexdigest(),
        "sha256": hashlib.sha256(text.encode()).hexdigest()
    }


@app.post("/tool/base64")
async def base64_tool(data: dict):

    text = data.get("text", "")

    encoded = base64.b64encode(
        text.encode()
    ).decode()

    return {
        "ok": True,
        "encoded": encoded
    }


@app.post("/tool/password")
async def password_tool(data: dict):

    password = data.get("password", "")

    score = 0

    if len(password) >= 8:
        score += 1

    if any(c.isdigit() for c in password):
        score += 1

    if any(c.isupper() for c in password):
        score += 1

    if any(not c.isalnum() for c in password):
        score += 1

    levels = [
        "Weak",
        "Weak",
        "Medium",
        "Strong",
        "Very Strong"
    ]

    return {
        "ok": True,
        "strength": levels[score]
    }


@app.post("/tool/jwt")
async def jwt_tool(data: dict):

    token = data.get("token", "")

    try:

        decoded = jwt.decode(
            token,
            options={"verify_signature": False}
        )

        return {
            "ok": True,
            "decoded": decoded
        }

    except Exception as e:

        return {
            "ok": False,
            "message": str(e)
        }


@app.post("/tool/whois")
async def whois_tool(data: dict):

    domain = data.get("domain", "")

    try:

        result = whois.whois(domain)

        return {
            "ok": True,
            "data": str(result)
        }

    except Exception as e:

        return {
            "ok": False,
            "message": str(e)
        }


@app.post("/tool/dns")
async def dns_tool(data: dict):

    domain = data.get("domain", "")

    try:

        answers = dns.resolver.resolve(domain, "A")

        records = [x.to_text() for x in answers]

        return {
            "ok": True,
            "records": records
        }

    except Exception as e:

        return {
            "ok": False,
            "message": str(e)
        }

# =========================
# MAIN
# =========================

if __name__ == "__main__":

    import uvicorn

    uvicorn.run(
        app,
        host="0.0.0.0",
        port=8080
    )
