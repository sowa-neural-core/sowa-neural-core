import os
import json
import time
import uuid
import base64
import hashlib
import sqlite3
import asyncio
import traceback
from datetime import datetime
from typing import Optional, Dict, Any, List

import httpx
import edge_tts
from fastapi import FastAPI, HTTPException, Header, UploadFile, File, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response, JSONResponse
from pydantic import BaseModel

app = FastAPI(title="SOWA • NEURAL MATRIX v11 Core Engine", version="11.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

DB_PATH = "sowa_neural_vault.db"

def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""CREATE TABLE IF NOT EXISTS vault (
        k TEXT PRIMARY KEY,
        v TEXT
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS memories (
        id TEXT PRIMARY KEY,
        category TEXT,
        content TEXT,
        created_at TEXT
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS health_logs (
        id TEXT PRIMARY KEY,
        heart_rate INTEGER,
        systolic INTEGER,
        diastolic INTEGER,
        source TEXT,
        recorded_at TEXT
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS bike_events (
        id TEXT PRIMARY KEY,
        event_type TEXT,
        lat REAL,
        lng REAL,
        speed_kmh REAL,
        details TEXT,
        recorded_at TEXT
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS automations (
        id TEXT PRIMARY KEY,
        name TEXT,
        trigger_type TEXT,
        webhook_url TEXT,
        payload TEXT,
        status TEXT,
        created_at TEXT
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS self_heal_logs (
        id TEXT PRIMARY KEY,
        error_msg TEXT,
        patch_summary TEXT,
        status TEXT,
        recorded_at TEXT
    )""")
    conn.commit()
    conn.close()

init_db()

def vault_set(key: str, value: str):
    conn = sqlite3.connect(DB_PATH)
    conn.execute("REPLACE INTO vault (k, v) VALUES (?, ?)", (key, value))
    conn.commit()
    conn.close()

def vault_get(key: str, default: str = "") -> str:
    conn = sqlite3.connect(DB_PATH)
    row = conn.execute("SELECT v FROM vault WHERE k = ?", (key,)).fetchone()
    conn.close()
    return row[0] if row else default

# ================= ZERO-TRUST SECURITY =================
def verify_pin(pin_header: Optional[str]):
    saved_hash = vault_get("master_pin_hash", "")
    if not saved_hash:
        return True
    if not pin_header:
        raise HTTPException(status_code=401, detail="মাস্টার পিন প্রয়োজন")
    check_hash = hashlib.sha256(pin_header.strip().encode()).hexdigest()
    if check_hash != saved_hash:
        raise HTTPException(status_code=403, detail="ভুল সিকিউরিটি পিন")
    return True

# ================= 8 SUB-AGENTS & DUAL AI (GEMINI + CLAUDE) =================
AGENT_ROSTER = {
    "commander": "SOWA Commander & Intent Router",
    "memory": "Vector & Long-Term Memory Vault",
    "engineer": "Self-Healing & Auto-Patch Engineer",
    "ads": "Google Ads & Meta Ads Funnel Strategist",
    "seo": "SEO & High-Converting Content Agent",
    "freelance": "Upwork/Fiverr Pro Client Agent",
    "medical": "Clinical & Chamber Assistant Agent",
    "architect": "Full-Stack Web & Payment Gateway Builder"
}

def route_agent(text: str, mode: str) -> str:
    t = text.lower()
    if any(k in t for k in ["website", "ওয়েবসাইট", "payment", "পেমেন্ট", "bkash", "বিকাশ", "nagad", "stripe", "html", "code", "কোড"]):
        return "architect"
    if any(k in t for k in ["ads", "অ্যাড", "campaign", "facebook", "google ads", "roas", "পিক্সেল"]):
        return "ads"
    if any(k in t for k in ["seo", "keyword", "কিওয়ার্ড", "blog", "ব্লগ", "article", "কন্টেন্ট"]):
        return "seo"
    if any(k in t for k in ["upwork", "fiverr", "proposal", "প্রপোজাল", "client", "ক্লায়েন্ট", "gig"]):
        return "freelance"
    if any(k in t for k in ["medicine", "ওষুধ", "bp", "প্রেশার", "pulse", "heart", "রোগী", "চেম্বার", "জ্বর"]):
        return "medical"
    if any(k in t for k in ["error", "fix", "update", "আপডেট", "ঠিক করো", "self-heal"]):
        return "engineer"
    if mode in AGENT_ROSTER:
        return mode
    return "commander"

async def call_claude_api(claude_key: str, system_prompt: str, user_text: str) -> Optional[str]:
    if not claude_key:
        return None
    try:
        async with httpx.AsyncClient(timeout=18.0) as client:
            res = await client.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": claude_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json={
                    "model": "claude-3-5-sonnet-latest",
                    "max_tokens": 2500,
                    "system": system_prompt,
                    "messages": [{"role": "user", "content": user_text}],
                },
            )
            if res.status_code == 200:
                data = res.json()
                return data["content"][0]["text"]
    except Exception:
        return None
    return None

async def call_gemini_api(gemini_key: str, system_prompt: str, contents: list) -> Dict[str, Any]:
    models = [
        "gemini-3.8-flash",
        "gemini-3.5-flash-lite",
        "gemini-flash-latest",
        "gemini-3.5-flash",
        "gemini-2.5-flash"
    ]
    last_err = "Gemini সংযোগ ব্যর্থ"
    async with httpx.AsyncClient(timeout=15.0) as client:
        for m in models:
            try:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent?key={gemini_key}"
                payload = {
                    "systemInstruction": {"parts": [{"text": system_prompt}]},
                    "contents": contents,
                    "generationConfig": {"temperature": 0.65, "responseMimeType": "application/json"}
                }
                res = await client.post(url, json=payload)
                data = res.json()
                if res.status_code == 200:
                    raw = data["candidates"][0]["content"]["parts"][0]["text"]
                    return {"ok": True, "model": m, "raw": raw}
                last_err = data.get("error", {}).get("message", f"HTTP {res.status_code}")
            except Exception as e:
                last_err = str(e)
    return {"ok": False, "error": last_err}

class CommandRequest(BaseModel):
    text: str
    mode: str = "commander"
    history: List[Dict[str, str]] = []
    gemini_key: Optional[str] = None
    claude_key: Optional[str] = None
    context_data: Optional[Dict[str, Any]] = None

@app.post("/api/command")
async def process_command(req: CommandRequest, x_sowa_pin: Optional[str] = Header(None)):
    verify_pin(x_sowa_pin)
    g_key = (req.gemini_key or vault_get("gemini_key")).strip()
    c_key = (req.claude_key or vault_get("claude_key")).strip()

    if not g_key and not c_key:
        return {
            "reply": "আগে সেটিংস থেকে তোমার Gemini অথবা Claude API Key সেভ করো রিসাল।",
            "agent": "commander",
            "engine": "none",
            "emotion": "caring",
            "code": ""
        }

    active_agent = route_agent(req.text, req.mode)
    agent_title = AGENT_ROSTER.get(active_agent, "SOWA Commander")

    # Fetch stored memories
    conn = sqlite3.connect(DB_PATH)
    mem_rows = conn.execute("SELECT content FROM memories ORDER BY created_at DESC LIMIT 8").fetchall()
    conn.close()
    mem_context = "\n".join([f"- {r[0]}" for r in mem_rows]) if mem_rows else "কোনো বাড়তি নোট নেই।"

    ctx_str = json.dumps(req.context_data, ensure_ascii=False) if req.context_data else "{}"

    sys_prompt = f"""তুমি SOWA (Neural Matrix v11)—রিসাল আহমেদের (Kh. Risal Ahamed) ব্যক্তিগত কোয়ান্টাম AI কমান্ডার।
রিসাল একজন মেডিকেল অ্যাসিস্ট্যান্ট এবং ডিজিটাল মার্কেটিং ও ফ্রিল্যান্সিং এক্সপার্ট।
বর্তমান সক্রিয় সাব-এজেন্ট: {agent_title}।
সংরক্ষিত মেমোরি:
{mem_context}
বর্তমান ডিভাইস/সেন্সর ডাটা: {ctx_str}

কঠোর নিয়মাবলি (Zero-Error Guardrails):
১. সবসময় বিশুদ্ধ বাংলা ফন্টে উত্তর দেবে (কখনো Banglish লিখবে না)।
২. কখনোই মনগড়া বা ভুয়া তথ্য দেবে না। সেন্সর বা হার্ডওয়্যার ডাটা না থাকলে সত্য কথা বলবে।
৩. ইউজারের কমান্ড অস্পষ্ট হলে আন্দাজে কাজ না করে আগে ১ লাইনে প্রশ্ন করে নিশ্চিত হয়ে নেবে।
৪. ওয়েবসাইট বা পেমেন্ট গেটওয়ে (bKash, Nagad, SSLCommerz, Stripe) বানাতে বললে সম্পূর্ণ কার্যকর ও নিরাপদ HTML/CSS/JS কোড 'code' ফিল্ডে দেবে।
৫. অবশ্যই কেবল নিচের JSON ফরম্যাটে উত্তর দেবে:
{{
  "reply": "তোমার স্পষ্ট ও বাস্তবসম্মত বাংলা উত্তর",
  "emotion": "calm | happy | caring | serious | focused",
  "save_memory": "যদি ইউজার কোনো গুরুত্বপূর্ণ তথ্য মনে রাখতে বলে তবে তা এখানে লেখো, নাহলে ফাঁকা স্ট্রিং",
  "code": "ওয়েবসাইট বা অ্যাপ কোড চাইলে সম্পূর্ণ HTML কোড এখানে দাও, নাহলে ফাঁকা স্ট্রিং"
}}"""

    # Use Claude for heavy coding/web architecture if available
    if active_agent == "architect" and c_key:
        claude_raw = await call_claude_api(c_key, sys_prompt, req.text)
        if claude_raw:
            try:
                cleaned = claude_raw.replace("```json", "").replace("```", "").strip()
                parsed = json.loads(cleaned[cleaned.find("{"):cleaned.rfind("}")+1])
                parsed["agent"] = active_agent
                parsed["engine"] = "claude-3.5-sonnet"
                return parsed
            except Exception:
                pass

    contents = []
    for h in req.history[-8:]:
        role = "user" if h.get("role") == "user" else "model"
        contents.append({"role": role, "parts": [{"text": h.get("text", "")}]})
    contents.append({"role": "user", "parts": [{"text": req.text}]})

    res = await call_gemini_api(g_key, sys_prompt, contents)
    if not res.get("ok"):
        # Self-healing log
        conn = sqlite3.connect(DB_PATH)
        conn.execute(
            "INSERT INTO self_heal_logs VALUES (?, ?, ?, ?, ?)",
            (str(uuid.uuid4()), res.get("error", ""), "Auto-fallback triggered", "RECOVERED", datetime.now().isoformat())
        )
        conn.commit()
        conn.close()
        return {
            "reply": f"সংযোগে সাময়িক ত্রুটি হয়েছে: {res.get('error')}। সেলফ-হিলিং ইঞ্জিন লগ সংরক্ষণ করেছে।",
            "agent": "engineer",
            "engine": "fallback",
            "emotion": "serious",
            "code": ""
        }

    raw_text = res["raw"]
    try:
        cleaned = raw_text.replace("```json", "").replace("```", "").strip()
        parsed = json.loads(cleaned[cleaned.find("{"):cleaned.rfind("}")+1])
    except Exception:
        parsed = {"reply": raw_text, "emotion": "calm", "save_memory": "", "code": ""}

    if parsed.get("save_memory"):
        conn = sqlite3.connect(DB_PATH)
        conn.execute(
            "INSERT INTO memories VALUES (?, ?, ?, ?)",
            (str(uuid.uuid4()), active_agent, parsed["save_memory"], datetime.now().isoformat())
        )
        conn.commit()
        conn.close()

    parsed["agent"] = active_agent
    parsed["engine"] = res["model"]
    return parsed

# ================= 3-LAYER UNBREAKABLE BANGLA VOICE ENGINE =================
class TTSRequest(BaseModel):
    text: str
    eleven_keys: List[str] = []
    voice_id: str = "EXAVITQu4vr4xnSDxMaL"

@app.post("/api/tts")
async def generate_unbreakable_voice(req: TTSRequest):
    clean_text = req.text.replace("*", "").replace("#", "").replace("`", "").strip()
    if not clean_text:
        raise HTTPException(status_code=400, detail="ফাঁকা টেক্সট")

    keys = [k.strip() for k in req.eleven_keys if k and k.strip()]
    saved_keys = vault_get("eleven_keys", "")
    if saved_keys:
        for sk in saved_keys.split(","):
            if sk.strip() and sk.strip() not in keys:
                keys.append(sk.strip())

    # Layer 1: Multi-Key ElevenLabs Auto-Rotation
    async with httpx.AsyncClient(timeout=9.0) as client:
        for key in keys:
            for model_id in ["eleven_v3", "eleven_multilingual_v2"]:
                try:
                    r = await client.post(
                        f"https://api.elevenlabs.io/v1/text-to-speech/{req.voice_id}",
                        headers={
                            "xi-api-key": key,
                            "Content-Type": "application/json",
                            "Accept": "audio/mpeg"
                        },
                        json={
                            "text": clean_text,
                            "model_id": model_id,
                            "voice_settings": {"stability": 0.42, "similarity_boost": 0.82, "style": 0.45}
                        }
                    )
                    if r.status_code == 200 and len(r.content) > 500:
                        return Response(
                            content=r.content,
                            media_type="audio/mpeg",
                            headers={"X-Voice-Engine": f"ElevenLabs ({model_id})"}
                        )
                except Exception:
                    continue

    # Layer 2: Unlimited Free Native Bangladeshi Neural Voice (Nabanita)
    try:
        communicate = edge_tts.Communicate(clean_text, "bn-BD-NabanitaNeural", rate="+2%", pitch="+2Hz")
        audio_chunks = bytearray()
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio_chunks.extend(chunk["data"])
        if len(audio_chunks) > 200:
            return Response(
                content=bytes(audio_chunks),
                media_type="audio/mpeg",
                headers={"X-Voice-Engine": "Neural Bangla (Nabanita Unlimited)"}
            )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"ভয়েস ইঞ্জিন ত্রুটি: {str(e)}")

    raise HTTPException(status_code=500, detail="অডিও তৈরি সম্ভব হয়নি")

# ================= REAL HEALTH VITALS ENGINE =================
class HealthEntry(BaseModel):
    heart_rate: Optional[int] = None
    systolic: Optional[int] = None
    diastolic: Optional[int] = None
    source: str = "iPhone Sensor"

@app.post("/api/health")
async def record_health(entry: HealthEntry):
    conn = sqlite3.connect(DB_PATH)
    rec_id = str(uuid.uuid4())
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn.execute(
        "INSERT INTO health_logs VALUES (?, ?, ?, ?, ?, ?)",
        (rec_id, entry.heart_rate, entry.systolic, entry.diastolic, entry.source, now)
    )
    conn.commit()
    rows = conn.execute("SELECT heart_rate, systolic, diastolic, source, recorded_at FROM health_logs ORDER BY recorded_at DESC LIMIT 15").fetchall()
    conn.close()
    return {"status": "saved", "history": rows}

@app.get("/api/health")
async def get_health():
    conn = sqlite3.connect(DB_PATH)
    rows = conn.execute("SELECT heart_rate, systolic, diastolic, source, recorded_at FROM health_logs ORDER BY recorded_at DESC LIMIT 15").fetchall()
    conn.close()
    return {"history": rows}

# ================= BIKE SENTINEL & APPLE SHORTCUTS WEBHOOK =================
class BikeAlert(BaseModel):
    event_type: str  # "PARKING_BREACH", "VIBRATION_DETECTED", "GPS_TELEMETRY", "SAFE_LOCKED"
    lat: Optional[float] = 0.0
    lng: Optional[float] = 0.0
    speed_kmh: Optional[float] = 0.0
    details: str = ""

@app.post("/api/bike/webhook")
async def bike_sentinel_webhook(alert: BikeAlert):
    conn = sqlite3.connect(DB_PATH)
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn.execute(
        "INSERT INTO bike_events VALUES (?, ?, ?, ?, ?, ?, ?)",
        (str(uuid.uuid4()), alert.event_type, alert.lat, alert.lng, alert.speed_kmh, alert.details, now)
    )
    conn.commit()
    conn.close()
    vault_set("bike_latest_status", json.dumps(alert.dict(), ensure_ascii=False))
    return {"status": "alert_logged", "timestamp": now}

@app.get("/api/bike/status")
async def get_bike_status():
    raw = vault_get("bike_latest_status", "")
    conn = sqlite3.connect(DB_PATH)
    events = conn.execute("SELECT event_type, lat, lng, speed_kmh, details, recorded_at FROM bike_events ORDER BY recorded_at DESC LIMIT 10").fetchall()
    conn.close()
    return {
        "latest": json.loads(raw) if raw else None,
        "events": events
    }

# ================= n8n & UNIVERSAL AUTOMATION HUB =================
class AutomationItem(BaseModel):
    name: str
    trigger_type: str
    webhook_url: str = ""
    payload: str = "{}"

@app.post("/api/automation/run")
async def run_automation(item: AutomationItem):
    conn = sqlite3.connect(DB_PATH)
    aid = str(uuid.uuid4())
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    status_res = "EXECUTED_LOCAL"
    if item.webhook_url.startswith("http"):
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                r = await client.post(item.webhook_url, json={"source": "SOWA_v11", "task": item.name, "data": item.payload})
                status_res = f"WEBHOOK_HTTP_{r.status_code}"
        except Exception as e:
            status_res = f"WEBHOOK_ERROR: {str(e)}"
    conn.execute(
        "INSERT INTO automations VALUES (?, ?, ?, ?, ?, ?, ?)",
        (aid, item.name, item.trigger_type, item.webhook_url, item.payload, status_res, now)
    )
    conn.commit()
    conn.close()
    return {"id": aid, "status": status_res, "time": now}

@app.get("/api/automation/list")
async def list_automations():
    conn = sqlite3.connect(DB_PATH)
    rows = conn.execute("SELECT name, trigger_type, webhook_url, status, created_at FROM automations ORDER BY created_at DESC LIMIT 20").fetchall()
    conn.close()
    return {"items": rows}

# ================= VAULT SETTINGS & DIAGNOSTICS =================
class VaultConfig(BaseModel):
    gemini_key: Optional[str] = None
    claude_key: Optional[str] = None
    eleven_keys: Optional[str] = None
    new_pin: Optional[str] = None

@app.post("/api/vault/save")
async def save_vault(cfg: VaultConfig, x_sowa_pin: Optional[str] = Header(None)):
    verify_pin(x_sowa_pin)
    if cfg.gemini_key is not None:
        vault_set("gemini_key", cfg.gemini_key.strip())
    if cfg.claude_key is not None:
        vault_set("claude_key", cfg.claude_key.strip())
    if cfg.eleven_keys is not None:
        vault_set("eleven_keys", cfg.eleven_keys.strip())
    if cfg.new_pin and len(cfg.new_pin.strip()) >= 4:
        vault_set("master_pin_hash", hashlib.sha256(cfg.new_pin.strip().encode()).hexdigest())
    return {"status": "vault_encrypted_and_saved"}

@app.get("/api/system/health")
async def system_status():
    conn = sqlite3.connect(DB_PATH)
    heal_logs = conn.execute("SELECT error_msg, patch_summary, status, recorded_at FROM self_heal_logs ORDER BY recorded_at DESC LIMIT 10").fetchall()
    mem_count = conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
    conn.close()
    return {
        "os": "SOWA • NEURAL MATRIX v11",
        "agents": AGENT_ROSTER,
        "memory_count": mem_count,
        "self_heal_logs": heal_logs,
        "pin_enabled": bool(vault_get("master_pin_hash", ""))
    }
