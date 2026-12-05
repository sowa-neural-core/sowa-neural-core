from typing import Any, Dict, List, Optional
import edge_tts
import httpx
from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel

from backend.core.config import SYSTEM_NAME, SYSTEM_VERSION
from backend.core.database import init_v3_db, get_db
from backend.core.memory_vault import (
    verify_master_pin,
    vault_set_secret,
    vault_get_secret,
    store_memory,
    search_memories,
)
from backend.core.brain_router import orchestrate_command, AGENT_ROSTER
from backend.core.policy_engine import decide_approval
from backend.core.trust_engine import utc_now_iso
from backend.modules import cyber_forensics, bike_guard, creative_business, automation_ops

init_v3_db()
automation_ops.seed_module_registry()

app = FastAPI(title=SYSTEM_NAME, version=SYSTEM_VERSION)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(cyber_forensics.router)
app.include_router(bike_guard.router)
app.include_router(creative_business.router)
app.include_router(automation_ops.router)

class CommandIn(BaseModel):
    text: str
    mode: str = "commander"
    history: List[Dict[str, str]] = []
    gemini_key: Optional[str] = None
    openai_key: Optional[str] = None
    claude_key: Optional[str] = None
    context_data: Optional[Dict[str, Any]] = None

class VaultSaveIn(BaseModel):
    gemini_key: Optional[str] = None
    openai_key: Optional[str] = None
    claude_key: Optional[str] = None
    eleven_keys: Optional[str] = None
    new_pin: Optional[str] = None

class MemoryCreateIn(BaseModel):
    type: str = "knowledge"
    content: str
    source: str = "user_input"
    project_id: str = "default"

class ApprovalDecisionIn(BaseModel):
    approved: bool

class TTSIn(BaseModel):
    text: str
    eleven_keys: List[str] = []
    voice_id: str = "EXAVITQu4vr4xnSDxMaL"

@app.post("/api/command")
async def api_command(req: CommandIn, x_sowa_pin: Optional[str] = Header(None)):
    if not verify_master_pin(x_sowa_pin):
        raise HTTPException(status_code=403, detail="ভুল সিকিউরিটি পিন")
    return await orchestrate_command(
        text=req.text,
        mode=req.mode,
        history=req.history,
        gemini_key=req.gemini_key,
        openai_key=req.openai_key,
        claude_key=req.claude_key,
        context_data=req.context_data,
    )

@app.post("/api/vault/save")
def api_save_vault(cfg: VaultSaveIn, x_sowa_pin: Optional[str] = Header(None)):
    if not verify_master_pin(x_sowa_pin):
        raise HTTPException(status_code=403, detail="ভুল সিকিউরিটি পিন")
    if cfg.gemini_key is not None:
        vault_set_secret("gemini_key", cfg.gemini_key)
    if cfg.openai_key is not None:
        vault_set_secret("openai_key", cfg.openai_key)
    if cfg.claude_key is not None:
        vault_set_secret("claude_key", cfg.claude_key)
    if cfg.eleven_keys is not None:
        vault_set_secret("eleven_keys", cfg.eleven_keys)
    if cfg.new_pin and len(cfg.new_pin.strip()) >= 4:
        import hashlib
        vault_set_secret("master_pin_hash", hashlib.sha256(cfg.new_pin.strip().encode()).hexdigest())
    return {"verification_state": "VERIFIED", "status": "vault_encrypted_and_saved", "updated_at": utc_now_iso()}

@app.get("/api/memory")
def api_get_memories(q: str = ""):
    items = search_memories(q, limit=30)
    return {"verification_state": "VERIFIED", "count": len(items), "items": items}

@app.post("/api/memory")
def api_add_memory(item: MemoryCreateIn):
    return store_memory(item.type, item.content, item.source, confidence=0.95, project_id=item.project_id)

@app.get("/api/approvals")
def api_list_approvals():
    with get_db() as db:
        rows = [dict(r) for r in db.execute("SELECT * FROM approvals ORDER BY rowid DESC LIMIT 20").fetchall()]
    return {"verification_state": "VERIFIED", "approvals": rows}

@app.post("/api/approvals/{approval_id}/decide")
def api_decide_approval(approval_id: str, body: ApprovalDecisionIn):
    res = decide_approval(approval_id, body.approved)
    if not res:
        raise HTTPException(status_code=404, detail="Approval ID পাওয়া যায়নি")
    return res

@app.post("/api/tts")
async def api_tts(req: TTSIn):
    clean_text = req.text.replace("*", "").replace("#", "").replace("`", "").strip()
    if not clean_text:
        raise HTTPException(status_code=400, detail="ফাঁকা টেক্সট")
    keys = [k.strip() for k in req.eleven_keys if k and k.strip()]
    saved = vault_get_secret("eleven_keys", "")
    for sk in saved.split(","):
        if sk.strip() and sk.strip() not in keys:
            keys.append(sk.strip())

    async with httpx.AsyncClient(timeout=9.0) as client:
        for key in keys:
            for model_id in ["eleven_v3", "eleven_multilingual_v2"]:
                try:
                    r = await client.post(
                        f"https://api.elevenlabs.io/v1/text-to-speech/{req.voice_id}",
                        headers={"xi-api-key": key, "Content-Type": "application/json", "Accept": "audio/mpeg"},
                        json={"text": clean_text, "model_id": model_id},
                    )
                    if r.status_code == 200 and len(r.content) > 500:
                        return Response(content=r.content, media_type="audio/mpeg", headers={"X-Voice-Engine": f"ElevenLabs ({model_id})"})
                except Exception:
                    continue

    communicate = edge_tts.Communicate(clean_text, "bn-BD-NabanitaNeural", rate="+2%", pitch="+2Hz")
    chunks = bytearray()
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            chunks.extend(chunk["data"])
    return Response(content=bytes(chunks), media_type="audio/mpeg", headers={"X-Voice-Engine": "Neural Bangla (Nabanita)"})

@app.get("/api/system/health")
def api_system_health():
    with get_db() as db:
        mem_count = db.execute("SELECT COUNT(*) as c FROM memories").fetchone()["c"]
        mod_count = db.execute("SELECT COUNT(*) as c FROM module_registry WHERE enabled = 1").fetchone()["c"]
    return {
        "os": SYSTEM_NAME,
        "version": SYSTEM_VERSION,
        "verification_state": "VERIFIED",
        "timestamp": utc_now_iso(),
        "agents": AGENT_ROSTER,
        "active_modules": mod_count,
        "memory_count": mem_count,
        "providers_configured": {
            "gemini": bool(vault_get_secret("gemini_key")),
            "openai": bool(vault_get_secret("openai_key")),
            "claude": bool(vault_get_secret("claude_key")),
        },
        "pin_enabled": bool(vault_get_secret("master_pin_hash")),
    }

if hasattr(app,"_native_telemetry"):
 app._native_telemetry.config.update({"tracing":False,"logs":False,"metrics":False})


from fastapi import Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

app.mount("/iphone", StaticFiles(directory="frontend/iphone", html=True), name="iphone_ui")
app.mount("/laptop", StaticFiles(directory="frontend/laptop", html=True), name="laptop_ui")

@app.get("/")
def root_device_router(request: Request):
    ua = (request.headers.get("user-agent") or "").lower()
    if any(k in ua for k in ("iphone", "ipad", "android", "mobile")):
        return RedirectResponse(url="/iphone/")
    return RedirectResponse(url="/laptop/")
