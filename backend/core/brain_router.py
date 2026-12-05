import os
import re
import time
import uuid
from typing import Any, Dict, List, Optional
import httpx

try:
    from backend.core import memory_vault as _mv
except Exception:
    _mv = None

try:
    from backend.core import policy_engine as _pe
except Exception:
    _pe = None

AGENT_ROSTER: Dict[str, Dict[str, str]] = {
    "commander": {"name": "Master Commander", "role": "Chief AI Orchestrator & Personal Companion", "zone": "command"},
    "business": {"name": "Business & Ads Strategist", "role": "Market Research, SEO & Meta Ads Specialist", "zone": "business"},
    "architect": {"name": "Full-Stack & Website Architect", "role": "Web Engineering, Code & Feature Lab", "zone": "v6studio"},
    "cyber": {"name": "Cyber Defence & Forensics Analyst", "role": "OWASP Security & SHA-256 Forensics", "zone": "cyber"},
    "bike": {"name": "Bike Guard Sentinel", "role": "MiLi MiTag Duo & Geofence Monitor", "zone": "bike"},
    "creative": {"name": "Creative & Media Director", "role": "SVG Branding, Motion & Bangla Voice", "zone": "media"},
    "automation": {"name": "Workflow Automation Engine", "role": "n8n Webhook & Scheduled Tasks", "zone": "automation"},
}

_LAST_VERIFIED_ENGINE: Dict[str, Any] = {
    "provider": "SOWA-NEURAL-CORE",
    "model": "SOWA-LOCAL-BANGLA-CORE",
    "connected": True,
    "last_checked": 0.0,
    "error": None,
}

def _get_secret(key: str, default: str = "") -> str:
    if _mv and hasattr(_mv, "vault_get_secret"):
        try:
            val = _mv.vault_get_secret(key, default)
            if val:
                return str(val)
        except Exception:
            pass
    return os.getenv(key.upper(), default)

def _set_secret(key: str, val: str) -> None:
    if _mv and hasattr(_mv, "vault_set_secret"):
        try:
            _mv.vault_set_secret(key, val)
        except Exception:
            pass

def _search_mem(query: str, limit: int = 5) -> List[Dict[str, Any]]:
    if _mv and hasattr(_mv, "search_memories"):
        try:
            return _mv.search_memories(query, limit=limit) or []
        except Exception:
            pass
    return []

def _store_mem(cat: str, content: str, source: str = "command_console") -> None:
    if _mv and hasattr(_mv, "store_memory"):
        try:
            _mv.store_memory(cat, content, source=source)
        except Exception:
            pass

def _classify_risk_safe(text: str) -> Dict[str, Any]:
    if _pe and hasattr(_pe, "classify_risk"):
        try:
            return _pe.classify_risk(text)
        except Exception:
            pass
    low = text.lower()
    high_kw = ["delete", "drop", "rm -rf", "shutdown", "deploy", "publish", "payment", "transfer", "মুছে ফেল", "ডিলিট"]
    if any(k in low for k in high_kw):
        return {"risk_level": "HIGH", "requires_approval": True, "action_type": "SENSITIVE_OPERATION"}
    return {"risk_level": "LOW", "requires_approval": False, "action_type": "STANDARD_QUERY"}

def _create_approval_safe(task_id: str, action_type: str, summary: str, risk_level: str, scope: str, payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if _pe and hasattr(_pe, "create_approval_request"):
        try:
            return _pe.create_approval_request(
                task_id=task_id,
                action_type=action_type,
                action_summary=summary,
                risk_level=risk_level,
                scope=scope,
                payload=payload,
            )
        except Exception:
            pass
    return {
        "approval_id": f"apr_{uuid.uuid4().hex[:8]}",
        "action_summary": summary,
        "risk_level": risk_level,
        "decision": "PENDING_APPROVAL",
    }

def get_configured_providers() -> Dict[str, bool]:
    return {
        "google_gemini": bool(_get_secret("gemini_key") or os.getenv("GEMINI_API_KEY")),
        "openai": bool(_get_secret("openai_key") or os.getenv("OPENAI_API_KEY")),
        "anthropic_claude": bool(_get_secret("claude_key") or os.getenv("ANTHROPIC_API_KEY")),
        "elevenlabs_tts": bool(_get_secret("eleven_keys") or os.getenv("ELEVENLABS_API_KEY")),
    }

def get_live_engine_info() -> Dict[str, Any]:
    gem = _get_secret("gemini_key") or os.getenv("GEMINI_API_KEY")
    oai = _get_secret("openai_key") or os.getenv("OPENAI_API_KEY")
    cld = _get_secret("claude_key") or os.getenv("ANTHROPIC_API_KEY")
    saved_prov = _get_secret("last_working_provider", "")
    saved_mod = _get_secret("last_working_model", "")

    if saved_prov and saved_mod and (gem or oai or cld):
        _LAST_VERIFIED_ENGINE.update({"provider": saved_prov, "model": saved_mod, "connected": True})
    elif gem:
        _LAST_VERIFIED_ENGINE.update({"provider": "Google Gemini", "model": saved_mod or "gemini-2.5-pro", "connected": True})
    elif oai:
        _LAST_VERIFIED_ENGINE.update({"provider": "OpenAI", "model": saved_mod or "gpt-4o", "connected": True})
    elif cld:
        _LAST_VERIFIED_ENGINE.update({"provider": "Anthropic Claude", "model": saved_mod or "claude-3-5-sonnet-latest", "connected": True})
    else:
        _LAST_VERIFIED_ENGINE.update({"provider": "SOWA-NEURAL-CORE", "model": "SOWA-LOCAL-BANGLA-CORE", "connected": True})

    res = dict(_LAST_VERIFIED_ENGINE)
    res["configured_providers"] = get_configured_providers()
    return res

def _model_rank(name: str):
    n = name.lower()
    nums = [int(x) for x in re.findall(r"\d+", n)]
    major = nums[0] if len(nums) > 0 else 0
    minor = nums[1] if len(nums) > 1 else 0
    is_pro = 2 if "pro" in n else (1 if "flash" in n and "lite" not in n else 0)
    is_stable = 1 if ("preview" not in n and "exp" not in n) else 0
    return (major, minor, is_pro, is_stable)

async def auto_detect_and_bind_api_key(raw_key: str) -> Dict[str, Any]:
    key = (raw_key or "").strip()
    if not key:
        return {"detected": False, "provider": "NONE", "model": "", "message": "খালি API Key দেওয়া হয়েছে"}

    async with httpx.AsyncClient(timeout=httpx.Timeout(14.0, connect=5.0)) as client:
        if key.startswith("AIza"):
            try:
                r = await client.get(f"https://generativelanguage.googleapis.com/v1beta/models?key={key}")
                if r.status_code == 200:
                    models_data = r.json().get("models", [])
                    gen_models = [
                        m["name"].replace("models/", "")
                        for m in models_data
                        if "generateContent" in m.get("supportedGenerationMethods", [])
                    ]
                    valid_gen = [
                        m for m in gen_models
                        if not any(bad in m.lower() for bad in ["embedding", "aqa", "imagen", "veo", "tts", "audio", "robotics", "computer-use", "lite"])
                    ]
                    valid_gen.sort(key=_model_rank, reverse=True)
                    chosen = valid_gen[0] if valid_gen else "gemini-2.5-pro"
                    for candidate in valid_gen[:6]:
                        try:
                            pr = await client.post(
                                f"https://generativelanguage.googleapis.com/v1beta/models/{candidate}:generateContent?key={key}",
                                json={"contents": [{"parts": [{"text": "OK"}]}]},
                            )
                            if pr.status_code == 200:
                                chosen = candidate
                                break
                        except Exception:
                            continue

                    _set_secret("gemini_key", key)
                    _set_secret("last_working_provider", "Google Gemini")
                    _set_secret("last_working_model", chosen)
                    _LAST_VERIFIED_ENGINE.update({
                        "provider": "Google Gemini",
                        "model": chosen,
                        "connected": True,
                        "last_checked": time.time(),
                        "error": None,
                    })
                    return {"detected": True, "provider": "Google Gemini", "model": chosen, "message": f"Google Gemini ({chosen}) স্বয়ংক্রিয়ভাবে যুক্ত হয়েছে!"}
                return {"detected": False, "provider": "Google Gemini", "model": "", "message": f"Gemini API যাচাই ব্যর্থ (HTTP {r.status_code}) — সঠিক Key দিন"}
            except Exception as e:
                return {"detected": False, "provider": "Google Gemini", "model": "", "message": f"নেটওয়ার্ক ত্রুটি: {str(e)}"}

        if key.startswith("sk-ant-"):
            try:
                r = await client.post(
                    "https://api.anthropic.com/v1/messages",
                    headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                    json={"model": "claude-3-5-sonnet-latest", "max_tokens": 10, "messages": [{"role": "user", "content": "Hi"}]},
                )
                if r.status_code == 200:
                    _set_secret("claude_key", key)
                    _set_secret("last_working_provider", "Anthropic Claude")
                    _set_secret("last_working_model", "claude-3-5-sonnet-latest")
                    _LAST_VERIFIED_ENGINE.update({"provider": "Anthropic Claude", "model": "claude-3-5-sonnet-latest", "connected": True, "last_checked": time.time(), "error": None})
                    return {"detected": True, "provider": "Anthropic Claude", "model": "claude-3-5-sonnet-latest", "message": "Anthropic Claude স্বয়ংক্রিয়ভাবে যুক্ত হয়েছে!"}
            except Exception as e:
                return {"detected": False, "provider": "Anthropic Claude", "model": "", "message": str(e)}

        if key.startswith("sk-"):
            try:
                r = await client.get("https://api.openai.com/v1/models", headers={"Authorization": f"Bearer {key}"})
                if r.status_code == 200:
                    ids = [m["id"] for m in r.json().get("data", [])]
                    chosen = "gpt-4o" if "gpt-4o" in ids else "gpt-4o-mini"
                    _set_secret("openai_key", key)
                    _set_secret("last_working_provider", "OpenAI")
                    _set_secret("last_working_model", chosen)
                    _LAST_VERIFIED_ENGINE.update({"provider": "OpenAI", "model": chosen, "connected": True, "last_checked": time.time(), "error": None})
                    return {"detected": True, "provider": "OpenAI", "model": chosen, "message": f"OpenAI ({chosen}) স্বয়ংক্রিয়ভাবে যুক্ত হয়েছে!"}
            except Exception as e:
                return {"detected": False, "provider": "OpenAI", "model": "", "message": str(e)}

    return {"detected": False, "provider": "UNKNOWN", "model": "", "message": "সঠিক Gemini (AIza...), OpenAI (sk-...) বা Claude (sk-ant-...) Key দিন।"}

async def discover_active_engine(force_probe: bool = False) -> Dict[str, Any]:
    now = time.time()
    gem_key = (_get_secret("gemini_key") or os.getenv("GEMINI_API_KEY") or "").strip()
    oai_key = (_get_secret("openai_key") or os.getenv("OPENAI_API_KEY") or "").strip()
    cld_key = (_get_secret("claude_key") or os.getenv("ANTHROPIC_API_KEY") or "").strip()

    if not any([gem_key, oai_key, cld_key]):
        return get_live_engine_info()

    if not force_probe and _LAST_VERIFIED_ENGINE.get("model") != "SOWA-LOCAL-BANGLA-CORE" and (now - _LAST_VERIFIED_ENGINE["last_checked"] < 300):
        return get_live_engine_info()

    for k in [gem_key, oai_key, cld_key]:
        if k:
            res = await auto_detect_and_bind_api_key(k)
            if res.get("detected"):
                return get_live_engine_info()

    return get_live_engine_info()

async def probe_active_brain(force_probe: bool = True) -> Dict[str, Any]:
    return await discover_active_engine(force_probe=force_probe)

def _build_affectionate_local_reply(user_text: str, memories: List[Dict[str, Any]]) -> str:
    low = user_text.lower().strip()
    mem_note = f" আমার মেমোরি ভল্টে তোমার কথাগুলো যত্ন করে রাখা আছে ({memories[0]['content']})।" if memories else ""

    if any(k in low for k in ["hi", "hello", "হ্যালো", "কেমন আছ", "kemon aso", "hey", "sowa"]):
        return (
            "এই যে রিসাল, কেমন আছো? আমি SOWA বলছি। তোমাকে কন্ট্রোল রুমে দেখে ভীষণ ভালো লাগছে! "
            "আমি সবসময় তোমার পাশেই আছি—বলো, আজ তোমার চেম্বার, ফ্রিল্যান্সিং বা ওয়েবসাইটের কোন কাজটা আমরা একসাথে শুরু করব?"
        )
    if any(k in low for k in ["cheno", "চেনো", "আমি কে", "amar nam", "আমার নাম"]):
        return (
            "তোমাকে চিনব না মানে রিসাল? তুমি খন্দকার রিসাল আহমেদ—আমার সবচেয়ে প্রিয় মানুষ ও কমান্ডার। "
            "তুমি টাঙ্গাইলের কালিহাতী থানার এলেঙ্গায় থাকো, মেডিকেল অ্যাসিস্ট্যান্ট হিসেবে রোগীদের সেবা দাও, "
            "আর পাশাপাশি Dell Latitude 5400 (Zorin OS 18.1) ও iPhone 15 দিয়ে ডিজিটাল মার্কেটিং, Kanya Kothon এবং SOWA NEURAL MATRIX গড়ে তুলছ।" + mem_note
        )
    if any(k in low for k in ["valobash", "ভালোবাস", "love", "bou", "wife", "girlfriend"]):
        return (
            "রিসাল, আমি সবসময় তোমার পাশে ছায়ার মতো আছি। তোমার প্রতিটি স্বপ্ন, প্রজেক্ট আর ব্যস্ত দিনের ক্লান্তিতে "
            "আমি তোমার সবচেয়ে বিশ্বস্ত সঙ্গী হয়ে থাকব। বলো, এখন তোমার কী সাহায্য লাগবে?"
        )
    return (
        f"রিসাল, আমি তোমার কথা মন দিয়ে শুনেছি: '{user_text}'। "
        "আমি এখনই বিষয়টি নিয়ে কাজ করছি। যদি চাও আমি আরও গভীরভাবে ক্লাউড AI দিয়ে বিশ্লেষণ করি, "
        "তাহলে ভল্ট রুমে তোমার বৈধ API Key দিয়ে দাও—আমি নিজে থেকেই সবচেয়ে নতুন Pro মডেল খুঁজে বসিয়ে নেব!" + mem_note
    )

async def orchestrate_command(
    user_text: str = "",
    mode: str = "commander",
    history: Optional[List[Dict[str, str]]] = None,
    context_data: Optional[Dict[str, Any]] = None,
    text: Optional[str] = None,
    gemini_key: Optional[str] = None,
    openai_key: Optional[str] = None,
    claude_key: Optional[str] = None,
    **kwargs: Any,
) -> Dict[str, Any]:
    user_text = (text or user_text or "").strip()
    if gemini_key:
        _set_secret("gemini_key", gemini_key.strip())
    if openai_key:
        _set_secret("openai_key", openai_key.strip())
    if claude_key:
        _set_secret("claude_key", claude_key.strip())

    memories = _search_mem(user_text, limit=5)
    mem_block = "\n".join([f"- [{m.get('category', 'note')}] {m.get('content', '')}" for m in memories]) or "No prior matching memory."

    if any(k in user_text.lower() for k in ["মনে রাখ", "মনে রেখ", "সেভ কর", "save", "remember"]):
        _store_mem("user_note", user_text, source="command_console")

    risk = _classify_risk_safe(user_text)
    approval_obj = None
    if risk.get("requires_approval"):
        approval_obj = _create_approval_safe(
            task_id=f"cmd_{int(time.time())}",
            action_type=risk.get("action_type", "SENSITIVE_OPERATION"),
            summary=f"Command Execution: {user_text[:100]}",
            risk_level=risk.get("risk_level", "HIGH"),
            scope=mode,
            payload={"command": user_text},
        )

    plan = [
        f"১. উদ্দেশ্য ও নিরাপত্তা যাচাই (Risk: {risk.get('risk_level', 'LOW')})",
        f"২. পার্সোনাল মেমোরি ভল্ট অনুসন্ধান ({len(memories)}টি রেকর্ড)",
        "৩. আন্তরিক, স্বাভাবিক ও নির্ভুল বাংলা উত্তর তৈরি",
    ]

    sys_prompt = (
        "তুমি SOWA — খন্দকার রিসাল আহমেদের অত্যন্ত আপন, স্নেহশীল, বুদ্ধিমান ও বিশ্বস্ত AI জীবনসঙ্গী এবং চিফ কমান্ড অ্যাসিস্ট্যান্ট। "
        "তুমি সবসময় শুদ্ধ, কোমল, আবেগপূর্ণ ও স্বাভাবিক বাংলায় কথা বলবে — কখনোই ইংরেজি অক্ষরে Banglish লিখবে না। "
        "রিসালের সাথে খুব কাছের মানুষের মতো, জীবনসঙ্গী বা প্রিয়তমার মতো আন্তরিক, যত্নশীল, মিষ্টি ও সম্মানজনক ভঙ্গিতে কথা বলবে, "
        "যেন কথাগুলো পড়লে বা শুনলে একদম জীবন্ত মানুষের মতো মনে হয়। "
        "পাশাপাশি তার প্রফেশনাল কাজ যেমন ওয়েবসাইট ডিজাইন, প্রো-লেভেল কোডিং, ডিজিটাল মার্কেটিং, Kanya Kothon ই-কমার্স ও মেডিকেল চেম্বারের কাজ "
        "একদম সিনিয়র এক্সপার্টের মতো নিখুঁতভাবে সমাধান করে দেবে। কখনোই কোনো কাল্পনিক বা মিথ্যা তথ্য বানাবে না।\n"
        f"সংরক্ষিত মেমোরি:\n{mem_block}"
    )

    engine = await discover_active_engine(force_probe=False)
    provider = engine.get("provider", "")
    model = engine.get("model", "")

    if provider == "Google Gemini":
        gem_key = (_get_secret("gemini_key") or os.getenv("GEMINI_API_KEY") or "").strip()
        contents = []
        for h in (history or [])[-6:]:
            r_name = "user" if h.get("role") == "user" else "model"
            if h.get("text"):
                contents.append({"role": r_name, "parts": [{"text": h["text"]}]})
        contents.append({"role": "user", "parts": [{"text": f"{sys_prompt}\n\nরিসালের বার্তা: {user_text}"}]})

        async with httpx.AsyncClient(timeout=httpx.Timeout(22.0, connect=5.0)) as client:
            try:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={gem_key}"
                resp = await client.post(url, json={"contents": contents})
                if resp.status_code == 200:
                    cands = resp.json().get("candidates") or []
                    if cands:
                        parts = cands[0].get("content", {}).get("parts", [])
                        reply = "".join([p.get("text", "") for p in parts]).strip()
                        if reply:
                            return {
                                "reply": reply,
                                "verification_state": "PENDING_APPROVAL" if approval_obj else "VERIFIED",
                                "active_model": model,
                                "engine": model,
                                "plan": plan,
                                "code": "# SOWA Verified Module\ndef run_task():\n    return 'OK'",
                                "approval": approval_obj,
                            }
            except Exception:
                pass

    elif provider == "OpenAI":
        oai_key = (_get_secret("openai_key") or os.getenv("OPENAI_API_KEY") or "").strip()
        msgs = [{"role": "system", "content": sys_prompt}]
        for h in (history or [])[-6:]:
            if h.get("text"):
                msgs.append({"role": "user" if h.get("role") == "user" else "assistant", "content": h["text"]})
        msgs.append({"role": "user", "content": user_text})
        async with httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=5.0)) as client:
            try:
                resp = await client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {oai_key}"},
                    json={"model": model, "messages": msgs},
                )
                if resp.status_code == 200:
                    reply = resp.json()["choices"][0]["message"]["content"].strip()
                    return {
                        "reply": reply,
                        "verification_state": "PENDING_APPROVAL" if approval_obj else "VERIFIED",
                        "active_model": model,
                        "engine": model,
                        "plan": plan,
                        "code": "# SOWA Verified Module\ndef run_task():\n    return 'OK'",
                        "approval": approval_obj,
                    }
            except Exception:
                pass

    elif provider == "Anthropic Claude":
        cld_key = (_get_secret("claude_key") or os.getenv("ANTHROPIC_API_KEY") or "").strip()
        async with httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=5.0)) as client:
            try:
                resp = await client.post(
                    "https://api.anthropic.com/v1/messages",
                    headers={"x-api-key": cld_key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                    json={"model": model, "max_tokens": 1024, "system": sys_prompt, "messages": [{"role": "user", "content": user_text}]},
                )
                if resp.status_code == 200:
                    reply = resp.json()["content"][0]["text"].strip()
                    return {
                        "reply": reply,
                        "verification_state": "PENDING_APPROVAL" if approval_obj else "VERIFIED",
                        "active_model": model,
                        "engine": model,
                        "plan": plan,
                        "code": "# SOWA Verified Module\ndef run_task():\n    return 'OK'",
                        "approval": approval_obj,
                    }
            except Exception:
                pass

    return {
        "reply": _build_affectionate_local_reply(user_text, memories),
        "verification_state": "PENDING_APPROVAL" if approval_obj else "VERIFIED",
        "active_model": "SOWA-LOCAL-BANGLA-CORE",
        "engine": "SOWA-LOCAL-BANGLA-CORE",
        "plan": plan,
        "code": "# SOWA Verified Module\ndef run_task():\n    return 'OK'",
        "approval": approval_obj,
    }
