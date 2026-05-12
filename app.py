# app.py

from fastapi import FastAPI, Request, UploadFile, File
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware
from fastapi.middleware.cors import CORSMiddleware

from pydantic import BaseModel

from sqlalchemy import create_engine, Column, Integer, String
from sqlalchemy.orm import declarative_base, sessionmaker

from groq import Groq

from sentence_transformers import SentenceTransformer
from pypdf import PdfReader

import hashlib
import base64
import jwt
import requests
import dns.resolver
import whois
import faiss
import numpy as np
import shutil
import os
import mimetypes

# ==========================================================
# APP
# ==========================================================

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.add_middleware(
    SessionMiddleware,
    secret_key="cipher_secret_key"
)

# ==========================================================
# STATIC
# ==========================================================

app.mount(
    "/static",
    StaticFiles(directory="static"),
    name="static"
)

templates = Jinja2Templates(
    directory="templates"
)

# ==========================================================
# DATABASE
# ==========================================================

DATABASE_URL = "sqlite:///./cipher.db"

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False}
)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine
)

Base = declarative_base()

# ==========================================================
# GROQ
# ==========================================================

GROQ_API_KEY = os.getenv("GROQ_API_KEY")

client = None

if GROQ_API_KEY:
    client = Groq(api_key=GROQ_API_KEY)

# ==========================================================
# RAG
# ==========================================================

UPLOAD_DIR = "uploads"

os.makedirs(
    UPLOAD_DIR,
    exist_ok=True
)

embedding_model = SentenceTransformer(
    "all-MiniLM-L6-v2"
)

rag_chunks = []
rag_sources = []

faiss_index = faiss.IndexFlatL2(384)

# ==========================================================
# DATABASE MODELS
# ==========================================================

class User(Base):

    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)

    username = Column(String, unique=True)

    password = Column(String)

Base.metadata.create_all(bind=engine)

# ==========================================================
# REQUEST MODELS
# ==========================================================

class ChatRequest(BaseModel):
    message: str
    mode: str = "fast"

class LoginRequest(BaseModel):
    email: str
    password: str

class SignupRequest(BaseModel):
    name: str
    email: str
    password: str

class ToolRequest(BaseModel):
    text: str
    mode: str | None = None

# ==========================================================
# HELPERS
# ==========================================================

def ask_groq(prompt):

    try:

        if not client:
            return "Groq API key missing."

        completion = client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[
                {
                    "role": "user",
                    "content": prompt
                }
            ]
        )

        return completion.choices[0].message.content

    except Exception as e:

        return f"Groq Error: {str(e)}"

# ==========================================================
# RAG HELPERS
# ==========================================================

def chunk_text(text, chunk_size=500):

    chunks = []

    for i in range(0, len(text), chunk_size):

        chunks.append(
            text[i:i+chunk_size]
        )

    return chunks


def add_to_rag(text, source):

    global rag_chunks
    global rag_sources
    global faiss_index

    chunks = chunk_text(text)

    embeddings = embedding_model.encode(
        chunks
    )

    faiss_index.add(
        np.array(embeddings).astype("float32")
    )

    rag_chunks.extend(chunks)

    rag_sources.extend(
        [source] * len(chunks)
    )


def search_rag(query, top_k=3):

    if len(rag_chunks) == 0:
        return []

    query_embedding = embedding_model.encode(
        [query]
    )

    distances, indices = faiss_index.search(
        np.array(query_embedding).astype("float32"),
        top_k
    )

    results = []

    for idx in indices[0]:

        if idx < len(rag_chunks):

            results.append({
                "chunk": rag_chunks[idx],
                "source": rag_sources[idx]
            })

    return results

# ==========================================================
# HOME
# ==========================================================

@app.get("/", response_class=HTMLResponse)
async def home(request: Request):

    return templates.TemplateResponse(
        request=request,
        name="index.html"
    )

# ==========================================================
# AUTH
# ==========================================================

@app.post("/signup")
async def signup(data: SignupRequest):

    db = SessionLocal()

    try:

        existing = db.query(User).filter(
            User.username == data.email
        ).first()

        if existing:

            return {
                "ok": False,
                "message": "User already exists"
            }

        user = User(
            username=data.email,
            password=data.password
        )

        db.add(user)
        db.commit()

        return {
            "ok": True,
            "user": {
                "name": data.name,
                "email": data.email
            }
        }

    except Exception as e:

        return {
            "ok": False,
            "message": str(e)
        }

    finally:
        db.close()

@app.post("/login")
async def login(request: Request, data: LoginRequest):

    db = SessionLocal()

    try:

        user = db.query(User).filter(
            User.username == data.email
        ).first()

        if not user:

            return {
                "ok": False,
                "message": "User not found"
            }

        if user.password != data.password:

            return {
                "ok": False,
                "message": "Wrong password"
            }

        request.session["user"] = {
            "name": user.username.split("@")[0],
            "email": user.username
        }

        return {
            "ok": True,
            "user": request.session["user"]
        }

    except Exception as e:

        return {
            "ok": False,
            "message": str(e)
        }

    finally:
        db.close()

@app.post("/logout")
async def logout(request: Request):

    request.session.clear()

    return {
        "ok": True
    }

@app.get("/me")
async def me(request: Request):

    user = request.session.get("user")

    if not user:
        return {"ok": False}

    return {
        "ok": True,
        "user": user
    }

# ==========================================================
# RAG ROUTES
# ==========================================================

@app.post("/upload")
async def upload_file(file: UploadFile = File(...)):

    try:

        file_path = os.path.join(
            UPLOAD_DIR,
            file.filename
        )

        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)

        text = ""

        if file.filename.endswith(".txt"):

            with open(
                file_path,
                "r",
                encoding="utf-8"
            ) as f:

                text = f.read()

        elif file.filename.endswith(".pdf"):

            reader = PdfReader(file_path)

            for page in reader.pages:

                extracted = page.extract_text()

                if extracted:
                    text += extracted + "\n"

        elif file.filename.endswith(".md"):

            with open(
                file_path,
                "r",
                encoding="utf-8"
            ) as f:

                text = f.read()

        elif file.filename.endswith(".docx"):
            try:
                from docx import Document
                doc = Document(file_path)
                for para in doc.paragraphs:
                    text += para.text + "\n"
            except:
                return {
                    "ok": False,
                    "message": "DOCX processing failed"
                }

        else:

            return {
                "ok": False,
                "message": "Unsupported file type. Supported: PDF, TXT, MD, DOCX"
            }

        if not text.strip():
            return {
                "ok": False,
                "message": "No readable content found"
            }

        add_to_rag(
            text,
            file.filename
        )

        return {
            "ok": True,
            "message": f"✅ {file.filename} uploaded"
        }

    except Exception as e:

        return {
            "ok": False,
            "message": f"Upload error: {str(e)}"
        }

@app.get("/books")
async def books():

    try:

        files = os.listdir(
            UPLOAD_DIR
        )

        return {
            "ok": True,
            "books": files
        }

    except Exception as e:

        return {
            "ok": False,
            "message": str(e)
        }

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

# ==========================================================
# CHAT
# ==========================================================

@app.post("/chat")
async def chat(data: ChatRequest):

    try:

        if data.mode == "thinking":
            model = "🧠 THINK MODEL"

        elif data.mode == "code":
            model = "💻 CODE MODEL"

        else:
            model = "⚡ FAST MODEL"

        rag_results = search_rag(
            data.message
        )

        context = ""

        if rag_results:

            context = "\n\n".join([
                x["chunk"]
                for x in rag_results
            ])

        final_prompt = f"""
You are CIPHER AI, a cybersecurity and cryptography expert assistant.

Use the provided context if relevant to answer the user's question.

CONTEXT:
{context}

USER QUERY:
{data.message}
"""

        response = ask_groq(
            final_prompt
        )

        return {
            "ok": True,
            "model": model,
            "response": response,
            "rag_used": len(rag_results) > 0
        }

    except Exception as e:

        return {
            "ok": False,
            "response": str(e)
        }

# ==========================================================
# TOOLS
# ==========================================================

@app.post("/tool/hash")
async def hash_tool(data: ToolRequest):

    try:

        if data.mode == "md5":

            result = hashlib.md5(
                data.text.encode()
            ).hexdigest()

        else:

            result = hashlib.sha256(
                data.text.encode()
            ).hexdigest()

        return {
            "ok": True,
            "result": result
        }

    except Exception as e:

        return {
            "ok": False,
            "error": str(e)
        }

@app.post("/tool/base64")
async def base64_tool(data: ToolRequest):

    try:

        if data.mode == "decode":

            result = (
                base64
                .b64decode(data.text.encode())
                .decode()
            )

        else:

            result = (
                base64
                .b64encode(data.text.encode())
                .decode()
            )

        return {
            "ok": True,
            "result": result
        }

    except Exception as e:

        return {
            "ok": False,
            "error": str(e)
        }

@app.post("/tool/password")
async def password_tool(data: ToolRequest):

    try:

        password = data.text

        score = 0

        if len(password) >= 8:
            score += 1

        if any(x.isupper() for x in password):
            score += 1

        if any(x.isdigit() for x in password):
            score += 1

        if any(not x.isalnum() for x in password):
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
            "strength": levels[min(score, 4)]
        }

    except Exception as e:

        return {
            "ok": False,
            "error": str(e)
        }

@app.post("/tool/jwt")
async def jwt_tool(data: ToolRequest):

    try:

        decoded = jwt.decode(
            data.text,
            options={"verify_signature": False}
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

@app.post("/tool/headers")
async def headers_tool(data: ToolRequest):

    try:

        response = requests.get(
            data.text,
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

@app.post("/tool/logs")
async def logs_tool(data: ToolRequest):

    try:

        findings = []

        logs = data.text.lower()

        if "failed" in logs:
            findings.append(
                "Failed login attempts detected"
            )

        if "unauthorized" in logs:
            findings.append(
                "Unauthorized access detected"
            )

        if "error" in logs:
            findings.append(
                "Errors detected"
            )

        if not findings:
            findings.append(
                "No major threats found"
            )

        return {
            "ok": True,
            "analysis": findings
        }

    except Exception as e:

        return {
            "ok": False,
            "error": str(e)
        }

@app.post("/tool/whois")
async def whois_tool(data: ToolRequest):

    try:

        result = whois.whois(
            data.text
        )

        return {
            "ok": True,
            "result": str(result)
        }

    except Exception as e:

        return {
            "ok": False,
            "error": str(e)
        }

@app.post("/tool/dns")
async def dns_tool(data: ToolRequest):

    try:

        records = dns.resolver.resolve(
            data.text,
            "A"
        )

        output = [
            x.to_text()
            for x in records
        ]

        return {
            "ok": True,
            "records": output
        }

    except Exception as e:

        return {
            "ok": False,
            "error": str(e)
        }

# ==========================================================
# SETTINGS & PERSONALIZATION
# ==========================================================

@app.get("/settings")
async def get_settings(request: Request):

    user = request.session.get("user")

    if not user:
        return {
            "ok": False,
            "message": "Not authenticated"
        }

    return {
        "ok": True,
        "settings": {
            "theme": "dark",
            "notifications": True,
            "auto_save": True
        }
    }

@app.post("/settings")
async def update_settings(request: Request, data: dict):

    user = request.session.get("user")

    if not user:
        return {
            "ok": False,
            "message": "Not authenticated"
        }

    return {
        "ok": True,
        "message": "Settings updated"
    }

@app.get("/personalization")
async def get_personalization(request: Request):

    user = request.session.get("user")

    if not user:
        return {
            "ok": False,
            "message": "Not authenticated"
        }

    return {
        "ok": True,
        "personalization": {
            "color_scheme": "purple",
            "font_size": "medium",
            "compact_mode": False
        }
    }

@app.post("/personalization")
async def update_personalization(request: Request, data: dict):

    user = request.session.get("user")

    if not user:
        return {
            "ok": False,
            "message": "Not authenticated"
        }

    return {
        "ok": True,
        "message": "Personalization updated"
    }

# ==========================================================
# HEALTH
# ==========================================================

@app.get("/health")
async def health():

    return {
        "ok": True,
        "status": "running"
    }
