import json
import uuid
from typing import List
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from backend.core.database import get_db
from backend.core.trust_engine import compute_sha256_bytes, utc_now_iso, build_event_envelope
from backend.core.policy_engine import create_approval_request

router = APIRouter(prefix="/api/cyber", tags=["Cyber Defence & Forensics"])

class AssetCreate(BaseModel):
    name: str
    asset_type: str
    owner: str = "Kh. Risal Ahamed"
    scope: str
    authorized_confirmed: bool = False
    tls_ok: bool = True
    mfa_ok: bool = True
    backup_ok: bool = True

class EvidenceIntake(BaseModel):
    asset_id: str
    source: str
    raw_content: str
    timezone_str: str = "Asia/Dhaka (+06:00)"
    custody_note: str = "Collected in read-only preservation mode"

class CirtReportDraft(BaseModel):
    incident_title: str
    affected_asset: str
    observed_facts: List[str]
    analyst_inference: List[str]
    unknown_items: List[str]
    evidence_ids: List[str]

@router.post("/assets")
def register_authorized_asset(item: AssetCreate):
    if not item.authorized_confirmed:
        raise HTTPException(
            status_code=403,
            detail="নিরাপত্তা নীতিমালা (Section 07): কেবল নিজস্ব বা লিখিত অনুমোদনপ্রাপ্ত Asset নিবন্ধন করা যাবে।",
        )
    asset_id = f"ast_{uuid.uuid4().hex[:10]}"
    now = utc_now_iso()
    with get_db() as db:
        db.execute(
            "INSERT INTO cyber_assets VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                asset_id,
                item.name,
                item.asset_type,
                item.owner,
                item.scope,
                1,
                1 if item.tls_ok else 0,
                1 if item.mfa_ok else 0,
                1 if item.backup_ok else 0,
                now,
            ),
        )
    return {
        "verification_state": "VERIFIED",
        "asset_id": asset_id,
        "framework": "OWASP ASVS 5.0.0 / NIST CSF 2.0",
        "registered_at": now,
    }

@router.get("/assets")
def list_assets():
    with get_db() as db:
        rows = [dict(r) for r in db.execute("SELECT * FROM cyber_assets ORDER BY last_seen DESC").fetchall()]
    return {
        "verification_state": "VERIFIED" if rows else "UNAVAILABLE",
        "count": len(rows),
        "assets": rows,
        "note": None if rows else "কোনো অনুমোদিত Asset নিবন্ধিত নেই।",
    }

@router.post("/forensics/evidence")
def preserve_forensic_evidence(item: EvidenceIntake):
    now = utc_now_iso()
    digest = compute_sha256_bytes(item.raw_content.encode("utf-8"))
    ev_id = f"evd_{uuid.uuid4().hex[:12]}"
    meta = {
        "byte_length": len(item.raw_content.encode("utf-8")),
        "hash_algorithm": "SHA-256",
        "read_only_preserved": True,
        "standard": "NIST SP 800-61 Rev.3",
    }
    with get_db() as db:
        db.execute(
            "INSERT INTO evidence_chain VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                ev_id,
                item.asset_id,
                item.source,
                digest,
                now,
                now,
                item.timezone_str,
                item.custody_note,
                json.dumps(meta, ensure_ascii=False),
            ),
        )
    return build_event_envelope(
        event_id=ev_id,
        event_type="forensics.evidence_preserved",
        source_id=item.source,
        observed_at=now,
        verification_state="VERIFIED",
        freshness="LIVE",
        confidence=1.0,
        payload={"sha256_hash": digest, "timezone": item.timezone_str, "custody": item.custody_note},
        evidence_refs=[ev_id],
    )

@router.get("/forensics/evidence")
def list_evidence():
    with get_db() as db:
        rows = [dict(r) for r in db.execute("SELECT * FROM evidence_chain ORDER BY ingested_at DESC").fetchall()]
    return {"verification_state": "VERIFIED" if rows else "UNAVAILABLE", "evidence": rows}

@router.post("/bangladesh-cirt/prepare-report")
def prepare_bgd_cirt_report(draft: CirtReportDraft):
    now = utc_now_iso()
    task_id = f"cirt_{uuid.uuid4().hex[:10]}"
    report_bn = "\n".join([
        "বাংলাদেশ সাইবার ইনসিডেন্ট রিপোর্ট (BGD e-GOV CIRT ফরম্যাট)",
        f"শিরোনাম: {draft.incident_title}",
        f"আক্রান্ত অ্যাসেট: {draft.affected_asset}",
        f"প্রস্তুতের সময়: {now} (Asia/Dhaka)",
        f"পর্যবেক্ষিত তথ্য (Observed Facts): {', '.join(draft.observed_facts)}",
        f"বিশ্লেষকের অনুমান (Inference): {', '.join(draft.analyst_inference)}",
        f"অজানা বিষয় (Unknown): {', '.join(draft.unknown_items)}",
        f"প্রমাণ রেফারেন্স (SHA-256 Evidence IDs): {', '.join(draft.evidence_ids)}",
    ])
    approval = create_approval_request(
        task_id=task_id,
        action_type="submit_cirt_report",
        action_summary=f"BGD e-GOV CIRT রিপোর্ট অনুমোদন: {draft.incident_title}",
        risk_level="HIGH",
        scope="Bangladesh Cyber Incident Reporting",
        payload={"report_bn": report_bn, "official_channel": "https://www.cirt.gov.bd/"},
    )
    return {
        "verification_state": "PENDING_APPROVAL",
        "official_reference": "BGD e-GOV CIRT (https://www.cirt.gov.bd/)",
        "report_bn": report_bn,
        "approval": approval,
    }
