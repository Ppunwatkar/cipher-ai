from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
import hashlib
import base64
import json

app = FastAPI()

# Templates
templates = Jinja2Templates(directory="templates")

# ---------------- HOME ----------------
@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    return templates.TemplateResponse(
        "index.html",
        {"request": request}
    )

# ---------------- CHAT ----------------
@app.post("/chat")
async def chat(data: dict):
    msg = data.get("message", "")

    # Dummy AI response (replace with your models)
    return {"response": f"CIPHER AI Response → {msg}"}


# ---------------- TOOLS ----------------

@app.post("/tool/hash")
async def hash_tool(data: dict):
    text = data.get("text", "")
    mode = data.get("mode", "md5")

    if mode == "md5":
        return {"hash": hashlib.md5(text.encode()).hexdigest()}
    elif mode == "sha256":
        return {"hash": hashlib.sha256(text.encode()).hexdigest()}

    return {"error": "Invalid mode"}


@app.post("/tool/base64")
async def base64_tool(data: dict):
    text = data.get("text", "")
    mode = data.get("mode", "encode")

    try:
        if mode == "encode":
            return {"result": base64.b64encode(text.encode()).decode()}
        else:
            return {"result": base64.b64decode(text.encode()).decode()}
    except:
        return {"error": "Invalid input"}


@app.post("/tool/password")
async def password_tool(data: dict):
    text = data.get("text", "")

    strength = "Weak"
    if len(text) >= 8:
        strength = "Medium"
    if len(text) >= 12 and any(c.isdigit() for c in text):
        strength = "Strong"

    return {"password": text, "strength": strength}


@app.post("/tool/jwt")
async def jwt_tool(data: dict):
    token = data.get("text", "")

    try:
        parts = token.split(".")
        header = json.loads(base64.urlsafe_b64decode(parts[0] + "=="))
        payload = json.loads(base64.urlsafe_b64decode(parts[1] + "=="))

        return {
            "header": header,
            "payload": payload
        }
    except:
        return {"error": "Invalid JWT"}
