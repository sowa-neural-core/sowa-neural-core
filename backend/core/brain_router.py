import os
import re
import json
import time
import uuid
import hashlib
from typing import Any, Dict, List, Optional
import httpx
from backend.core.database import get_db
from backend.core.memory_vault import vault_get_secret, search_memories, store_memory
from backend.core.policy_engine import requires_approval, create_approval_request
from backend.core.trust_engine import utc_now_iso

AGENT_ROSTER = {
    "commander": "SOWA V3.0 Master Commander & Intent Router",
    "memory": "7-Layer Knowledge & Source Ledger",
    "cyber": "Cyber Defence & Digital Forensics Analyst",
    "bike": "Bike Guard Hardware & Geofence Sentinel",
    "creative": "Creative Intelligence & Media Director",
    "business": "Business Intelligence & Ads Strategist",
    "architect": "Full-Stack Development & Sandbox Engineer",
    "automation": "n8n & Cross-Device Workflow Orchestrator",
}

_DISCOVERED_MODEL_CACHE: Dict[str, Dict[str, Any]] = {}
_CACHE_TTL_SECONDS = 1800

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
            f"২. {AGENT_ROSTER[agent]} দ্বারা স্বয়ংক্রিয় বিশ্লেষণ",
            "৩. Zero-Fabrication ট্রাস্ট ও এভিডেন্স লেবেল যুক্তকরণ",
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

async def _discover_active_gemini_models(client: httpx.AsyncClient, api_key: str, force_refresh: bool = False) -> List[str]:
    key_hash = hashlib.sha256(api_key.encode()).hexdigest()[:16]
    cached = _DISCOVERED_MODEL_CACHE.get(key_hash)
    if not force_refresh and cached and (time.time() - cached["ts"] < _CACHE_TTL_SECONDS):
        return cached["models"]

    discovered: List[str] = []
    excluded_tokens = ("embedding", "imagen", "veo", "aqa", "tts", "robotics", "computer-use", "deep-research", "bisect")
    try:
        r = await client.get(
            f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key}",
            headers={"x-goog-api-key": api_key},
            timeout=10.0,
        )
        if r.status_code == 200:
            for m in r.json().get("models", []):
                methods = m.get("supportedGenerationMethods", [])
                raw_name = m.get("name", "").replace("models/", "").strip()
                if "generateContent" in methods and raw_name.startswith("gemini"):
                    if not any(bad in raw_name.lower() for bad in excluded_tokens):
                        discovered.append(raw_name)
    except Exception:
        pass

    discovered = sorted(list(set(discovered)), key=_rank_gemini_model, reverse=True)

    # Always append resilient modern fallbacks in case model listing is restricted
    fallbacks = [
        "gemini-3.8-flash",
        "gemini-3.5-flash",
        "gemini-3-flash-preview",
        "gemini-2.5-flash",
        "gemini-flash-latest",
        "gemini-pro-latest",
    ]
    for fb in fallbacks:
        if fb not in discovered:
            discovered.append(fb)

    _DISCOVERED_MODEL_CACHE[key_hash] = {"ts": time.time(), "models": discovered}
    return discovered

async def _call_gemini_self_healing(api_key: str, sys_prompt: str, contents: list) -> Dict[str, Any]:
    raw_keys = [k.strip().strip('"').strip("'") for k in (api_key or "").split(",") if k.strip()]
    for env_name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        ev = os.getenv(env_name, "").strip()
        if ev and ev not in raw_keys:
            raw_keys.append(ev)

    if not raw_keys:
        return {"ok": False, "error": "ভল্টে কোনো Gemini API Key যুক্ত নেই। জোন ৮ থেকে তোমার API Key সংরক্ষণ করো।"}

    last_err = "Gemini সংযোগ ব্যর্থ"
    async with httpx.AsyncClient(timeout=25.0) as client:
        for idx, k in enumerate(raw_keys):
            models = await _discover_active_gemini_models(client, k)
            endpoints = (
                ["aiplatform", "generativelanguage"]
                if k.startswith("AQ.")
                else ["generativelanguage", "aiplatform"]
            )
            for ep in endpoints:
                for m in models:
                    for use_json_mode in ([True, False] if ep == "generativelanguage" else [False]):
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
                                gen_cfg: Dict[str, Any] = {"temperature": 0.55}
                                if use_json_mode:
                                    gen_cfg["responseMimeType"] = "application/json"
                                payload = {
                                    "systemInstruction": {"parts": [{"text": sys_prompt}]},
                                    "contents": contents,
                                    "generationConfig": gen_cfg,
                                }
                                res = await client.post(url, headers={"x-goog-api-key": k}, json=payload)

                            data = res.json()
                            if res.status_code == 200 and data.get("candidates"):
                                raw = data["candidates"][0]["content"]["parts"][0]["text"]
                                return {"ok": True, "provider": f"gemini:{m} (key#{idx+1})", "raw": raw}

                            msg = data.get("error", {}).get("message", f"HTTP {res.status_code}")
                            last_err = msg

                            # If project API disabled on Vertex AI endpoint, switch endpoint immediately
                            if "has not been used in project" in msg or "is disabled" in msg:
                                break
                            # If model retired/not found, move immediately to next discovered model
                            if "no longer available" in msg or "not found" in msg or res.status_code == 404:
                                break
                        except Exception as e:
                            last_err = str(e)
                            break
    return {"ok": False, "error": last_err}

async def _call_openai(api_key: str, sys_prompt: str, user_text: str) -> Optional[Dict[str, Any]]:
    k = (api_key or os.getenv("OPENAI_API_KEY", "")).strip()
    if not k:
        return None
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            for m in ["gpt-4.1-mini", "gpt-4o-mini"]:
                res = await client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {k}", "Content-Type": "application/json"},
                    json={
                        "model": m,
                        "messages": [
                            {"role": "system", "content": sys_prompt},
                            {"role": "user", "content": user_text},
                        ],
                        "temperature": 0.55,
                    },
                )
                if res.status_code == 200:
                    raw = res.json()["choices"][0]["message"]["content"]
                    return {"ok": True, "provider": f"openai:{m}", "raw": raw}
    except Exception:
        return None
    return None

async def _call_claude(api_key: str, sys_prompt: str, user_text: str) -> Optional[Dict[str, Any]]:
    k = (api_key or os.getenv("ANTHROPIC_API_KEY", "")).strip()
    if not k:
        return None
    try:
        async with httpx.AsyncClient(timeout=22.0) as client:
            for m in ["claude-sonnet-4-5", "claude-3-5-sonnet-latest"]:
                res = await client.post(
                    "https://api.anthropic.com/v1/messages",
                    headers={
                        "x-api-key": k,
                        "anthropic-version": "2023-06-01",
                        "content-type": "application/json",
                    },
                    json={
                        "model": m,
                        "max_tokens": 2500,
                        "system": sys_prompt,
                        "messages": [{"role": "user", "content": user_text}],
                    },
                )
                if res.status_code == 200:
                    raw = res.json()["content"][0]["text"]
                    return {"ok": True, "provider": f"anthropic:{m}", "raw": raw}
    except Exception:
        return None
    return None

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

    # Immediately capture explicit memory instructions in SQLite ledger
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
            "reply": f"⚠️ অনুমোদন প্রয়োজন: '{text}' কাজটি কার্যকর করার আগে তোমার চূড়ান্ত অনুমতি দরকার। Approvals প্যানেল থেকে অনুমোদন দাও।",
            "agent": agent,
            "engine": "policy-gate",
            "verification_state": "PENDING_APPROVAL",
            "approval": approval,
            "plan": routing["plan_steps"],
            "code": "",
        }

    g_key = (gemini_key or vault_get_secret("gemini_key")).strip()
    o_key = (openai_key or vault_get_secret("openai_key")).strip()
    c_key = (claude_key or vault_get_secret("claude_key")).strip()

    relevant_mems = search_memories(text[:25], limit=6)
    mem_text = "\n".join([f"- [{m['type']} | conf:{m['confidence']}] {m['content']}" for m in relevant_mems]) or "কোনো প্রাসঙ্গিক মেমোরি নেই।"
    ctx_json = json.dumps(context_data or {}, ensure_ascii=False)

    sys_prompt = f"""তুমি SOWA NEURAL MATRIX V3.0 — খন্দকার রিসাল আহমেদের ব্যক্তিগত, প্রমাণ-নির্ভর (Evidence-First) AI অপারেটিং সিস্টেম।
বর্তমান সক্রিয় এজেন্ট: {AGENT_ROSTER[agent]}।
সংরক্ষিত যাচাইকৃত মেমোরি:
{mem_text}
ডিভাইস ও সেন্সর টেলিমেট্রি: {ctx_json}

বাধ্যতামূলক নিয়ম:
১. সর্বদা বিশুদ্ধ বাংলা ফন্টে উত্তর দেবে (কখনো Banglish ব্যবহার করবে না)।
২. কখনোই কাল্পনিক তথ্য, ভুয়া লাইভ লোকেশন, বা ভুয়া সাফল্য দাবি করবে না। তথ্য না থাকলে স্পষ্টভাবে 'তথ্য অনুপস্থিত (UNAVAILABLE)' বলবে।
৩. যাচাইকৃত তথ্য (VERIFIED) এবং অনুমান/বিশ্লেষণ (INFERENCE) আলাদাভাবে উল্লেখ করবে।
৪. অবশ্যই কেবল নিচের JSON ফরম্যাটে উত্তর দেবে:
{{
  "reply": "স্পষ্ট, প্রমাণ-নির্ভর বাংলা উত্তর",
  "fact_type": "VERIFIED | INFERENCE | PARTIAL",
  "save_memory": "স্থায়ীভাবে মনে রাখার মতো নতুন তথ্য থাকলে লেখো, নাহলে ফাঁকা",
  "memory_category": "knowledge | preference | project",
  "code": "ওয়েবসাইট বা কোড চাইলে সম্পূর্ণ কোড এখানে দাও, নাহলে ফাঁকা"
}}"""

    provider_res = None
    if agent == "architect" and c_key:
        provider_res = await _call_claude(c_key, sys_prompt, text)
    if not provider_res and agent == "business" and o_key:
        provider_res = await _call_openai(o_key, sys_prompt, text)

    if not provider_res:
        contents = []
        for h in (history or [])[-8:]:
            role = "user" if h.get("role") == "user" else "model"
            contents.append({"role": role, "parts": [{"text": h.get("text", "")}]})
        contents.append({"role": "user", "parts": [{"text": text}]})
        provider_res = await _call_gemini_self_healing(g_key, sys_prompt, contents)

    # Cross-provider automatic failover if primary provider fails
    if (not provider_res or not provider_res.get("ok")) and o_key:
        provider_res = await _call_openai(o_key, sys_prompt, text)
    if (not provider_res or not provider_res.get("ok")) and c_key:
        provider_res = await _call_claude(c_key, sys_prompt, text)

    # Autonomous Local Memory Synthesizer if all cloud APIs are unreachable
    if not provider_res or not provider_res.get("ok"):
        err_detail = provider_res.get("error") if provider_res else "Cloud API সংযোগ অনুপস্থিত"
        store_memory("error_recovery", f"Fallback triggered on task {task_id}: {err_detail}", "brain_router", 0.95)
        all_recent = search_memories("", limit=5)
        mem_lines = "\n".join([f"• {m['content']}" for m in all_recent])
        prefix = "✅ তথ্যটি স্থায়ী মেমোরিতে সংরক্ষিত হয়েছে।\n\n" if explicit_saved else ""
        return {
            "task_id": task_id,
            "reply": (
                f"{prefix}লোকাল অটোনোমাস মোড সক্রিয় (Cloud ত্রুটি: {err_detail})।\n"
                f"সংরক্ষিত মেমোরি রেকর্ড:\n{mem_lines or 'কোনো পূর্ববর্তী মেমোরি নেই।'}\n\n"
                "💡 জোন ৮ (সিকিউরিটি ভল্ট)-এ Google AI Studio-এর 'AIza...' কী যুক্ত করলে ক্লাউড এআই স্বয়ংক্রিয়ভাবে চালু হবে।"
            ),
            "agent": "memory",
            "engine": "local-autonomous-engine",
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
        "verification_state": v_state,
        "fact_type": parsed.get("fact_type", "INFERENCE"),
        "plan": routing["plan_steps"],
        "code": parsed.get("code", ""),
        "timestamp": finished_at,
    }
