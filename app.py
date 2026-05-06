# ==========================================================
# app.py
# ==========================================================

from fastapi import FastAPI, Request, UploadFile, File
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from sqlalchemy import create_engine, Column, Integer, String, Text
from sqlalchemy.orm import declarative_base, sessionmaker

from groq import Groq

import os
import uuid
import shutil
import hashlib
import base64
import jwt
import requests
import whois
import dns.resolver

from rag_engine import (
    ingest_pdf,
    delete_document,
    query_rag
)

# ==========================================================
# CONFIG
# ==========================================================

DATABASE_URL = os.getenv("DATABASE_URL")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")

APP_SECRET = os.getenv(
    "APP_SECRET",
    "cipher_secret_key"
)

os.makedirs("uploads", exist_ok=True)
os.makedirs("vector_db", exist_ok=True)

# ==========================================================
# APP
# ==========================================================

app = FastAPI()

app.add_middleware(
    SessionMiddleware,
    secret_key=APP_SECRET
)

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

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True
)

SessionLocal = sessionmaker(bind=engine)

Base = declarative_base()

# ==========================================================
# MODELS
# ==========================================================

class User(Base):

    __tablename__ = "users"

    id = Column(Integer, primary_key=True)

    username = Column(
        String(255),
        unique=True
    )

    password = Column(String(255))


class Chat(Base):

    __tablename__ = "chats"

    id = Column(
        String(255),
        primary_key=True
    )

    title = Column(String(255))

    user_id = Column(Integer)


class Message(Base):

    __tablename__ = "messages"

    id = Column(Integer, primary_key=True)

    chat_id = Column(String(255))

    role = Column(String(50))

    content = Column(Text)

# ==========================================================
# CREATE TABLES
# ==========================================================

Base.metadata.create_all(bind=engine)

# ==========================================================
# AI CLIENT
# ==========================================================

groq_client = Groq(
    api_key=GROQ_API_KEY
)

# ==========================================================
# HELPERS
# ==========================================================

def ask_groq(prompt):

    try:

        res = groq_client.chat.completions.create(
            model="llama-3.3-70b-versatile",

            messages=[
                {
                    "role": "user",
                    "content": prompt
                }
            ]
        )

        return res.choices[0].message.content

    except Exception as e:

        return f"GROQ ERROR: {str(e)}"


def ask_openrouter(prompt, model):

    try:

        r = requests.post(
            "https://openrouter.ai/api/v1/chat/completions",

            headers={
                "Authorization": f"Bearer {OPENROUTER_API_KEY}",
                "Content-Type": "application/json"
            },

            json={
                "model": model,

                "messages": [
                    {
                        "role": "user",
                        "content": prompt
                    }
                ]
            },

            timeout=60
        )

        data = r.json()

        if "choices" in data:

            return data["choices"][0]["message"]["content"]

        return str(data)

    except Exception as e:

        return f"OPENROUTER ERROR: {str(e)}"

# ==========================================================
# HOME
# ==========================================================

@app.get("/", response_class=HTMLResponse)
async def home(request: Request):

    return templates.TemplateResponse(
        "index.html",
        {
            "request": request
        }
    )

# ==========================================================
# CHAT
# ==========================================================

@app.post("/chat")
async def chat(request: Request):

    try:

        data = await request.json()

        prompt = data["message"]

        mode = data.get(
            "mode",
            "fast"
        )

        # ==================================================
        # RAG CONTEXT
        # ==================================================

        rag_context = query_rag(prompt)

        enhanced_prompt = f"""
Cybersecurity Knowledge Base:

{rag_context}

User Question:
{prompt}
"""

        # ==================================================
        # MODEL ROUTING
        # ==================================================

        if mode == "thinking":

            answer = ask_openrouter(
                enhanced_prompt,
                "openai/gpt-4o-mini"
            )

            label = "🧠 THINK • GPT"

        elif mode == "code":

            answer = ask_openrouter(
                enhanced_prompt,
                "anthropic/claude-3-haiku"
            )

            label = "💻 CODE • CLAUDE"

        else:

            answer = ask_groq(
                enhanced_prompt
            )

            label = "⚡ FAST • GROQ"

        return {
            "ok": True,
            "response": answer,
            "label": label
        }

    except Exception as e:

        return {
            "ok": False,
            "msg": str(e)
        }

# ==========================================================
# RAG ROUTES
# ==========================================================

@app.post("/rag/upload")
async def rag_upload(
    file: UploadFile = File(...)
):

    try:

        filename = (
            f"{uuid.uuid4()}_{file.filename}"
        )

        file_path = f"uploads/{filename}"

        with open(file_path, "wb") as buffer:

            shutil.copyfileobj(
                file.file,
                buffer
            )

        ok = ingest_pdf(file_path)

        if not ok:

            return {
                "ok": False,
                "msg": "Failed to index PDF"
            }

        return {
            "ok": True,
            "filename": filename
        }

    except Exception as e:

        return {
            "ok": False,
            "msg": str(e)
        }


@app.get("/rag/files")
async def rag_files():

    try:

        return {
            "files": os.listdir("uploads")
        }

    except:

        return {
            "files": []
        }


@app.delete("/rag/delete")
async def rag_delete(request: Request):

    try:

        data = await request.json()

        filename = data["filename"]

        file_path = f"uploads/{filename}"

        delete_document(file_path)

        if os.path.exists(file_path):

            os.remove(file_path)

        return {
            "ok": True
        }

    except Exception as e:

        return {
            "ok": False,
            "msg": str(e)
        }

# ==========================================================
# SECURITY TOOLS
# ==========================================================

@app.post("/tool/hash")
async def hash_tool(request: Request):

    data = await request.json()

    text = data["text"]

    mode = data["mode"]

    if mode == "md5":

        return {
            "hash": hashlib.md5(
                text.encode()
            ).hexdigest()
        }

    return {
        "hash": hashlib.sha256(
            text.encode()
        ).hexdigest()
    }


@app.post("/tool/base64")
async def base64_tool(request: Request):

    data = await request.json()

    text = data["text"]

    mode = data["mode"]

    try:

        if mode == "encode":

            return {
                "result": base64.b64encode(
                    text.encode()
                ).decode()
            }

        return {
            "result": base64.b64decode(
                text.encode()
            ).decode()
        }

    except Exception as e:

        return {
            "error": str(e)
        }


@app.post("/tool/password")
async def password_tool(request: Request):

    data = await request.json()

    password = data["text"]

    score = 0

    if len(password) >= 8:
        score += 1

    if any(x.isupper() for x in password):
        score += 1

    if any(x.isdigit() for x in password):
        score += 1

    if any(
        not x.isalnum()
        for x in password
    ):
        score += 1

    levels = [
        "Very Weak",
        "Weak",
        "Medium",
        "Strong",
        "Very Strong"
    ]

    return {
        "strength": levels[score]
    }


@app.post("/tool/jwt")
async def jwt_tool(request: Request):

    data = await request.json()

    token = data["text"]

    try:

        decoded = jwt.decode(
            token,
            options={
                "verify_signature": False
            }
        )

        return decoded

    except Exception as e:

        return {
            "error": str(e)
        }


@app.post("/tool/headers")
async def header_scan(request: Request):

    data = await request.json()

    url = data["text"]

    try:

        r = requests.get(
            url,
            timeout=10
        )

        headers = dict(r.headers)

        return headers

    except Exception as e:

        return {
            "error": str(e)
        }


@app.post("/tool/logs")
async def analyze_logs(request: Request):

    data = await request.json()

    logs = data["text"]

    issues = []

    if "failed" in logs.lower():
        issues.append(
            "Failed login attempts detected"
        )

    if "error" in logs.lower():
        issues.append(
            "Errors found in logs"
        )

    if "unauthorized" in logs.lower():
        issues.append(
            "Unauthorized access attempts detected"
        )

    return {
        "analysis": issues
    }
