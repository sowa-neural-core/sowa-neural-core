import os
import uuid
from fastapi import APIRouter
from pydantic import BaseModel
from backend.core.config import ARTIFACT_DIR
from backend.core.database import get_db
from backend.core.trust_engine import verify_file_artifact, utc_now_iso

router = APIRouter(prefix="/api/studio", tags=["Creative, Business & File Studio"])

class FileBuildRequest(BaseModel):
    filename: str
    content: str
    mime_type: str = "text/plain"

class ExperimentTrackRequest(BaseModel):
    campaign_name: str
    platform: str
    hypothesis: str
    capped_budget_bdt: float
    primary_metric: str

@router.post("/files/generate")
def generate_verified_file(req: FileBuildRequest):
    safe_name = os.path.basename(req.filename).replace("..", "_")
    if not safe_name:
        safe_name = f"sowa_export_{uuid.uuid4().hex[:6]}.txt"
    os.makedirs(ARTIFACT_DIR, exist_ok=True)
    full_path = os.path.join(ARTIFACT_DIR, safe_name)

    with open(full_path, "w", encoding="utf-8") as f:
        f.write(req.content)

    check = verify_file_artifact(full_path)
    file_id = f"fil_{uuid.uuid4().hex[:10]}"
    now = utc_now_iso()

    with get_db() as db:
        db.execute(
            "INSERT INTO project_files VALUES (?, ?, ?, ?, ?, ?, ?)",
            (file_id, safe_name, full_path, req.mime_type, check["size_bytes"], check["sha256"], now),
        )

    return {
        "file_id": file_id,
        "filename": safe_name,
        "verification": check,
        "created_at": now,
    }

@router.get("/files")
def list_verified_files():
    with get_db() as db:
        rows = [dict(r) for r in db.execute("SELECT * FROM project_files ORDER BY created_at DESC LIMIT 25").fetchall()]
    return {"verification_state": "VERIFIED" if rows else "UNAVAILABLE", "files": rows}

@router.post("/business/experiment")
def log_marketing_experiment(exp: ExperimentTrackRequest):
    now = utc_now_iso()
    exp_id = f"exp_{uuid.uuid4().hex[:10]}"
    with get_db() as db:
        db.execute(
            "INSERT INTO memories VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                exp_id,
                "project",
                f"Experiment [{exp.platform}] {exp.campaign_name}: Hypothesis='{exp.hypothesis}', Cap={exp.capped_budget_bdt} BDT, Metric={exp.primary_metric}",
                "business_lab",
                now,
                now,
                0.9,
                "normal",
                "permanent",
                "marketing",
                1,
                0,
            ),
        )
    return {
        "experiment_id": exp_id,
        "verification_state": "VERIFIED",
        "spend_authorized": False,
        "note": "পরিকল্পনা সংরক্ষিত হয়েছে। তোমার অনুমোদন ছাড়া কোনো বাস্তব বিজ্ঞাপন খরচ হবে না।",
    }
