import os
import re
import json
import time
import uuid
import hashlib
from typing import Any, Dict, List, Optional
import httpx
from backend.core.database import get_db
from backend.core.memory_vault import vault_get_secret, vault_set_secret, search_memories, store_memory
from backend.core.policy_engine import requires_approval, create_approval_request
from backend.core.trust_engine import utc_now_iso

AGENT_ROSTER = {
    "commander": "SOWA V5.0 Master Commander & Intent Router",
    "memory": "7-Layer Knowledge & Source Ledger",
    "cyber": "Cyber Defence & Digital Forensics Analyst",
    "bike": "Bike Guard Hardware & Geofence Sentinel",
    "creative": "Creative Intelligence & Media Director",
    "business": "Business Intelligence & Ads Strategist",
    "architect": "Full-Stack Development & Feature Lab Architect",
    "automation": "n8n & Cross-Device Workflow Orchestrator",
}

_DISCOVERED_MODEL_CACHE: Dict[str, Dict[str, Any]] = {}
_LAST_VERIFIED_ENGINE: Dict[str, str] = {
    "model": "gemini-3.6-flash",
    "provider": "gemini:gemini-3.6-flash",
    "status": "STANDBY",
}
_CACHE_TTL_SECONDS = 3600

def get_live_engine_info() -> Dict[str, str]:
    return dict(_LAST_VERIFIED_ENGINE)

def classify_intent_and_agent(text: str, mode: str) -> Dict[str, Any]:
    t = text.lower()
    sensitive_action = None
    if any(k in t for k in ["ডিলিট করো", "delete all", "মুছে ফেলো"]):
        sensitive_action = "delete"
    elif any(k in t for k in ["পাবলিশ করো", "publish now", "পোস্ট করে দাও"]):
        sensitive_action = "publish"
    elif any(k in t for k in ["অ্যাড চালু করো", "spend budget", "টাকা খরচ"]):
        sensitive_action = "spend"
    elif any(k in t for k in ["cirt-এ পাঠাও", "submit cirt"]):
        sensitive_action = "submit_cirt_report"

    agent = mode if mode in AGENT_ROSTER else "commander"
    if agent == "commander":
        if any(k in t for k in ["cyber", "সাইবার", "ফিশিং", "hack", "forensic", "ফরেনসিক", "cirt", "owasp"]):
            agent = "cyber"
        elif any(k in t for k in ["bike", "বাইক", "mitag", "geofence", "ট্র্যাকার"]):
            agent = "bike"
        elif any(k in t for k in ["website", "ওয়েবসাইট", "code", "কোড", "html", "python", "bkash", "বিকাশ"]):
            agent = "architect"
        elif any(k in t for k in ["ads", "অ্যাড", "seo", "business", "মার্কেটিং", "upwork", "fiverr"]):
            agent = "business"
        elif any(k in t for k in ["video", "ভিডিও", "design", "ডিজাইন", "logo", "লোগো", "motion"]):
            agent = "creative"
        elif any(k in t for k in ["n8n", "automation", "অটোমেশন", "workflow"]):
            agent = "automation"

    return {
        "agent": agent,
        "sensitive_action": sensitive_action,
        "plan_steps": [
            "১. অনুমোদিত মেমোরি ও সোর্স লেজার যাচাই",
            f"২. {AGENT_ROSTER[agent]} দ্বারা বিশ্লেষণ",
            "৩. প্রমাণ-নির্ভর (Zero-Fabrication) যাচাইকরণ",
        ],
    }

def _rank_gemini_model(name: str) -> tuple:
    n = name.lower()
    ver_match = re.search(r"gemini-(\d+(?:\.\d+)?)", n)
    version = float(ver_match.group(1)) if ver_match else 0.0
    is_flash = 1 if "flash" in n else 0
    is_lite = -1 if "lite" in n else 0
    is_exp = -1 if ("exp" in n or "preview" in n) else 0
    return (is_flash, version, is_lite, is_exp)

async def _discover_active_gemini_models(client: httpx.AsyncClient, api_key: str) -> List[str]:
    key_hash = hashlib.sha256(api_key.encode()).hexdigest()[:16]
    cached = _DISCOVERED_MODEL_CACHE.get(key_hash)
    if cached and (time.time() - cached["ts"] < _CACHE_TTL_SECONDS):
        models = list(cached["models"])
    else:
        discovered: List[str] = []
        excluded = ("embedding", "imagen", "veo", "aqa", "tts", "robotics", "computer-use", "deep-research", "bisect")
        if not api_key.startswith("AQ."):
            try:
                r = await client.get(
                    f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key}",
                    headers={"x-goog-api-key": api_key},
                    timeout=5.0,
                )
                if r.status_code == 200:
                    for m in r.json().get("models", []):
                        methods = m.get("supportedGenerationMethods", [])
                        raw_name = m.get("name", "").replace("models/", "").strip()
                        if "generateContent" in methods and raw_name.startswith("gemini"):
                            if not any(bad in raw_name.lower() for bad in excluded):
                                discovered.append(raw_name)
            except Exception:
                pass

        discovered = sorted(list(set(discovered)), key=_rank_gemini_model, reverse=True)
        for fb in ["gemini-3.6-flash", "gemini-2.5-flash", "gemini-flash-latest"]:
            if fb not in discovered:
                discovered.append(fb)
        models = discovered[:4]
        _DISCOVERED_MODEL_CACHE[key_hash] = {"ts": time.time(), "models": models}

    last_ok = vault_get_secret("last_working_model", "") or _LAST_VERIFIED_ENGINE.get("model", "")
    if last_ok and last_ok.startswith("gemini"):
        models = [last_ok] + [m for m in models if m != last_ok]
    return models

async def _call_gemini_self_healing(api_key: str, sys_prompt: str, contents: list) -> Dict[str, Any]:
    raw_keys = [k.strip().strip('"').strip("'") for k in (api_key or "").split(",") if k.strip()]
    for env_name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        ev = os.getenv(env_name, "").strip()
        if ev and ev not in raw_keys:
            raw_keys.append(ev)

    if not raw_keys:
        _LAST_VERIFIED_ENGINE.update({"model": "API Key নেই", "provider": "none", "status": "UNAVAILABLE"})
        return {"ok": False, "error": "ভল্টে কোনো Gemini API Key যুক্ত নেই। জোন ৮ থেকে তোমার API Key সেভ করো।"}

    last_err = "Gemini সংযোগ ব্যর্থ"
    timeout_cfg = httpx.Timeout(15.0, connect=5.0)
    async with httpx.AsyncClient(timeout=timeout_cfg) as client:
        for k in raw_keys:
            models = await _discover_active_gemini_models(client, k)
            endpoints = ["aiplatform"] if k.startswith("AQ.") else ["generativelanguage"]
            for ep in endpoints:
                for m in models:
                    try:
                        if ep == "aiplatform":
                            url = f"https://aiplatform.googleapis.com/v1/publishers/google/models/{m}:generateContent?key={k}"
                            payload = {
                                "systemInstruction": {"parts": [{"text": sys_prompt}]},
                                "contents": contents,
                                "generationConfig": {"temperature": 0.55},
                            }
                            res = await client.post(url, json=payload)
                        else:
                            url = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent?key={k}"
                            payload = {
                                "systemInstruction": {"parts": [{"text": sys_prompt}]},
                                "contents": contents,
                                "generationConfig": {"temperature": 0.55},
                            }
                            res = await client.post(url, headers={"x-goog-api-key": k}, json=payload)

                        data = res.json()
                        if res.status_code == 200 and data.get("candidates"):
                            raw = data["candidates"][0]["content"]["parts"][0]["text"]
                            vault_set_secret("last_working_model", m)
                            _LAST_VERIFIED_ENGINE.update({
                                "model": m,
                                "provider": f"gemini:{m}",
                                "status": "CONNECTED",
                            })
                            return {"ok": True, "provider": f"gemini:{m}", "model": m, "raw": raw}

                        msg = data.get("error", {}).get("message", f"HTTP {res.status_code}")
                        last_err = msg
                        if "has not been used in project" in msg or "is disabled" in msg or "API key not valid" in msg:
                            break
                    except Exception as e:
                        last_err = f"নেটওয়ার্ক বিলম্ব: {str(e)}"
    _LAST_VERIFIED_ENGINE.update({"model": "সংযোগ বিচ্ছিন্ন", "provider": "none", "status": "FALLBACK"})
    return {"ok": False, "error": last_err}

async def _call_openai(api_key: str, sys_prompt: str, user_text: str) -> Optional[Dict[str, Any]]:
    k = (api_key or os.getenv("OPENAI_API_KEY", "")).strip()
    if not k:
        return None
    try:
        async with httpx.AsyncClient(timeout=8.5) as client:
            res = await client.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {k}", "Content-Type": "application/json"},
                json={
                    "model": "gpt-4o-mini",
                    "messages": [{"role": "system", "content": sys_prompt}, {"role": "user", "content": user_text}],
                    "temperature": 0.55,
                },
            )
            if res.status_code == 200:
                raw = res.json()["choices"][0]["message"]["content"]
                _LAST_VERIFIED_ENGINE.update({"model": "gpt-4o-mini", "provider": "openai:gpt-4o-mini", "status": "CONNECTED"})
                return {"ok": True, "provider": "openai:gpt-4o-mini", "model": "gpt-4o-mini", "raw": raw}
    except Exception:
        return None
    return None

async def _call_claude(api_key: str, sys_prompt: str, user_text: str) -> Optional[Dict[str, Any]]:
    k = (api_key or os.getenv("ANTHROPIC_API_KEY", "")).strip()
    if not k:
        return None
    try:
        async with httpx.AsyncClient(timeout=8.5) as client:
            res = await client.post(
                "https://api.anthropic.com/v1/messages",
                headers={"x-api-key": k, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                json={
                    "model": "claude-3-5-sonnet-latest",
                    "max_tokens": 2000,
                    "system": sys_prompt,
                    "messages": [{"role": "user", "content": user_text}],
                },
            )
            if res.status_code == 200:
                raw = res.json()["content"][0]["text"]
                _LAST_VERIFIED_ENGINE.update({"model": "claude-3.5-sonnet", "provider": "anthropic:claude-3.5-sonnet", "status": "CONNECTED"})
                return {"ok": True, "provider": "anthropic:claude-3.5-sonnet", "model": "claude-3.5-sonnet", "raw": raw}
    except Exception:
        return None
    return None

async def probe_active_brain() -> Dict[str, str]:
    g_key = vault_get_secret("gemini_key").strip()
    o_key = vault_get_secret("openai_key").strip()
    c_key = vault_get_secret("claude_key").strip()
    if g_key:
        res = await _call_gemini_self_healing(
            g_key,
            'তুমি SOWA। কেবল JSON দাও: {"reply": "সক্রিয়"}',
            [{"role": "user", "parts": [{"text": "ping"}]}],
        )
        if res.get("ok"):
            return get_live_engine_info()
    if o_key:
        res = await _call_openai(o_key, "Reply ok", "ping")
        if res and res.get("ok"):
            return get_live_engine_info()
    if c_key:
        res = await _call_claude(c_key, "Reply ok", "ping")
        if res and res.get("ok"):
            return get_live_engine_info()
    return get_live_engine_info()

async def orchestrate_command(
    text: str,
    mode: str = "commander",
    history: Optional[List[Dict[str, str]]] = None,
    gemini_key: Optional[str] = None,
    openai_key: Optional[str] = None,
    claude_key: Optional[str] = None,
    context_data: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    task_id = f"tsk_{uuid.uuid4().hex[:12]}"
    started_at = utc_now_iso()
    routing = classify_intent_and_agent(text, mode)
    agent = routing["agent"]

    explicit_saved = False
    if any(k in text.lower() for k in ["মনে রাখো", "মনে রেখো", "সেভ করো", "remember"]):
        store_memory("knowledge", text.strip(), "user_explicit_command", confidence=0.98)
        explicit_saved = True

    if routing["sensitive_action"] and requires_approval(routing["sensitive_action"]):
        approval = create_approval_request(
            task_id=task_id,
            action_type=routing["sensitive_action"],
            action_summary=f"কমান্ড: {text}",
            risk_level="HIGH",
            scope=agent,
            payload={"text": text, "mode": mode},
        )
        return {
            "task_id": task_id,
            "reply": f"অনুমোদন প্রয়োজন: '{text}' কাজটি কার্যকর করার আগে তোমার চূড়ান্ত অনুমতি দরকার।",
            "agent": agent,
            "engine": "policy-gate",
            "active_model": _LAST_VERIFIED_ENGINE["model"],
            "verification_state": "PENDING_APPROVAL",
            "approval": approval,
            "plan": routing["plan_steps"],
            "code": "",
        }

    g_key = (gemini_key or vault_get_secret("gemini_key")).strip()
    o_key = (openai_key or vault_get_secret("openai_key")).strip()
    c_key = (claude_key or vault_get_secret("claude_key")).strip()

    relevant_mems = search_memories(text[:25], limit=6)
    mem_text = "\n".join([f"- [{m['type']}] {m['content']}" for m in relevant_mems]) or "কোনো পূর্ববর্তী মেমোরি নেই।"
    ctx_json = json.dumps(context_data or {}, ensure_ascii=False)

    sys_prompt = f"""তুমি SOWA NEURAL MATRIX V5.0 — খন্দকার রিসাল আহমেদের ব্যক্তিগত, প্রমাণ-নির্ভর AI সহকারী।
সক্রিয় এজেন্ট: {AGENT_ROSTER[agent]}।
সংরক্ষিত মেমোরি:
{mem_text}
ডিভাইস তথ্য: {ctx_json}

নিয়ম:
১. সর্বদা স্বাভাবিক, মানবিক ও বিশুদ্ধ বাংলা ফন্টে কথা বলবে (কখনো Banglish লিখবে না)।
২. কাল্পনিক তথ্য দেবে না। তথ্য না থাকলে স্পষ্টভাবে বলবে।
৩. অবশ্যই কেবল নিচের JSON ফরম্যাটে উত্তর দেবে:
{{
  "reply": "মানবিক ও স্পষ্ট বাংলা উত্তর",
  "fact_type": "VERIFIED | INFERENCE | PARTIAL",
  "save_memory": "মনে রাখার মতো নতুন তথ্য থাকলে লেখো, নাহলে ফাঁকা",
  "memory_category": "knowledge | preference | project",
  "code": "কোড চাইলে সম্পূর্ণ কোড এখানে দাও, নাহলে ফাঁকা"
}}"""

    provider_res = None
    if agent == "architect" and c_key:
        provider_res = await _call_claude(c_key, sys_prompt, text)
    if not provider_res and agent == "business" and o_key:
        provider_res = await _call_openai(o_key, sys_prompt, text)

    if not provider_res:
        contents = []
        for h in (history or [])[-6:]:
            role = "user" if h.get("role") == "user" else "model"
            contents.append({"role": role, "parts": [{"text": h.get("text", "")}]})
        contents.append({"role": "user", "parts": [{"text": text}]})
        provider_res = await _call_gemini_self_healing(g_key, sys_prompt, contents)

    if (not provider_res or not provider_res.get("ok")) and o_key:
        provider_res = await _call_openai(o_key, sys_prompt, text)
    if (not provider_res or not provider_res.get("ok")) and c_key:
        provider_res = await _call_claude(c_key, sys_prompt, text)

    if not provider_res or not provider_res.get("ok"):
        err_detail = provider_res.get("error") if provider_res else "Cloud API সংযোগ অনুপস্থিত"
        all_recent = search_memories("", limit=4)
        mem_lines = "\n".join([f"• {m['content']}" for m in all_recent])
        prefix = "তোমার তথ্যটি স্থায়ী মেমোরিতে সংরক্ষণ করেছি।\n\n" if explicit_saved else ""
        return {
            "task_id": task_id,
            "reply": (
                f"{prefix}বর্তমানে ক্লাউড এআই সংযোগে সমস্যা হচ্ছে ({err_detail})। "
                f"তবে লোকাল মেমোরি সচল আছে:\n{mem_lines or 'কোনো সংরক্ষিত মেমোরি নেই।'}"
            ),
            "agent": "memory",
            "engine": "local-autonomous-engine",
            "active_model": "LOCAL-AUTONOMOUS",
            "verification_state": "VERIFIED" if explicit_saved else "PARTIAL",
            "plan": routing["plan_steps"],
            "code": "",
        }

    raw_text = provider_res["raw"]
    try:
        cleaned = raw_text.replace("```json", "").replace("```", "").strip()
        parsed = json.loads(cleaned[cleaned.find("{"):cleaned.rfind("}") + 1])
    except Exception:
        parsed = {"reply": raw_text, "fact_type": "INFERENCE", "save_memory": "", "code": ""}

    if parsed.get("save_memory") and not explicit_saved:
        store_memory(
            parsed.get("memory_category", "knowledge"),
            parsed["save_memory"],
            f"ai:{provider_res['provider']}",
            confidence=0.88,
        )

    v_state = "VERIFIED" if (parsed.get("fact_type") == "VERIFIED" or explicit_saved) else "PARTIAL"
    finished_at = utc_now_iso()

    with get_db() as db:
        db.execute(
            "INSERT INTO task_ledger VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                task_id,
                text,
                json.dumps(routing["plan_steps"], ensure_ascii=False),
                agent,
                provider_res["provider"],
                "COMPLETED",
                v_state,
                json.dumps({"fact_type": parsed.get("fact_type", "INFERENCE")}, ensure_ascii=False),
                started_at,
                finished_at,
            ),
        )

    return {
        "task_id": task_id,
        "reply": parsed.get("reply", raw_text),
        "agent": agent,
        "engine": provider_res["provider"],
        "active_model": provider_res.get("model", provider_res["provider"]),
        "verification_state": v_state,
        "fact_type": parsed.get("fact_type", "INFERENCE"),
        "plan": routing["plan_steps"],
        "code": parsed.get("code", ""),
        "timestamp": finished_at,
    }
