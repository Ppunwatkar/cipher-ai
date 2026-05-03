from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from fastapi.middleware.cors import CORSMiddleware

import hashlib
import base64

app = FastAPI()

# Templates
templates = Jinja2Templates(directory="templates")

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# =========================
# HOME (FIXED)
# =========================
@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    return templates.TemplateResponse(
        "index.html",
        {"request": request}
    )

# =========================
# CHAT
# =========================
@app.post("/chat")
async def chat(req: Request):
    data = await req.json()
    message = data.get("message", "")

    return {
        "response": f"AI: {message}"
    }

# =========================
# HASH TOOL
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
# BASE64 TOOL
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
# PASSWORD TOOL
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
# JWT (placeholder)
# =========================
@app.post("/tool/jwt")
async def jwt_tool():
    return {"ok": True, "msg": "JWT decode coming soon"}

# =========================
# HEADERS
# =========================
@app.post("/tool/headers")
async def headers_tool(req: Request):
    return {
        "ok": True,
        "headers": dict(req.headers)
    }

# =========================
# LOGS
# =========================
@app.post("/tool/logs")
async def logs_tool():
    return {"ok": True, "msg": "Logs feature coming soon"}

# =========================
# WHOIS
# =========================
@app.post("/tool/whois")
async def whois_tool():
    return {"ok": True, "msg": "Whois lookup coming soon"}

# =========================
# DNS
# =========================
@app.post("/tool/dns")
async def dns_tool():
    return {"ok": True, "msg": "DNS lookup coming soon"}
