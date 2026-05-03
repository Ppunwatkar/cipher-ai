from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

import hashlib
import base64
import json

app = FastAPI()

templates = Jinja2Templates(directory="templates")


# ================= HOME =================
@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    # THIS IS THE ONLY CORRECT FORMAT
    return templates.TemplateResponse(
        "index.html",
        {"request": request}
    )


# ================= CHAT =================
@app.post("/chat")
async def chat(data: dict):
    message = data.get("message", "")
    return {"response": f"CIPHER → {message}"}


# ================= TOOLS =================

@app.post("/tool/hash")
async def hash_tool(data: dict):
    text = data.get("text", "")
    mode = data.get("mode", "md5")

    if mode == "md5":
        return {"hash": hashlib.md5(text.encode()).hexdigest()}
    elif mode == "sha256":
        return {"hash": hashlib.sha256(text.encode()).hexdigest()}

    return {"error": "invalid mode"}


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
        return {"error": "invalid input"}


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
        header, payload, *_ = token.split(".")

        def decode(part):
            return json.loads(
                base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))
            )

        return {
            "header": decode(header),
            "payload": decode(payload)
        }

    except:
        return {"error": "invalid jwt"}
