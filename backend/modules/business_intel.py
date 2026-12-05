import re
import time
import uuid
import json
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse
import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from backend.core.database import get_db
from backend.core.memory_vault import store_memory
from backend.core.policy_engine import create_approval_request
from backend.core.trust_engine import utc_now_iso, build_event_envelope
from backend.core.brain_router import orchestrate_command

router = APIRouter(prefix="/api/business", tags=["Business Intelligence & Digital Business Centre"])

class WebsiteAuditIn(BaseModel):
    url: str

class BusinessResearchIn(BaseModel):
    topic: str
    research_type: str = "market_and_opportunity"
    target_market: str = "Bangladesh & Global Freelance"

class MetaPlanIn(BaseModel):
    page_or_brand: str
    objective: str
    budget_bdt: float = 0.0
    audience_notes: str = ""
    publish_or_spend_requested: bool = False

class YouTubeStrategyIn(BaseModel):
    niche_or_channel: str
    goal: str = "Growth & SEO"

class BusinessAssetIn(BaseModel):
    asset_type: str
    brand_name: str
    details: str

@router.post("/website-audit")
async def audit_public_website(req: WebsiteAuditIn):
    raw_url = req.url.strip()
    if not raw_url.startswith(("http://", "https://")):
        raw_url = "https://" + raw_url
    parsed = urlparse(raw_url)
    host = (parsed.hostname or "").lower()
    if not host or any(b in host for b in ("localhost", "127.0.0.1", "0.0.0.0", "169.254.", "192.168.", "10.")):
        raise HTTPException(status_code=400, detail="নিরাপত্তা নীতিমালা: অভ্যন্তরীণ বা লোকাল নেটওয়ার্ক URL অডিট অনুমোদিত নয়।")

    t0 = time.perf_counter()
    try:
        async with httpx.AsyncClient(
            timeout=12.0,
            follow_redirects=True,
            headers={"User-Agent": "SOWA-Neural-Matrix-Auditor/5.0 (Public-Page-Inspector)"},
        ) as client:
            res = await client.get(raw_url)
            elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
            html = res.text[:250000]
    except Exception as e:
        return {
            "verification_state": "UNAVAILABLE",
            "url": raw_url,
            "error": f"ওয়েবসাইটটি অ্যাক্সেস করা সম্ভব হয়নি: {str(e)}",
            "limitations": "সাইটটি অফলাইন, ফায়ারওয়াল দ্বারা সুরক্ষিত অথবা পাবলিক অ্যাক্সেস সীমাবদ্ধ।",
        }

    title_m = re.search(r"<title[^>]*>(.*?)</title>", html, re.IGNORECASE | re.DOTALL)
    title = re.sub(r"\s+", " ", title_m.group(1)).strip() if title_m else ""

    desc_m = re.search(r'<meta[^>]+name=["\']description["\'][^>]+content=["\'](.*?)["\']', html, re.IGNORECASE | re.DOTALL)
    if not desc_m:
        desc_m = re.search(r'<meta[^>]+content=["\'](.*?)["\'][^>]+name=["\']description["\']', html, re.IGNORECASE | re.DOTALL)
    meta_desc = re.sub(r"\s+", " ", desc_m.group(1)).strip() if desc_m else ""

    h1_list = [re.sub(r"<[^>]+>", "", h).strip() for h in re.findall(r"<h1[^>]*>(.*?)</h1>", html, re.IGNORECASE | re.DOTALL)][:5]
    h2_count = len(re.findall(r"<h2[^>]*>", html, re.IGNORECASE))
    img_tags = re.findall(r"<img\b[^>]*>", html, re.IGNORECASE)
    imgs_with_alt = sum(1 for tag in img_tags if re.search(r'\balt=["\'][^"\']+["\']', tag, re.IGNORECASE))
    links_count = len(re.findall(r"<a\b[^>]*href=", html, re.IGNORECASE))
    has_viewport = bool(re.search(r'name=["\']viewport["\']', html, re.IGNORECASE))
    has_og = bool(re.search(r'property=["\']og:', html, re.IGNORECASE))
    is_https = str(res.url).startswith("https://")

    score = 0
    findings = []
    if is_https:
        score += 20
        findings.append("VERIFIED: HTTPS এনক্রিপশন সক্রিয় আছে।")
    else:
        findings.append("ISSUE: HTTPS সক্রিয় নেই।")

    if title:
        score += 20
        findings.append(f"VERIFIED: পেজ টাইটেল পাওয়া গেছে ({len(title)} অক্ষর)।")
    else:
        findings.append("ISSUE: <title> ট্যাগ অনুপস্থিত।")

    if meta_desc:
        score += 20
        findings.append(f"VERIFIED: Meta Description পাওয়া গেছে ({len(meta_desc)} অক্ষর)।")
    else:
        findings.append("ISSUE: SEO Meta Description অনুপস্থিত।")

    if h1_list:
        score += 15
        findings.append(f"VERIFIED: প্রধান H1 শিরোনাম পাওয়া গেছে ({len(h1_list)}টি)।")
    else:
        findings.append("ISSUE: কোনো H1 শিরোনাম পাওয়া যায়নি।")

    if has_viewport:
        score += 15
        findings.append("VERIFIED: মোবাইল রেসপন্সিভ Viewport ট্যাগ যুক্ত আছে।")

    if has_og:
        score += 10
        findings.append("VERIFIED: সোশ্যাল মিডিয়া OpenGraph ট্যাগ রয়েছে।")

    audit_id = f"aud_{uuid.uuid4().hex[:10]}"
    now = utc_now_iso()
    store_memory(
        "project",
        f"Website Audit [{raw_url}] Score={score}/100, Load={elapsed_ms}ms, Title='{title[:60]}'",
        "website_intelligence",
        confidence=0.96,
        project_id="business",
    )

    return build_event_envelope(
        event_id=audit_id,
        event_type="business.website_audit",
        source_id=str(res.url),
        observed_at=now,
        verification_state="VERIFIED",
        freshness="LIVE",
        confidence=0.96,
        source_url=str(res.url),
        payload={
            "http_status": res.status_code,
            "response_time_ms": elapsed_ms,
            "seo_ux_score": score,
            "title": title or "অনুপস্থিত",
            "meta_description": meta_desc or "অনুপস্থিত",
            "h1_headings": h1_list,
            "h2_count": h2_count,
            "total_links": links_count,
            "images_total": len(img_tags),
            "images_with_alt": imgs_with_alt,
            "https_enabled": is_https,
            "mobile_viewport": has_viewport,
            "findings": findings,
        },
        limitation_note="কেবল পাবলিকলি অ্যাক্সেসযোগ্য HTML হোমপেজ বিশ্লেষণ করা হয়েছে; প্রাইভেট ট্রাফিক বা সার্ভার লগ অন্তর্ভুক্ত নয়।",
    )

@router.post("/research")
async def run_business_research(req: BusinessResearchIn):
    prompt = (
        f"ব্যবসায়িক গবেষণা ও ডিজিটাল বিজনেস অপরচুনিটি রিপোর্ট তৈরি করো।\n"
        f"বিষয়: {req.topic}\nধরন: {req.research_type}\nটার্গেট মার্কেট: {req.target_market}\n"
        "অবশ্যই প্রতিটি পয়েন্টে: ১) বাজার চাহিদা ও প্রমাণ, ২) টার্গেট কাস্টমার, ৩) প্রয়োজনীয় দক্ষতা ও টুলস, "
        "৪) সম্ভাব্য রেভিনিউ মডেল, ৫) প্রতিযোগী ও ঝুঁকি, এবং ৬) সীমাবদ্ধতা (কোনো ভুয়া আয়ের গ্যারান্টি ছাড়া) বাংলায় উল্লেখ করো।"
    )
    res = await orchestrate_command(text=prompt, mode="business")
    opp_id = f"opp_{uuid.uuid4().hex[:10]}"
    store_memory(
        "project",
        f"Business Research ({req.topic}): {res.get('reply', '')[:220]}",
        "business_research_brain",
        confidence=0.88,
        project_id="business",
    )
    return {
        "opportunity_id": opp_id,
        "verification_state": res.get("verification_state", "PARTIAL"),
        "engine": res.get("engine"),
        "observed_at": utc_now_iso(),
        "report": res.get("reply"),
        "limitations": "AI বিশ্লেষণ ও সংরক্ষিত জ্ঞানের ওপর ভিত্তি করে প্রস্তুত; বাস্তব বিনিয়োগের আগে স্থানীয় বাজার যাচাই আবশ্যক।",
    }

@router.post("/meta-plan")
async def plan_meta_business_campaign(req: MetaPlanIn):
    if req.publish_or_spend_requested or req.budget_bdt > 0:
        apr = create_approval_request(
            task_id=f"meta_{uuid.uuid4().hex[:8]}",
            action_type="spend",
            action_summary=f"Meta Ads বাজেট/পাবলিশ অনুমোদন ({req.page_or_brand}): {req.budget_bdt} BDT",
            risk_level="HIGH",
            scope="Meta Business Studio",
            payload=req.model_dump(),
        )
        return {
            "verification_state": "PENDING_APPROVAL",
            "approval": apr,
            "message": "তোমার স্পষ্ট অনুমোদন ছাড়া কোনো বিজ্ঞাপন পাবলিশ বা টাকা খরচ করা হবে না।",
        }

    prompt = (
        f"Meta/Facebook Business ও বিজ্ঞাপন পরিকল্পনা তৈরি করো।\n"
        f"পেজ/ব্র্যান্ড: {req.page_or_brand}\nউদ্দেশ্য: {req.objective}\nঅডিয়েন্স নোট: {req.audience_notes}\n"
        "অন্তর্ভুক্ত করো: ১) ক্যাম্পেইন স্ট্রাকচার, ২) ২টি বাংলা অ্যাড কপি, ৩) A/B টেস্ট পরিকল্পনা, এবং ৪) ফানেল কৌশল।"
    )
    res = await orchestrate_command(text=prompt, mode="business")
    return {
        "verification_state": res.get("verification_state", "PARTIAL"),
        "spend_authorized": False,
        "plan": res.get("reply"),
        "limitation_note": "প্রাইভেট Meta Ads Manager ডেটা যুক্ত নেই; এটি পাবলিক মার্কেটিং কাঠামো ও কপি পরিকল্পনা।",
    }

@router.post("/youtube-strategy")
async def generate_youtube_intelligence(req: YouTubeStrategyIn):
    prompt = (
        f"YouTube Intelligence ও কনটেন্ট কৌশল তৈরি করো।\n"
        f"চ্যানেল/নিশ: {req.niche_or_channel}\nলক্ষ্য: {req.goal}\n"
        "অন্তর্ভুক্ত করো: ১) ৫টি SEO-সমৃদ্ধ বাংলা ভিডিও টাইটেল, ২) ডেসক্রিপশন টেমপ্লেট, ৩) থাম্বনেইল ধারণা, এবং ৪) ৭ দিনের কনটেন্ট ক্যালেন্ডার।"
    )
    res = await orchestrate_command(text=prompt, mode="creative")
    return {
        "verification_state": res.get("verification_state", "PARTIAL"),
        "strategy": res.get("reply"),
        "limitation_note": "প্রাইভেট YouTube Studio অ্যানালিটিক্স অ্যাক্সেস দাবি করা হয়নি; এটি পাবলিক SEO ও কনটেন্ট পরিকল্পনা।",
    }

@router.post("/create-asset")
async def create_business_studio_asset(req: BusinessAssetIn):
    prompt = (
        f"Business Creation Studio থেকে নিচের ব্যবসায়িক অ্যাসেটটি তৈরি করো:\n"
        f"ধরন: {req.asset_type}\nব্র্যান্ড: {req.brand_name}\nবিবরণ: {req.details}\n"
        "যদি ওয়েবসাইট বা ল্যান্ডিং পেজ হয় তবে 'code' ফিল্ডে সম্পূর্ণ HTML/CSS কোড দাও, আর 'reply' ফিল্ডে বাংলায় বিস্তারিত উপস্থাপন করো।"
    )
    res = await orchestrate_command(text=prompt, mode="architect")
    return {
        "verification_state": res.get("verification_state", "PARTIAL"),
        "asset_type": req.asset_type,
        "content": res.get("reply"),
        "code": res.get("code", ""),
    }
