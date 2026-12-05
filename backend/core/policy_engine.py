import json
import uuid
from typing import Any, Dict, Optional
from backend.core.database import get_db
from backend.core.trust_engine import utc_now_iso

HIGH_IMPACT_ACTIONS = {
    "publish",
    "spend",
    "delete",
    "deploy",
    "submit_cirt_report",
    "modify_security",
    "external_webhook_sensitive",
}

def requires_approval(action_type: str) -> bool:
    return action_type.strip().lower() in HIGH_IMPACT_ACTIONS

def create_approval_request(
    task_id: str,
    action_type: str,
    action_summary: str,
    risk_level: str,
    scope: str,
    payload: Dict[str, Any],
) -> Dict[str, Any]:
    approval_id = f"apr_{uuid.uuid4().hex[:12]}"
    with get_db() as db:
        db.execute(
            "INSERT INTO approvals VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                approval_id,
                task_id,
                action_type,
                action_summary,
                risk_level,
                scope,
                json.dumps(payload, ensure_ascii=False),
                "PENDING_APPROVAL",
                None,
            ),
        )
    return {
        "approval_id": approval_id,
        "task_id": task_id,
        "action_type": action_type,
        "action_summary": action_summary,
        "risk_level": risk_level,
        "scope": scope,
        "verification_state": "PENDING_APPROVAL",
        "message": "এই উচ্চ-প্রভাবশালী কাজটির জন্য রিসালের স্পষ্ট অনুমোদন প্রয়োজন।",
    }

def decide_approval(approval_id: str, approved: bool) -> Optional[Dict[str, Any]]:
    decision = "VERIFIED" if approved else "FAILED"
    now = utc_now_iso()
    with get_db() as db:
        row = db.execute("SELECT * FROM approvals WHERE approval_id = ?", (approval_id,)).fetchone()
        if not row:
            return None
        db.execute(
            "UPDATE approvals SET decision = ?, decided_at = ? WHERE approval_id = ?",
            (decision, now, approval_id),
        )
        updated = dict(row)
        updated["decision"] = decision
        updated["decided_at"] = now
        return updated
