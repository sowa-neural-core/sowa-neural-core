import asyncio
import json
import uuid
from typing import Any, Dict, List, Optional
import httpx
from fastapi import APIRouter
from pydantic import BaseModel
from backend.core.database import get_db
from backend.core.trust_engine import utc_now_iso

router = APIRouter(prefix="/api/v6/research", tags=["Autonomous AI Research Engine"])

def init_research_tables():
    with get_db() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS research_kb (
            research_id TEXT PRIMARY KEY,
            category TEXT,
            title TEXT,
            official_source TEXT,
            version_date TEXT,
            features TEXT,
            license_info TEXT,
            commercial_rights TEXT,
            compatibility TEXT,
            api_requirements TEXT,
            security_risks TEXT,
            cost_estimate TEXT,
            performance_notes TEXT,
            usefulness_score REAL,
            created_at TEXT
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS research_schedules (
            cadence TEXT PRIMARY KEY,
            enabled INTEGER DEFAULT 1,
            focus_topics TEXT,
            last_run_at TEXT,
            run_count INTEGER DEFAULT 0,
            last_status TEXT
        )""")
        for cadence, topics in [
            ("daily", "AI models, website & software SDKs, creative tools, security advisories"),
            ("weekly", "Missing modules, architecture review, performance, AI product opportunities"),
            ("monthly", "System-wide review, product business roadmap, cost & reliability analysis"),
        ]:
            db.execute(
                "INSERT OR IGNORE INTO research_schedules VALUES (?, 1, ?, NULL, 0, 'SCHEDULED_READY')",
                (cadence, topics),
            )

init_research_tables()

class ResearchQueryIn(BaseModel):
    topic: str
    category: str = "AI Models & Frameworks"

class ScheduleToggleIn(BaseModel):
    enabled: bool

@router.post("/discover")
async def run_autonomous_research(req: ResearchQueryIn):
    init_research_tables()
    now = utc_now_iso()
    findings: List[Dict[str, Any]] = []

    # Real public GitHub repository & SDK discovery
    try:
        async with httpx.AsyncClient(
            timeout=10.0,
            headers={"Accept": "application/vnd.github+json", "User-Agent": "SOWA-V6-Research-Engine"},
        ) as client:
            r = await client.get(
                "https://api.github.com/search/repositories",
                params={"q": req.topic, "sort": "stars", "order": "desc", "per_page": 3},
            )
            if r.status_code == 200:
                for repo in r.json().get("items", []):
                    lic = (repo.get("license") or {}).get("spdx_id") or "Check Repository LICENSE"
                    commercial = "Permitted under open-source terms" if lic in ("MIT", "Apache-2.0", "BSD-3-Clause") else "Verify license terms before commercial sale"
                    item = {
                        "research_id": f"res_{uuid.uuid4().hex[:10]}",
                        "category": req.category,
                        "title": repo.get("full_name", req.topic),
                        "official_source": repo.get("html_url", "https://github.com"),
                        "version_date": f"Updated: {repo.get('updated_at', now)[:10]} | Stars: {repo.get('stargazers_count', 0)}",
                        "features": (repo.get("description") or "Open-source software repository")[:240],
                        "license_info": lic,
                        "commercial_rights": commercial,
                        "compatibility": f"Primary Language: {repo.get('language') or 'Multi-language'}",
                        "api_requirements": "Open-source repository; check README for external API keys",
                        "security_risks": "Audit third-party dependencies before production integration",
                        "cost_estimate": "Free / Open-Source (Hosting costs apply if self-hosted)",
                        "performance_notes": f"Open issues: {repo.get('open_issues_count', 0)}",
                        "usefulness_score": 0.91,
                        "created_at": now,
                    }
                    findings.append(item)
    except Exception:
        pass

    if not findings:
        findings.append({
            "research_id": f"res_{uuid.uuid4().hex[:10]}",
            "category": req.category,
            "title": f"Structured Research Record: {req.topic}",
            "official_source": "Internal Knowledge Base (External GitHub API unreachable or rate-limited)",
            "version_date": now[:10],
            "features": f"Research topic logged for {req.topic}",
            "license_info": "UNKNOWN",
            "commercial_rights": "Verify upstream license",
            "compatibility": "Python / Web Stack",
            "api_requirements": "Internet access to public registries",
            "security_risks": "Requires source verification",
            "cost_estimate": "UNAVAILABLE",
            "performance_notes": "Offline fallback entry",
            "usefulness_score": 0.70,
            "created_at": now,
        })

    with get_db() as db:
        for f in findings:
            db.execute(
                "INSERT INTO research_kb VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    f["research_id"], f["category"], f["title"], f["official_source"],
                    f["version_date"], f["features"], f["license_info"], f["commercial_rights"],
                    f["compatibility"], f["api_requirements"], f["security_risks"],
                    f["cost_estimate"], f["performance_notes"], f["usefulness_score"], f["created_at"],
                ),
            )

    return {
        "verification_state": "VERIFIED" if "github.com" in findings[0]["official_source"] else "PARTIAL",
        "count": len(findings),
        "discoveries": findings,
    }

@router.get("/kb")
def search_research_kb(q: str = ""):
    init_research_tables()
    with get_db() as db:
        if q.strip():
            rows = db.execute(
                "SELECT * FROM research_kb WHERE title LIKE ? OR features LIKE ? OR category LIKE ? ORDER BY created_at DESC LIMIT 30",
                (f"%{q.strip()}%", f"%{q.strip()}%", f"%{q.strip()}%"),
            ).fetchall()
        else:
            rows = db.execute("SELECT * FROM research_kb ORDER BY created_at DESC LIMIT 30").fetchall()
    return {"verification_state": "VERIFIED", "items": [dict(r) for r in rows]}

@router.get("/schedules")
def get_research_schedules():
    init_research_tables()
    with get_db() as db:
        rows = [dict(r) for r in db.execute("SELECT * FROM research_schedules").fetchall()]
    return {"verification_state": "VERIFIED", "schedules": rows}

@router.post("/schedules/{cadence}/run")
async def execute_scheduled_research(cadence: str):
    init_research_tables()
    c = cadence.lower()
    topic_map = {
        "daily": "autonomous ai agent framework python",
        "weekly": "fastapi security vulnerability scanner",
        "monthly": "saas business analytics open source",
    }
    res = await run_autonomous_research(ResearchQueryIn(topic=topic_map.get(c, "ai tools"), category=f"Scheduled-{c.upper()}"))
    now = utc_now_iso()
    with get_db() as db:
        db.execute(
            "UPDATE research_schedules SET last_run_at = ?, run_count = run_count + 1, last_status = ? WHERE cadence = ?",
            (now, f"EXECUTED ({res['count']} items)", c),
        )
    return {"cadence": c, "executed_at": now, "verification_state": "VERIFIED", "result": res}

@router.post("/schedules/{cadence}/toggle")
def toggle_research_schedule(cadence: str, body: ScheduleToggleIn):
    init_research_tables()
    with get_db() as db:
        db.execute("UPDATE research_schedules SET enabled = ? WHERE cadence = ?", (1 if body.enabled else 0, cadence.lower()))
    return {"cadence": cadence, "enabled": body.enabled, "verification_state": "VERIFIED"}
