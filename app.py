from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, HTMLResponse
from fastapi.templating import Jinja2Templates
from fastapi.middleware.cors import CORSMiddleware

import hashlib
import base64
import os

app = FastAPI()

# ✅ Templates (FIXED)
templates = Jinja2Templates(directory="templates")

# ✅ CORS (safe)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# =========================
# 🔹 HOME ROUTE (FIXED BUG)
# =========================
@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    return templates.TemplateResponse(
        name="index.html",
        context={"request": request}  # ✅ IMPORTANT FIX
    )

# =========================
# 🔹 CHAT ROUTE
# =========================
@app.post("/chat")
async def chat(req: Request):
    data = await req.json()
    message = data.get("message", "")

    # 🔹 Dummy response (replace with your AI later)
    return {"response": f"Echo: {message}"}

# =========================
# 🔹 HASH TOOL
# =========================
@app.post("/tool/hash")
async def hash_tool(req: Request):
    data = await req.json()
    text = data.get("text", "")

    if not text:
        return {"ok": False, "msg": "No input provided"}

    return {
        "ok": True,
        "md5": hashlib.md5(text.encode()).hexdigest(),
        "sha1": hashlib.sha1(text.encode()).hexdigest(),
        "sha256": hashlib.sha256(text.encode()).hexdigest()
    }

# =========================
# 🔹 BASE64 TOOL
# =========================
@app.post("/tool/base64")
async def base64_tool(req: Request):
    data = await req.json()
    text = data.get("text", "")

    try:
        encoded = base64.b64encode(text.encode()).decode()
        decoded = base64.b64decode(text.encode()).decode()

        return {
            "ok": True,
            "encoded": encoded,
            "decoded": decoded
        }
    except:
        return {"ok": False, "msg": "Invalid input"}

# =========================
# 🔹 PASSWORD CHECK TOOL
# =========================
@app.post("/tool/password")
async def password_tool(req: Request):
    data = await req.json()
    pwd = data.get("text", "")

    strength = "Weak"
    if len(pwd) > 8:
        strength = "Medium"
    if len(pwd) > 12 and any(c.isdigit() for c in pwd) and any(c.isupper() for c in pwd):
        strength = "Strong"

    return {
        "ok": True,
        "length": len(pwd),
        "strength": strength
    }

# =========================
# 🔹 JWT (Dummy)
# =========================
@app.post("/tool/jwt")
async def jwt_tool(req: Request):
    data = await req.json()
    return {
        "ok": True,
        "msg": "JWT decode feature coming soon"
    }

# =========================
# 🔹 HEADERS TOOL (Dummy)
# =========================
@app.post("/tool/headers")
async def headers_tool(req: Request):
    return {
        "ok": True,
        "headers": dict(req.headers)
    }

# =========================
# 🔹 LOGS TOOL (Dummy)
# =========================
@app.post("/tool/logs")
async def logs_tool():
    return {
        "ok": True,
        "msg": "Logs feature coming soon"
    }

# =========================
# 🔹 WHOIS TOOL (Dummy)
# =========================
@app.post("/tool/whois")
async def whois_tool():
    return {
        "ok": True,
        "msg": "Whois feature coming soon"
    }

# =========================
# 🔹 DNS TOOL (Dummy)
# =========================
@app.post("/tool/dns")
async def dns_tool():
    return {
        "ok": True,
        "msg": "DNS lookup coming soon"
    }
