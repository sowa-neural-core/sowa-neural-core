import os
from typing import Any, Dict, List
from fastapi import APIRouter
from backend.core.database import get_db
from backend.core.memory_vault import vault_get_secret
from backend.core.trust_engine import utc_now_iso

router = APIRouter(prefix="/api/v6/self-audit", tags=["Autonomous Module Discovery & Self-Improvement"])

@router.get("/inspect")
def inspect_system_architecture():
    expected_files = [
        "backend/core/brain_router.py",
        "backend/core/memory_vault.py",
        "backend/core/policy_engine.py",
        "backend/core/trust_engine.py",
        "backend/core/capabilities_v5.py",
        "backend/modules/cyber_forensics.py",
        "backend/modules/bike_guard.py",
        "backend/modules/creative_business.py",
        "backend/modules/automation_ops.py",
        "backend/modules/business_intel.py",
        "backend/modules/feature_lab.py",
        "backend/modules/system_telemetry.py",
        "backend/modules/research_engine.py",
        "backend/modules/website_studio.py",
        "backend/modules/architecture_security.py",
        "backend/modules/creative_studios.py",
        "backend/modules/product_factory.py",
    ]
    missing = [p for p in expected_files if not os.path.exists(p)]
    present = [p for p in expected_files if os.path.exists(p)]

    broken_integrations: List[Dict[str, str]] = []
    if not vault_get_secret("gemini_key"):
        broken_integrations.append({"integration": "Google Gemini API", "status": "REQUIRES EXTERNAL API", "fix": "Save API key in Vault"})
    if not vault_get_secret("openai_key"):
        broken_integrations.append({"integration": "OpenAI ChatGPT Adapter", "status": "REQUIRES EXTERNAL API", "fix": "Optional fallback key"})
    if not vault_get_secret("claude_key"):
        broken_integrations.append({"integration": "Anthropic Claude Adapter", "status": "REQUIRES EXTERNAL API", "fix": "Optional coding key"})

    with get_db() as db:
        bike_events = db.execute("SELECT COUNT(*) as c FROM bike_events").fetchone()["c"]
        if bike_events == 0:
            broken_integrations.append({"integration": "Bike Guard Tracker (MiLi MiTag Duo)", "status": "REQUIRES HARDWARE", "fix": "Connect iPhone Shortcut webhook"})

    improvements = [
        {"id": "IMP-01", "title": "Enable Periodic Background Research Scheduler", "priority": "MEDIUM", "requires_approval": False},
        {"id": "IMP-02", "title": "Configure Master Security PIN in Vault", "priority": "HIGH", "requires_approval": True},
        {"id": "IMP-03", "title": "Connect Authorized Meta/YouTube OAuth Tokens", "priority": "LOW", "requires_approval": True},
    ]

    return {
        "verification_state": "VERIFIED",
        "scanned_at": utc_now_iso(),
        "modules_present_count": len(present),
        "missing_modules": missing,
        "external_dependencies": broken_integrations,
        "improvement_opportunities": improvements,
    }
