# ==========================================================
# app.py
# ==========================================================

from fastapi import (
    FastAPI,
    Request,
    UploadFile,
    File
)

from fastapi.responses import (
    HTMLResponse,
    JSONResponse
)

from fastapi.staticfiles import StaticFiles

from fastapi.templating import Jinja2Templates

from starlette.middleware.sessions import SessionMiddleware

from fastapi.middleware.cors import CORSMiddleware

from pydantic import BaseModel

from sqlalchemy import (
    create_engine,
    Column,
    Integer,
    String,
    Text
)

from sqlalchemy.ext.declarative import declarative_base

from sqlalchemy.orm import sessionmaker

from groq import Groq

from rag_engine import (
    ingest_pdf,
    delete_document,
    query_rag
)

import hashlib
import base64
import jwt
import requests
import whois
import dns.resolver
import os
import uuid
import shutil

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
# FOLDERS
# ==========================================================

BASE_DIR = os.path.dirname(
    os.path.abspath(__file__)
)

UPLOAD_DIR = "uploads"

VECTOR_DIR = "vector_db"

os.makedirs(
    UPLOAD_DIR,
    exist_ok=True
)

os.makedirs(
    VECTOR_DIR,
    exist_ok=True
)

# ==========================================================
# STATIC + TEMPLATES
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
    connect_args={
        "check_same_thread": False
    }
)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine
)

Base = declarative_base()

# ==========================================================
# AI
# ==========================================================

GROQ_API_KEY = os.getenv(
    "GROQ_API_KEY"
)

OPENROUTER_API_KEY = os.getenv(
    "OPENROUTER_API_KEY"
)

client = None

if GROQ_API_KEY:
    client = Groq(api_key=GROQ_API_KEY)

# ==========================================================
# DATABASE MODELS
# ==========================================================

class User(Base):

    __tablename__ = "users"

    id = Column(
        Integer,
        primary_key=True,
        index=True
    )

    username = Column(
        String,
        unique=True
    )

    password = Column(String)


class Chat(Base):

    __tablename__ = "chats"

    id = Column(
        Integer,
        primary_key=True,
        index=True
    )

    title = Column(String)

    messages = Column(Text)


Base.metadata.create_all(bind=engine)

# ==========================================================
# REQUEST MODELS
# ==========================================================

class ToolRequest(BaseModel):

    text: str
    mode: str | None = None


class ChatRequest(BaseModel):

    message: str
    mode: str = "fast"


class DeleteBookRequest(BaseModel):

    filename: str


class LoginRequest(BaseModel):

    email: str
    password: str


class SignupRequest(BaseModel):

    name: str
    email: str
    password: str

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

        return (
            completion
            .choices[0]
            .message
            .content
        )

    except Exception as e:

        return f"GROQ ERROR: {str(e)}"


def ask_openrouter(prompt, model):

    try:

        if not OPENROUTER_API_KEY:
            return "OpenRouter API key missing."

        response = requests.post(

            "https://openrouter.ai/api/v1/chat/completions",

            headers={

                "Authorization":
                f"Bearer {OPENROUTER_API_KEY}",

                "Content-Type":
                "application/json"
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

        data = response.json()

        if "choices" in data:

            return (
                data["choices"][0]
                ["message"]["content"]
            )

        return str(data)

    except Exception as e:

        return (
            f"OPENROUTER ERROR: {str(e)}"
        )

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
                "message":
                "User already exists"
            }

        user = User(
            username=data.email,
            password=data.password
        )

        db.add(user)

        db.commit()

        return {
            "ok": True
        }

    except Exception as e:

        return {
            "ok": False,
            "message": str(e)
        }

    finally:
        db.close()


@app.post("/login")
async def login(
    request: Request,
    data: LoginRequest
):

    db = SessionLocal()

    try:

        user = db.query(User).filter(
            User.username == data.email
        ).first()

        if not user:

            return {
                "ok": False,
                "message":
                "User not found"
            }

        if user.password != data.password:

            return {
                "ok": False,
                "message":
                "Wrong password"
            }

        request.session["user"] = {
            "email": user.username
        }

        return {
            "ok": True,
            "user": {
                "name":
                user.username.split("@")[0]
            }
        }

    except Exception as e:

        return {
            "ok": False,
            "message": str(e)
        }

    finally:
        db.close()


@app.get("/me")
async def me(request: Request):

    user = request.session.get("user")

    if not user:

        return {
            "ok": False
        }

    return {
        "ok": True,
        "user": user
    }

# ==========================================================
# CHAT
# ==========================================================

@app.post("/chat")
async def chat(data: ChatRequest):

    try:

        prompt = data.message

        mode = data.mode

        rag_context = query_rag(prompt)

        final_prompt = f"""
You are CIPHER AI.

Use uploaded ebook knowledge
when relevant.

=========================
KNOWLEDGE BASE
=========================

{rag_context}

=========================
USER QUESTION
=========================

{prompt}
"""

        if mode == "thinking":

            response = ask_openrouter(
                final_prompt,
                "openai/gpt-4o-mini"
            )

        elif mode == "code":

            response = ask_openrouter(
                final_prompt,
                "anthropic/claude-3-haiku"
            )

        else:

            response = ask_groq(
                final_prompt
            )

        return {
            "ok": True,
            "response": response
        }

    except Exception as e:

        return {
            "ok": False,
            "msg": str(e)
        }

# ==========================================================
# RAG
# ==========================================================

@app.post("/rag/upload")
async def upload_book(
    file: UploadFile = File(...)
):

    try:

        filename = (
            f"{uuid.uuid4()}_{file.filename}"
        )

        file_path = os.path.join(
            UPLOAD_DIR,
            filename
        )

        with open(
            file_path,
            "wb"
        ) as buffer:

            shutil.copyfileobj(
                file.file,
                buffer
            )

        ok = ingest_pdf(file_path)

        if not ok:

            return {
                "ok": False,
                "msg":
                "Failed to process PDF"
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
async def get_books():

    try:

        files = os.listdir(
            UPLOAD_DIR
        )

        return {
            "ok": True,
            "files": files
        }

    except Exception as e:

        return {
            "ok": False,
            "files": [],
            "msg": str(e)
        }


@app.delete("/rag/delete")
async def delete_book(
    data: DeleteBookRequest
):

    try:

        file_path = os.path.join(
            UPLOAD_DIR,
            data.filename
        )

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
                .b64decode(
                    data.text.encode()
                )
                .decode()
            )

        else:

            result = (
                base64
                .b64encode(
                    data.text.encode()
                )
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


@app.post("/tool/jwt")
async def jwt_tool(data: ToolRequest):

    try:

        decoded = jwt.decode(

            data.text,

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


@app.post("/tool/password")
async def password_tool(data: ToolRequest):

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
        "strength": levels[min(score,4)]
    }


@app.post("/tool/headers")
async def header_tool(data: ToolRequest):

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


@app.post("/tool/whois")
async def whois_tool(data: ToolRequest):

    try:

        info = whois.whois(
            data.text
        )

        return {
            "ok": True,
            "result": str(info)
        }

    except Exception as e:

        return {
            "ok": False,
            "error": str(e)
        }


@app.post("/tool/dns")
async def dns_tool(data: ToolRequest):

    try:

        result = dns.resolver.resolve(
            data.text,
            "A"
        )

        records = [
            r.to_text()
            for r in result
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


@app.post("/tool/logs")
async def logs_tool(data: ToolRequest):

    try:

        logs = data.text.lower()

        findings = []

        if "failed" in logs:

            findings.append(
                "Failed login attempts detected"
            )

        if "error" in logs:

            findings.append(
                "Errors detected"
            )

        if "unauthorized" in logs:

            findings.append(
                "Unauthorized access detected"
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

# ==========================================================
# HEALTH
# ==========================================================

@app.get("/health")
async def health():

    return {
        "ok": True,
        "status": "running"
    }
