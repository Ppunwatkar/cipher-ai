# ==========================================================
# app.py (FINAL — NO 502, NO TEMPLATE BUGS)
# ==========================================================

from fastapi import FastAPI, Request, UploadFile, File
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from sqlalchemy import create_engine, Column, Integer, String, Text
from sqlalchemy.orm import declarative_base, sessionmaker

from groq import Groq
import requests
import os
import uuid
import shutil
import pathlib

# RAG
from rag_engine import ingest_pdf, delete_document, query_rag


# ==========================================================
# BASE PATH (IMPORTANT FOR RAILWAY)
# ==========================================================

BASE_DIR = pathlib.Path(__file__).resolve().parent

os.makedirs(BASE_DIR / "data", exist_ok=True)
os.makedirs(BASE_DIR / "vector_db", exist_ok=True)


# ==========================================================
# CONFIG
# ==========================================================

DATABASE_URL = os.getenv("DATABASE_URL")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")
APP_SECRET = os.getenv("APP_SECRET", "cipher_secret_key")

if not DATABASE_URL:
    raise ValueError("DATABASE_URL not set")


# ==========================================================
# APP
# ==========================================================

app = FastAPI()
app.add_middleware(SessionMiddleware, secret_key=APP_SECRET)

app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")

templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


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
# AI CLIENT
# ==========================================================

groq_client = Groq(api_key=GROQ_API_KEY)


# ==========================================================
# HOME (SAFE + DEBUG)
# ==========================================================

@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    try:
        return templates.TemplateResponse(
            name="index.html",
            context={"request": request}
        )
    except Exception as e:
        # 🔥 IMPORTANT: shows real error instead of 502
        return HTMLResponse(f"<h1>Template Error</h1><pre>{str(e)}</pre>")


# ==========================================================
# RAG ROUTES
# ==========================================================

@app.post("/rag/upload")
async def rag_upload(file: UploadFile = File(...)):
    try:
        filename = f"{uuid.uuid4()}_{file.filename.replace(' ', '_')}"
        file_path = BASE_DIR / "data" / filename

        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)

        ok = ingest_pdf(str(file_path))

        if not ok:
            return JSONResponse({"ok": False, "msg": "Indexing failed"})

        return JSONResponse({
            "ok": True,
            "filename": filename
        })

    except Exception as e:
        return JSONResponse({"ok": False, "msg": str(e)})


@app.get("/rag/files")
async def rag_files():
    try:
        files = os.listdir(BASE_DIR / "data")
        return JSONResponse({"ok": True, "files": files})
    except Exception:
        return JSONResponse({"ok": True, "files": []})


@app.delete("/rag/delete")
async def rag_delete(request: Request):
    try:
        data = await request.json()
        filename = data.get("filename")

        if not filename:
            return JSONResponse({"ok": False, "msg": "filename missing"})

        file_path = BASE_DIR / "data" / filename

        delete_document(str(file_path))

        if os.path.exists(file_path):
            os.remove(file_path)

        return JSONResponse({"ok": True})

    except Exception as e:
        return JSONResponse({"ok": False, "msg": str(e)})


@app.post("/rag")
async def rag_query_api(request: Request):
    try:
        data = await request.json()
        query = data.get("query")

        if not query:
            return JSONResponse({"ok": False, "msg": "Query missing"})

        result = query_rag(query)

        return JSONResponse({
            "ok": True,
            "response": result,
            "label": "📚 RAG • Knowledge"
        })

    except Exception as e:
        return JSONResponse({"ok": False, "msg": str(e)})
