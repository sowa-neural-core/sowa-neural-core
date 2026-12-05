import json
import uuid
from typing import Dict, Any
import httpx
from fastapi import APIRouter
from pydantic import BaseModel
from backend.core.database import get_db
from backend.core.trust_engine import utc_now_iso, compute_sha256_bytes

router = APIRouter(prefix="/api/ops", tags=["Automation, Digital Twin & Recovery"])

DEFAULT_MODULES = [
    ("mod_a", "A", "Personal AI Assistant", "3.0.0"),
    ("mod_b", "B", "Neural Brain & Model Hub", "3.0.0"),
    ("mod_c", "C", "Memory & Knowledge Hub", "3.0.0"),
    ("mod_d", "D", "Cyber Defence Centre", "3.0.0"),
    ("mod_e", "E", "Threat Intelligence Centre", "3.0.0"),
    ("mod_f", "F", "Digital Forensics Lab", "3.0.0"),
    ("mod_g", "G", "Bike Guard Sentinel", "3.0.0"),
    ("mod_h", "H", "Creative Intelligence Studio", "3.0.0"),
    ("mod_i", "I", "Business Intelligence Lab", "3.0.0"),
    ("mod_j", "J", "Browser Intelligence", "3.0.0"),
    ("mod_k", "K", "Automation Centre (n8n)", "3.0.0"),
    ("mod_l", "L", "File & Document Studio", "3.0.0"),
    ("mod_m", "M", "Offline Intelligence", "3.0.0"),
    ("mod_n", "N", "System Health & Admin", "3.0.0"),
    ("mod_o", "O", "Update & Module Registry", "3.0.0"),
]

def seed_module_registry():
    now = utc_now_iso()
    with get_db() as db:
        for mid, code, name, ver in DEFAULT_MODULES:
            db.execute(
                "INSERT OR IGNORE INTO module_registry VALUES (?, ?, ?, ?, 1, 'HEALTHY', ?)",
                (mid, code, name, ver, now),
            )

class AutomationTrigger(BaseModel):
    name: str
    trigger_type: str = "MANUAL"
    webhook_url: str = ""
    payload: Dict[str, Any] = {}

@router.post("/automation/run")
async def run_n8n_or_local_automation(item: AutomationTrigger):
    aid = f"aut_{uuid.uuid4().hex[:10]}"
    now = utc_now_iso()
    status = "EXECUTED_LOCAL"
    receipt = {"triggered_at": now, "target": "local"}

    if item.webhook_url:
        blocked = ("127.0.0.1", "localhost", "169.254.", "10.", "192.168.")
        if any(b in item.webhook_url for b in blocked):
            status = "BLOCKED_SSRF_POLICY"
            receipt = {"error": "Internal/Private network webhook blocked by SSRF policy"}
        elif item.webhook_url.startswith("https://"):
            try:
                async with httpx.AsyncClient(timeout=10.0) as client:
                    r = await client.post(item.webhook_url, json={"source": "SOWA_V3", "task": item.name, "data": item.payload})
                    status = f"WEBHOOK_HTTP_{r.status_code}"
                    receipt = {"http_status": r.status_code, "triggered_at": now}
            except Exception as e:
                status = "WEBHOOK_FAILED"
                receipt = {"error": str(e)}

    with get_db() as db:
        db.execute(
            "INSERT INTO automations VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (aid, item.name, item.trigger_type, item.webhook_url, json.dumps(item.payload), status, json.dumps(receipt), now),
        )
    return {"automation_id": aid, "status": status, "receipt": receipt}

@router.get("/digital-twin")
def get_system_digital_twin():
    seed_module_registry()
    with get_db() as db:
        mods = [dict(r) for r in db.execute("SELECT * FROM module_registry ORDER BY code_letter ASC").fetchall()]
        mem_count = db.execute("SELECT COUNT(*) as c FROM memories").fetchone()["c"]
        task_count = db.execute("SELECT COUNT(*) as c FROM task_ledger").fetchone()["c"]
        pending_aprs = db.execute("SELECT COUNT(*) as c FROM approvals WHERE decision = 'PENDING_APPROVAL'").fetchone()["c"]
    return {
        "verification_state": "VERIFIED",
        "timestamp": utc_now_iso(),
        "modules": mods,
        "metrics": {
            "total_modules": len(mods),
            "active_modules": sum(1 for m in mods if m["enabled"] == 1),
            "memory_records": mem_count,
            "task_ledger_entries": task_count,
            "pending_approvals": pending_aprs,
        },
    }

@router.post("/modules/{module_id}/toggle")
def toggle_module_state(module_id: str, enabled: bool):
    with get_db() as db:
        db.execute(
            "UPDATE module_registry SET enabled = ?, health_status = ?, last_checked = ? WHERE module_id = ?",
            (1 if enabled else 0, "HEALTHY" if enabled else "DISABLED_BY_USER", utc_now_iso(), module_id),
        )
    return {"module_id": module_id, "enabled": enabled, "verification_state": "VERIFIED"}

@router.get("/backup/export")
def export_disaster_recovery_snapshot():
    with get_db() as db:
        snapshot = {
            "exported_at": utc_now_iso(),
            "memories": [dict(r) for r in db.execute("SELECT * FROM memories").fetchall()],
            "task_ledger": [dict(r) for r in db.execute("SELECT * FROM task_ledger").fetchall()],
            "cyber_assets": [dict(r) for r in db.execute("SELECT * FROM cyber_assets").fetchall()],
            "evidence_chain": [dict(r) for r in db.execute("SELECT * FROM evidence_chain").fetchall()],
        }
    raw_bytes = json.dumps(snapshot, ensure_ascii=False, indent=2).encode("utf-8")
    return {
        "verification_state": "VERIFIED",
        "sha256_checksum": compute_sha256_bytes(raw_bytes),
        "size_bytes": len(raw_bytes),
        "snapshot": snapshot,
    }
