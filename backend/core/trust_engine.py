import os
import hashlib
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from backend.core.config import ALLOWED_VERIFICATION_STATES, ALLOWED_FRESHNESS_STATES

def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()

def compute_sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def verify_file_artifact(file_path: str) -> Dict[str, Any]:
    if not os.path.exists(file_path) or not os.path.isfile(file_path):
        return {
            "verification_state": "FAILED",
            "exists": False,
            "size_bytes": 0,
            "sha256": None,
            "checked_at": utc_now_iso(),
            "reason": "File does not exist on disk",
        }
    size = os.path.getsize(file_path)
    with open(file_path, "rb") as f:
        digest = compute_sha256_bytes(f.read())
    return {
        "verification_state": "VERIFIED" if size > 0 else "PARTIAL",
        "exists": True,
        "size_bytes": size,
        "sha256": digest,
        "checked_at": utc_now_iso(),
    }

def build_event_envelope(
    event_id: str,
    event_type: str,
    source_id: str,
    observed_at: Optional[str],
    verification_state: str,
    freshness: str,
    confidence: float,
    payload: Dict[str, Any],
    source_url: Optional[str] = None,
    evidence_refs: Optional[List[str]] = None,
    limitation_note: Optional[str] = None,
) -> Dict[str, Any]:
    v_state = verification_state if verification_state in ALLOWED_VERIFICATION_STATES else "UNAVAILABLE"
    f_state = freshness if freshness in ALLOWED_FRESHNESS_STATES else "UNKNOWN"
    now = utc_now_iso()
    return {
        "event_id": event_id,
        "event_type": event_type,
        "source_id": source_id,
        "source_url": source_url,
        "observed_at": observed_at or now,
        "ingested_at": now,
        "freshness": f_state,
        "verification_state": v_state,
        "confidence": round(max(0.0, min(1.0, confidence)), 2),
        "evidence_refs": evidence_refs or [],
        "limitation_note": limitation_note,
        "data": payload,
    }
