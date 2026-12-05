import hashlib
import uuid
from typing import Any, Dict, List, Optional
from backend.core.database import get_db
from backend.core.trust_engine import utc_now_iso

VALID_MEMORY_TYPES = {
    "working",
    "preference",
    "project",
    "knowledge",
    "task_history",
    "error_recovery",
}

def vault_set_secret(key: str, value: str):
    with get_db() as db:
        db.execute(
            "REPLACE INTO secrets_vault (k, v, updated_at) VALUES (?, ?, ?)",
            (key, value.strip(), utc_now_iso()),
        )

def vault_get_secret(key: str, default: str = "") -> str:
    with get_db() as db:
        row = db.execute("SELECT v FROM secrets_vault WHERE k = ?", (key,)).fetchone()
        return row["v"] if row else default

def verify_master_pin(pin_header: Optional[str]) -> bool:
    saved_hash = vault_get_secret("master_pin_hash", "")
    if not saved_hash:
        return True
    if not pin_header:
        return False
    check = hashlib.sha256(pin_header.strip().encode()).hexdigest()
    return check == saved_hash

def store_memory(
    mem_type: str,
    content: str,
    source: str,
    confidence: float = 0.85,
    sensitivity: str = "normal",
    project_id: str = "default",
    user_approval: bool = True,
) -> Dict[str, Any]:
    m_type = mem_type if mem_type in VALID_MEMORY_TYPES else "knowledge"
    now = utc_now_iso()
    mem_id = f"mem_{uuid.uuid4().hex[:12]}"
    conflict = 0

    with get_db() as db:
        prefix = content.strip()[:28]
        if len(prefix) >= 10:
            existing = db.execute(
                "SELECT memory_id, content FROM memories WHERE type = ? AND content LIKE ? AND content != ?",
                (m_type, f"{prefix}%", content.strip()),
            ).fetchone()
            if existing:
                conflict = 1

        db.execute(
            "INSERT INTO memories VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                mem_id,
                m_type,
                content.strip(),
                source,
                now,
                now,
                round(confidence, 2),
                sensitivity,
                "permanent",
                project_id,
                1 if user_approval else 0,
                conflict,
            ),
        )

    return {
        "memory_id": mem_id,
        "type": m_type,
        "source": source,
        "created_at": now,
        "confidence": round(confidence, 2),
        "conflict_detected": bool(conflict),
    }

def search_memories(query: str = "", limit: int = 15) -> List[Dict[str, Any]]:
    with get_db() as db:
        if query.strip():
            rows = db.execute(
                "SELECT * FROM memories WHERE content LIKE ? ORDER BY created_at DESC LIMIT ?",
                (f"%{query.strip()}%", limit),
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT * FROM memories ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]
