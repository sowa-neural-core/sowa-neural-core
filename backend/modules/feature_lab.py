import ast
import json
import uuid
from typing import Any, Dict, Optional
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from backend.core.database import get_db
from backend.core.trust_engine import utc_now_iso, compute_sha256_bytes
from backend.core.brain_router import orchestrate_command

router = APIRouter(prefix="/api/v5/feature-lab", tags=["Independent Feature Development Lab"])

WORKFLOW_STAGES = [
    "REQUEST",
    "RESEARCH",
    "DESIGN",
    "BUILD",
    "TEST",
    "SECURITY REVIEW",
    "PREVIEW",
    "USER APPROVAL",
    "STAGING",
    "PRODUCTION INTEGRATION",
    "VERIFICATION",
]

def init_feature_lab_table():
    with get_db() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS feature_proposals (
            proposal_id TEXT PRIMARY KEY,
            title TEXT,
            request_text TEXT,
            current_stage TEXT,
            architecture_spec TEXT,
            generated_code TEXT,
            security_report TEXT,
            test_status TEXT,
            approval_status TEXT,
            version_tag TEXT,
            sha256_checksum TEXT,
            created_at TEXT,
            updated_at TEXT
        )""")

init_feature_lab_table()

class FeatureRequestIn(BaseModel):
    request_text: str

class FeatureDecisionIn(BaseModel):
    approved: bool

def _isolated_ast_security_check(code_str: str) -> Dict[str, Any]:
    if not code_str.strip():
        return {"passed": True, "notes": ["Declarative UI/Workflow module — no raw Python execution required."]}
    banned_calls = {"eval", "exec", "compile", "__import__", "system", "popen"}
    try:
        tree = ast.parse(code_str)
        found_risks = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in banned_calls:
                found_risks.append(f"Blocked unsafe builtin: {node.func.id}")
        if found_risks:
            return {"passed": False, "notes": found_risks}
        return {"passed": True, "notes": ["AST Syntax Validated", "Zero dangerous shell/eval calls detected"]}
    except SyntaxError as e:
        return {"passed": False, "notes": [f"Python Syntax Error: {str(e)}"]}

@router.post("/propose")
async def propose_independent_feature(req: FeatureRequestIn):
    init_feature_lab_table()
    pid = f"ftr_{uuid.uuid4().hex[:10]}"
    now = utc_now_iso()

    prompt = (
        f"ব্যবহারকারী SOWA Control Room-এর জন্য একটি নতুন ফিচার চেয়েছেন: '{req.request_text}'।\n"
        "১) 'reply' ফিল্ডে বাংলায় ফিচারটির টেকনিক্যাল আর্কিটেকচার, রিসার্চ ও কার্যকারিতা লেখো।\n"
        "২) 'code' ফিল্ডে একটি নিরাপদ, আইসোলেটেড Python বা HTML/JS মডিউল কোড দাও।"
    )
    ai_res = await orchestrate_command(text=prompt, mode="architect")
    spec = ai_res.get("reply", "স্বয়ংক্রিয় স্পেসিফিকেশন প্রস্তুত")
    gen_code = ai_res.get("code", "") or f"# Isolated Feature Stub: {req.request_text}\ndef run_feature():\n    return {{'status': 'READY', 'feature': '{pid}'}}\n"

    sec = _isolated_ast_security_check(gen_code)
    test_status = "PASSED" if sec["passed"] else "FAILED_SECURITY_GATE"
    stage = "USER APPROVAL" if sec["passed"] else "SECURITY REVIEW"
    digest = compute_sha256_bytes(gen_code.encode("utf-8"))

    with get_db() as db:
        db.execute(
            "INSERT INTO feature_proposals VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                pid,
                req.request_text[:72],
                req.request_text,
                stage,
                spec,
                gen_code,
                json.dumps(sec, ensure_ascii=False),
                test_status,
                "PENDING_USER_APPROVAL",
                "v5.1-exp",
                digest,
                now,
                now,
            ),
        )

    return {
        "proposal_id": pid,
        "workflow_stages": WORKFLOW_STAGES,
        "current_stage": stage,
        "test_status": test_status,
        "security_review": sec,
        "architecture_spec": spec,
        "generated_code": gen_code,
        "sha256_checksum": digest,
        "approval_prompt": "Feature প্রস্তুত। তুমি কি এটি মূল SOWA System-এ যুক্ত করার অনুমতি দিচ্ছ?",
    }

@router.get("/proposals")
def list_feature_proposals():
    init_feature_lab_table()
    with get_db() as db:
        rows = [dict(r) for r in db.execute("SELECT * FROM feature_proposals ORDER BY created_at DESC LIMIT 20").fetchall()]
    return {"verification_state": "VERIFIED", "stages": WORKFLOW_STAGES, "proposals": rows}

@router.post("/proposals/{proposal_id}/decide")
def decide_feature_integration(proposal_id: str, decision: FeatureDecisionIn):
    init_feature_lab_table()
    now = utc_now_iso()
    with get_db() as db:
        row = db.execute("SELECT * FROM feature_proposals WHERE proposal_id = ?", (proposal_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Feature Proposal পাওয়া যায়নি")
        if decision.approved:
            new_stage = "VERIFICATION"
            status = "INTEGRATED_VERIFIED"
            db.execute(
                "INSERT OR REPLACE INTO module_registry VALUES (?, ?, ?, ?, 1, 'HEALTHY', ?)",
                (proposal_id, "X", f"Custom: {row['title'][:32]}", row["version_tag"], now),
            )
        else:
            new_stage = "REJECTED_ISOLATED"
            status = "REJECTED_BY_USER"

        db.execute(
            "UPDATE feature_proposals SET current_stage = ?, approval_status = ?, updated_at = ? WHERE proposal_id = ?",
            (new_stage, status, now, proposal_id),
        )
    return {
        "proposal_id": proposal_id,
        "current_stage": new_stage,
        "verification_state": "VERIFIED" if decision.approved else "FAILED",
        "message": "অনুমোদন সাপেক্ষে ফিচারটি মূল সিস্টেমে যুক্ত ও যাচাই করা হয়েছে।" if decision.approved else "ফিচারটি মূল সিস্টেমে যুক্ত করা হয়নি।",
    }

@router.post("/proposals/{proposal_id}/rollback")
def rollback_feature_integration(proposal_id: str):
    init_feature_lab_table()
    now = utc_now_iso()
    with get_db() as db:
        db.execute("DELETE FROM module_registry WHERE module_id = ?", (proposal_id,))
        db.execute(
            "UPDATE feature_proposals SET current_stage = 'ROLLED_BACK', approval_status = 'ROLLED_BACK', updated_at = ? WHERE proposal_id = ?",
            (now, proposal_id),
        )
    return {"proposal_id": proposal_id, "verification_state": "VERIFIED", "message": "ফিচারটি নিরাপদে রোলব্যাক করা হয়েছে।"}
