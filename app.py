from fastapi import FastAPI, Request, UploadFile, File
from fastapi.responses import HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.sessions import SessionMiddleware
import os
import base64
import hashlib
import json
from datetime import datetime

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
    secret_key=os.getenv("SECRET_KEY", "cipher_secret_key_2025")
)

UPLOAD_DIR = "uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)

# Initialize Groq (without crashing if missing)
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
groq_client = None
if GROQ_API_KEY:
    try:
        from groq import Groq
        groq_client = Groq(api_key=GROQ_API_KEY)
        print("✅ Groq client initialized")
    except Exception as e:
        print(f"⚠️ Groq init failed: {e}")
else:
    print("⚠️ GROQ_API_KEY not set - running in demo mode")

PERSONALITY_PROMPTS = {
    "expert": "You are CIPHER AI, a senior cybersecurity expert. Be precise, technical, and direct.",
    "mentor": "You are CIPHER AI, a cybersecurity mentor. Explain concepts clearly with examples.",
    "analyst": "You are CIPHER AI, a threat intelligence analyst. Be data-driven and structured."
}

# HTML TEMPLATE (simplified version)
HTML_TEMPLATE = '''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1.0">
<title>CIPHER AI</title>
<style>
:root{--bg:#03050e;--p:#7c3aed;--green:#10b981;--red:#f87171;--txt:#dde4f0;--mono:'Courier New',monospace;}
*{margin:0;padding:0;box-sizing:border-box;}
body{background:var(--bg);color:var(--txt);font-family:system-ui;height:100vh;overflow:hidden;}
.glass{background:rgba(7,12,28,.88);backdrop-filter:blur(30px);border:1px solid rgba(255,255,255,.06);border-radius:20px;}
.ibox{background:rgba(255,255,255,.03);border:1px solid rgba(255,255,255,.08);color:var(--txt);outline:none;padding:12px;border-radius:12px;}
.btnP{background:linear-gradient(135deg,#5418c8,#7c3aed);color:#fff;border:none;padding:12px;border-radius:12px;cursor:pointer;}
.modeBtn{border:1px solid rgba(255,255,255,.07);color:#aaa;background:none;cursor:pointer;padding:8px 18px;border-radius:30px;}
.modeActive{border-color:var(--p)!important;color:#fff!important;}
.userBubble{background:rgba(124,58,237,.2);padding:12px;border-radius:20px;max-width:80%;margin-left:auto;}
.botBox{background:rgba(10,15,34,.8);padding:12px;border-radius:20px;border-left:3px solid var(--p);}
.sendBtn{width:48px;height:48px;border-radius:12px;background:linear-gradient(135deg,#5418c8,#7c3aed);border:none;cursor:pointer;}
.toast{position:fixed;bottom:20px;left:50%;transform:translateX(-50%);background:#0d1428;border:1px solid var(--p);padding:10px 20px;border-radius:20px;z-index:9999;}
.scrollbar::-webkit-scrollbar{width:3px;}
.scrollbar::-webkit-scrollbar-thumb{background:var(--p);border-radius:20px;}
</style>
</head>
<body>
<div style="height:100vh;display:flex;gap:8px;padding:8px;">
  <div class="glass" style="width:260px;display:flex;flex-direction:column;padding:14px;">
    <h2 style="color:var(--p);margin-bottom:14px;">⚡ CIPHER AI</h2>
    <button onclick="newChat()" style="margin-bottom:14px;padding:10px;background:rgba(124,58,237,.1);border:1px solid var(--p);border-radius:12px;color:#fff;cursor:pointer;">+ NEW CHAT</button>
    <div style="font-size:11px;color:#aaa;margin-bottom:6px;">HISTORY</div>
    <div id="historyBox" class="scrollbar" style="flex:1;overflow-y:auto;"></div>
    <div style="margin-top:auto;padding-top:12px;">
      <div id="profileBtn" onclick="toggleProfile()" style="display:flex;align-items:center;gap:8px;padding:8px;border-radius:12px;cursor:pointer;background:rgba(255,255,255,.03);">
        <div id="avatar" style="width:32px;height:32px;border-radius:8px;background:var(--p);display:flex;align-items:center;justify-content:center;">👤</div>
        <div><div id="userName">Guest</div><div style="font-size:10px;color:#aaa;">Guest</div></div>
      </div>
    </div>
  </div>
  <div style="flex:1;display:flex;flex-direction:column;gap:8px;">
    <div class="glass" style="padding:10px 16px;display:flex;justify-content:space-between;">
      <span>🤖 CIPHER AI Security Assistant</span>
      <div style="display:flex;gap:5px;">
        <button onclick="setMode('fast')" id="fastBtn" class="modeBtn modeActive">FAST</button>
        <button onclick="setMode('code')" id="codeBtn" class="modeBtn">CODE</button>
        <button onclick="setMode('thinking')" id="thinkBtn" class="modeBtn">THINK</button>
      </div>
    </div>
    <div id="chatBox" class="glass scrollbar" style="flex:1;overflow-y:auto;padding:16px;display:flex;flex-direction:column;gap:12px;"></div>
    <div class="glass" style="padding:10px;display:flex;gap:8px;">
      <textarea id="prompt" rows="2" placeholder="Ask anything about cybersecurity..." class="ibox" style="flex:1;resize:none;" onkeydown="if(event.key==='Enter'&&!event.shiftKey){event.preventDefault();sendMsg();}"></textarea>
      <button onclick="sendMsg()" class="sendBtn">➤</button>
    </div>
  </div>
</div>
<script>
let mode = "fast", chats = [], curChat = null, loggedUser = null;
function toast(m){let t=document.createElement("div");t.className="toast";t.innerText=m;document.body.appendChild(t);setTimeout(()=>t.remove(),2000);}
function esc(t){return String(t).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;");}
function showWelcome(){document.getElementById("chatBox").innerHTML=`<div style="text-align:center;padding:40px;"><div style="font-size:48px;">⚡</div><h3>CIPHER AI Ready</h3><p style="color:#aaa;">Ask me anything about cybersecurity</p></div>`;}
function setMode(m){mode=m;document.querySelectorAll(".modeBtn").forEach(b=>b.classList.remove("modeActive"));document.getElementById(m+"Btn").classList.add("modeActive");}
async function sendMsg(){let el=document.getElementById("prompt"),txt=el.value.trim();if(!txt)return;addUserMsg(txt);el.value="";let typing=addTyping();try{let res=await fetch("/chat",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({message:txt,mode:mode,personality:"expert"})});let data=await res.json();typing.remove();addBotMsg(data.response||"No response");if(!curChat){curChat={id:Date.now(),title:txt.slice(0,30),messages:[]};chats.unshift(curChat);}curChat.messages.push({user:txt,bot:data.response});localStorage.setItem("cipher_history",JSON.stringify(chats));renderHistory();}catch(e){typing.remove();addBotMsg("Error: "+e.message);}}
function addUserMsg(t){let d=document.createElement("div");d.className="userBubble";d.innerHTML=esc(t);document.getElementById("chatBox").appendChild(d);d.scrollIntoView();}
function addBotMsg(t){let d=document.createElement("div");d.className="botBox";d.innerHTML=esc(t);document.getElementById("chatBox").appendChild(d);d.scrollIntoView();}
function addTyping(){let d=document.createElement("div");d.className="botBox";d.id="typing";d.innerHTML="<span>●</span> <span>●</span> <span>●</span>";d.style.opacity="0.6";document.getElementById("chatBox").appendChild(d);d.scrollIntoView();return d;}
function renderHistory(){let box=document.getElementById("historyBox");box.innerHTML="";if(!chats.length){box.innerHTML="<div style='color:#aaa;padding:12px;text-align:center;'>No chats</div>";return;}chats.forEach(c=>{let d=document.createElement("div");d.innerText=c.title;d.style.cssText="padding:8px 12px;border-radius:10px;border:1px solid rgba(255,255,255,.05);margin-bottom:4px;cursor:pointer;font-size:12px;";if(curChat&&c.id===curChat.id)d.style.borderColor="#7c3aed";d.onclick=()=>loadChat(c.id);box.appendChild(d);});}
function loadChat(id){let c=chats.find(x=>x.id===id);if(!c)return;curChat=c;let box=document.getElementById("chatBox");box.innerHTML="";c.messages.forEach(m=>{let u=document.createElement("div");u.className="userBubble";u.innerHTML=esc(m.user);box.appendChild(u);let b=document.createElement("div");b.className="botBox";b.innerHTML=esc(m.bot);box.appendChild(b);});renderHistory();}
function newChat(){curChat=null;showWelcome();renderHistory();}
function loadChats(){try{chats=JSON.parse(localStorage.getItem("cipher_history")||"[]");}catch(e){}renderHistory();}
loadChats();showWelcome();
</script>
</body>
</html>'''

@app.get("/", response_class=HTMLResponse)
async def home():
    return HTMLResponse(content=HTML_TEMPLATE)

@app.post("/login")
async def login(data: dict, request: Request):
    email = data.get("email", "").strip()
    password = data.get("password", "")
    if not email or not password:
        return {"ok": False, "message": "Please fill in all fields"}
    user = {"name": email.split("@")[0].capitalize(), "email": email}
    request.session["user"] = user
    return {"ok": True, "user": user}

@app.post("/signup")
async def signup(data: dict, request: Request):
    name = data.get("name", "").strip()
    email = data.get("email", "").strip()
    password = data.get("password", "")
    if not name or not email or not password:
        return {"ok": False, "message": "Please fill in all fields"}
    if len(password) < 6:
        return {"ok": False, "message": "Password must be at least 6 characters"}
    user = {"name": name, "email": email}
    request.session["user"] = user
    return {"ok": True, "user": user}

@app.post("/logout")
async def logout(request: Request):
    request.session.clear()
    return {"ok": True}

@app.get("/me")
async def me(request: Request):
    user = request.session.get("user")
    return {"ok": True, "user": user} if user else {"ok": False}

@app.post("/chat")
async def chat(data: dict):
    try:
        message = data.get("message", "").strip()
        mode = data.get("mode", "fast")
        personality = data.get("personality", "expert")
        
        system_prompt = PERSONALITY_PROMPTS.get(personality, PERSONALITY_PROMPTS["expert"])
        
        # Demo mode if no API key
        if not groq_client:
            return {
                "ok": True,
                "mode_used": mode,
                "response": f"""## ⚡ CIPHER AI (Demo Mode)

**Mode:** {mode.upper()}

Your question: *{message[:100]}*

---

### 💡 Quick Start:

To get full AI responses, add your **GROQ_API_KEY** in Railway Variables:

1. Go to your Railway project → **Variables**
2. Add key: `GROQ_API_KEY`
3. Value: `your_api_key_from_console.groq.com`
4. Redeploy

**Current Status:** ✅ Chat UI working | ✅ History saving | ⏳ Waiting for API key

Need help? Visit [console.groq.com](https://console.groq.com) to get your free API key.""",
                "rag_used": False
            }
        
        # AI response
        completion = groq_client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            temperature=0.7,
            max_tokens=2048,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": message}
            ]
        )
        
        return {
            "ok": True,
            "mode_used": mode,
            "response": completion.choices[0].message.content,
            "rag_used": False
        }
        
    except Exception as e:
        return {
            "ok": True,
            "mode_used": data.get("mode", "fast"),
            "response": f"## ⚠️ Error\n\n{str(e)}\n\n**Troubleshooting:**\n- Check your GROQ_API_KEY is valid\n- Ensure you have credits available\n- Try again in a moment",
            "rag_used": False
        }

@app.post("/upload")
async def upload_file(file: UploadFile = File(...)):
    try:
        filepath = os.path.join(UPLOAD_DIR, file.filename)
        content = await file.read()
        with open(filepath, "wb") as f:
            f.write(content)
        return {"ok": True, "message": f"{file.filename} uploaded"}
    except Exception as e:
        return {"ok": False, "message": str(e)}

if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", 8080))
    print(f"🚀 CIPHER AI starting on port {port}")
    print(f"🔑 GROQ_API_KEY: {'✅ Set' if GROQ_API_KEY else '❌ Not set - running in demo mode'}")
    uvicorn.run(app, host="0.0.0.0", port=port)
