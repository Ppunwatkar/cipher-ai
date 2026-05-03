# ==========================================================
# app.py (FINAL FIXED VERSION - NO JINJA, STABLE)
# ==========================================================

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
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
import re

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

# ==========================================================
# DATABASE (SAFE INIT)
# ==========================================================

Base = declarative_base()

if DATABASE_URL:
    engine = create_engine(DATABASE_URL, pool_pre_ping=True)
    SessionLocal = sessionmaker(bind=engine)
else:
    print("⚠️ DATABASE_URL not set — running without DB")
    engine = None
    SessionLocal = None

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

if engine:
    Base.metadata.create_all(bind=engine)

# ==========================================================
# AI CLIENTS (SAFE)
# ==========================================================

groq_client = Groq(api_key=GROQ_API_KEY) if GROQ_API_KEY else None

# ==========================================================
# HELPERS
# ==========================================================

def get_user_id(request):
    return request.session.get("user_id")

def ask_groq(prompt):
    if not groq_client:
        return "⚠️ GROQ API key missing"

    try:
        res = groq_client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[{"role":"user","content":prompt}]
        )
        return res.choices[0].message.content
    except Exception as e:
        return f"GROQ Error: {str(e)}"

def ask_openrouter(prompt, model):
    if not OPENROUTER_API_KEY:
        return "⚠️ OpenRouter API key missing"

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
# HOME (FIXED - NO JINJA)
# ==========================================================

@app.get("/")
async def home():
    return FileResponse("templates/index.html")

# ==========================================================
# AUTH
# ==========================================================

@app.post("/signup")
async def signup(request: Request):
    data = await request.json()

    email = data.get("email", "").strip().lower()
    password = data.get("password", "").strip()

    if not SessionLocal:
        return {"ok": False, "msg": "Database not configured"}

    db = SessionLocal()

    if db.query(User).filter(User.username == email).first():
        db.close()
        return {"ok": False, "msg": "User exists"}

    user = User(username=email, password=password)
    db.add(user)
    db.commit()
    db.refresh(user)

    request.session["user_id"] = user.id
    request.session["email"] = user.username

    db.close()
    return {"ok": True}

@app.post("/login")
async def login(request: Request):
    data = await request.json()

    email = data.get("email", "").strip().lower()
    password = data.get("password", "").strip()

    if not SessionLocal:
        return {"ok": False, "msg": "Database not configured"}

    db = SessionLocal()

    user = db.query(User).filter(
        User.username == email,
        User.password == password
    ).first()

    db.close()

    if not user:
        return {"ok": False, "msg": "Invalid login"}

    request.session["user_id"] = user.id
    request.session["email"] = user.username

    return {"ok": True}

@app.get("/logout")
async def logout(request: Request):
    request.session.clear()
    return {"ok": True}

# ==========================================================
# CHAT (SAFE)
# ==========================================================

@app.post("/chat")
async def chat(request: Request):

    data = await request.json()

    prompt = data.get("message", "")
    mode = data.get("mode", "fast")
    chat_id = data.get("chat_id")

    if not prompt:
        return {"ok": False, "response": "Empty input"}

    if not chat_id:
        chat_id = "chat_" + str(uuid.uuid4())[:8]

    uid = get_user_id(request)

    if mode == "thinking":
        answer = ask_openrouter(prompt, "openai/gpt-4o-mini")
        label = "🧠 THINK • GPT"
    elif mode == "code":
        answer = ask_openrouter(prompt, "anthropic/claude-3-haiku")
        label = "💻 CODE • CLAUDE"
    else:
        answer = ask_groq(prompt)
        label = "⚡ FAST • GROQ"

    if uid and SessionLocal:
        db = SessionLocal()

        if not db.query(Chat).filter(Chat.id == chat_id).first():
            db.add(Chat(id=chat_id, title=prompt[:40], user_id=uid))

        db.add(Message(chat_id=chat_id, role="user", content=prompt))
        db.add(Message(chat_id=chat_id, role="assistant", content=answer))

        db.commit()
        db.close()

    return {
        "ok": True,
        "chat_id": chat_id,
        "label": label,
        "response": answer
    }

# ==========================================================
# TOOLS (FIXED)
# ==========================================================

@app.post("/tool/hash")
async def tool_hash(request: Request):
    data = await request.json()
    text = data.get("text", "")

    return {
        "ok": True,
        "md5": hashlib.md5(text.encode()).hexdigest(),
        "sha1": hashlib.sha1(text.encode()).hexdigest(),
        "sha256": hashlib.sha256(text.encode()).hexdigest()
    }

@app.post("/tool/base64")
async def tool_base64(request: Request):
    data = await request.json()
    text = data.get("text", "")
    mode = data.get("mode", "encode")

    try:
        if mode == "encode":
            result = base64.b64encode(text.encode()).decode()
        else:
            result = base64.b64decode(text.encode()).decode()

        return {"ok": True, "result": result}

    except Exception as e:
        return {"ok": False, "msg": str(e)}

@app.post("/tool/password")
async def tool_password(request: Request):
    data = await request.json()
    pwd = data.get("text", "")

    score = 0
    if len(pwd) >= 8: score += 1
    if re.search(r"[A-Z]", pwd): score += 1
    if re.search(r"[0-9]", pwd): score += 1
    if re.search(r"[^A-Za-z0-9]", pwd): score += 1

    return {"ok": True, "score": score}

@app.post("/tool/jwt")
async def tool_jwt(request: Request):
    data = await request.json()
    token = data.get("text", "")

    try:
        decoded = jwt.decode(token, options={"verify_signature": False})
        return {"ok": True, "payload": decoded}
    except Exception as e:
        return {"ok": False, "msg": str(e)}

@app.post("/tool/headers")
async def tool_headers(request: Request):
    data = await request.json()
    url = data.get("text", "")

    try:
        r = requests.get(url, timeout=10)
        return {"ok": True, "headers": dict(r.headers), "status": r.status_code}
    except Exception as e:
        return {"ok": False, "msg": str(e)}

@app.post("/tool/logs")
async def tool_logs(request: Request):
    data = await request.json()
    logs = data.get("text", "")

    issues = []
    if "error" in logs.lower(): issues.append("Errors detected")
    if "fail" in logs.lower(): issues.append("Failures detected")

    return {"ok": True, "analysis": issues or ["No issues"]}
