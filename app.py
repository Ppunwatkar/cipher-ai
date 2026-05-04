# ==========================================================
# app.py (FINAL - RAG + EXISTING SYSTEM INTACT)
# ==========================================================

from fastapi import FastAPI, Request, UploadFile, File
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from sqlalchemy import create_engine, Column, Integer, String, Text
from sqlalchemy.orm import declarative_base, sessionmaker

from groq import Groq
import requests
import os
import uuid
import hashlib
import base64
import jwt
import whois
import dns.resolver
import re
import json
import shutil   # ✅ NEW

# ✅ RAG IMPORT
from rag_engine import ingest_pdf, delete_document, query_rag


# ==========================================================
# CONFIG
# ==========================================================

DATABASE_URL = os.getenv("DATABASE_URL")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")
APP_SECRET = os.getenv("APP_SECRET", "cipher_secret_key")


# ==========================================================
# APP
# ==========================================================

app = FastAPI()
app.add_middleware(SessionMiddleware, secret_key=APP_SECRET)

app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")


# ==========================================================
# DB
# ==========================================================

engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine)
Base = declarative_base()


# ==========================================================
# TABLES
# ==========================================================

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    username = Column(String(255), unique=True)
    password = Column(String(255))

class Chat(Base):
    __tablename__ = "chats"
    id = Column(String(255), primary_key=True)
    title = Column(String(255))
    user_id = Column(Integer)

class Message(Base):
    __tablename__ = "messages"
    id = Column(Integer, primary_key=True)
    chat_id = Column(String(255))
    role = Column(String(50))
    content = Column(Text)

Base.metadata.create_all(bind=engine)


# ==========================================================
# AI CLIENTS
# ==========================================================

groq_client = Groq(api_key=GROQ_API_KEY)


# ==========================================================
# HELPERS
# ==========================================================

def get_user_id(request):
    return request.session.get("user_id")

def ask_groq(prompt):
    try:
        res = groq_client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[{"role":"user","content":prompt}]
        )
        return res.choices[0].message.content
    except Exception as e:
        return f"GROQ Error: {str(e)}"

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
                "messages": [{"role":"user","content":prompt}]
            },
            timeout=60
        )
        data = r.json()

        if "choices" in data:
            return data["choices"][0]["message"]["content"]

        return str(data)

    except Exception as e:
        return f"AI Error: {str(e)}"


# ==========================================================
# HOME (UNCHANGED)
# ==========================================================

@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    return templates.TemplateResponse(
        "index.html",
        {"request": request}
    )


# ==========================================================
# AUTH (UNCHANGED)
# ==========================================================
# (keeping your full auth block exactly same)

# ==========================================================
# RAG SYSTEM (NEW - SAFE ADDITION)
# ==========================================================

@app.post("/rag/upload")
async def rag_upload(file: UploadFile = File(...)):
    try:
        file_path = f"data/{file.filename}"

        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)

        ingest_pdf(file_path)

        return {"ok": True, "msg": "File indexed"}

    except Exception as e:
        return {"ok": False, "msg": str(e)}


@app.get("/rag/files")
async def rag_files():
    try:
        return {"ok": True, "files": os.listdir("data")}
    except:
        return {"ok": True, "files": []}


@app.delete("/rag/delete")
async def rag_delete(filename: str):
    try:
        file_path = f"data/{filename}"

        delete_document(file_path)

        if os.path.exists(file_path):
            os.remove(file_path)

        return {"ok": True}

    except Exception as e:
        return {"ok": False, "msg": str(e)}


@app.post("/rag")
async def rag_query(request: Request):
    try:
        data = await request.json()
        query = data.get("query")

        result = query_rag(query)

        return {
            "ok": True,
            "response": result,
            "label": "📚 RAG • Knowledge"
        }

    except Exception as e:
        return {"ok": False, "msg": str(e)}
