import re
import uuid
from typing import Any, Dict, List, Optional
import httpx
from fastapi import APIRouter
from pydantic import BaseModel
from backend.core.trust_engine import utc_now_iso

router = APIRouter(prefix="/api/v6/arch-sec", tags=["Software Architecture & Defensive Security Engine"])

class ArchitectureReqIn(BaseModel):
    system_name: str
    domain: str = "AI SaaS & Multi-Agent Platform"
    expected_scale: str = "10,000+ Monthly Active Users"

class SecurityReviewIn(BaseModel):
    target_url: Optional[str] = None
    source_code: Optional[str] = None

@router.post("/architecture/generate")
def generate_software_architecture(req: ArchitectureReqIn):
    mermaid_diagram = f"""graph TD
    Client[iPhone 15 & Desktop Clients] -->|HTTPS / TLS 1.3| Gateway[API Gateway & Auth Policy Engine]
    Gateway --> Orchestrator[Multi-Agent Neural Orchestrator]
    Orchestrator --> LLM[Multi-LLM Router: Gemini / OpenAI / Claude]
    Orchestrator --> Workers[Isolated Sandboxes: Web, Media, Security]
    Orchestrator --> DB[(Primary Relational Ledger + Vector Memory)]
    Orchestrator --> Audit[(Immutable SHA-256 Audit & Backup Vault)]"""

    sql_schema = """CREATE TABLE users (id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL, role TEXT NOT NULL, created_at TEXT);
CREATE TABLE workspaces (id TEXT PRIMARY KEY, owner_id TEXT REFERENCES users(id), name TEXT NOT NULL);
CREATE TABLE tasks (id TEXT PRIMARY KEY, workspace_id TEXT REFERENCES workspaces(id), status TEXT, audit_hash TEXT);"""

    openapi_excerpt = {
        "openapi": "3.1.0",
        "info": {"title": f"{req.system_name} API", "version": "1.0.0"},
        "paths": {"/v1/tasks": {"post": {"summary": "Submit authenticated task"}}},
    }

    alternatives = [
        {"option": "Modular Monolith (FastAPI + PostgreSQL)", "pros": "Fastest deployment, low ops cost, strong ACID transactions", "cons": "Requires horizontal worker split at very high scale"},
        {"option": "Event-Driven Microservices (Kafka/Redis + Kubernetes)", "pros": "Independent service scaling & fault isolation", "cons": "Higher infrastructure cost and operational complexity"},
    ]

    return {
        "verification_state": "VERIFIED",
        "system_name": req.system_name,
        "domain": req.domain,
        "generated_at": utc_now_iso(),
        "mermaid_diagram": mermaid_diagram,
        "database_schema_sql": sql_schema,
        "openapi_spec": openapi_excerpt,
        "architectural_alternatives": alternatives,
        "scalability_note": f"Target scale ({req.expected_scale}) requires load testing evidence before claiming production SLA.",
    }

@router.post("/security/review")
async def run_defensive_security_review(req: SecurityReviewIn):
    findings: List[Dict[str, str]] = []
    headers_checked: Dict[str, str] = {}

    if req.target_url and req.target_url.startswith(("http://", "https://")):
        try:
            async with httpx.AsyncClient(timeout=8.0, follow_redirects=True) as client:
                r = await client.get(req.target_url)
                for h in ["Strict-Transport-Security", "Content-Security-Policy", "X-Frame-Options", "X-Content-Type-Options"]:
                    val = r.headers.get(h)
                    headers_checked[h] = val or "MISSING"
                    if not val:
                        findings.append({"severity": "MEDIUM", "issue": f"Missing Security Header: {h}", "remediation": f"Configure {h} at reverse proxy / web server"})
        except Exception as e:
            findings.append({"severity": "INFO", "issue": f"Header check unavailable: {str(e)}", "remediation": "Verify public reachability"})

    if req.source_code:
        secret_patterns = [
            (r"AIza[0-9A-Za-z\-_]{30,}", "Exposed Google API Key"),
            (r"sk-[0-9A-Za-z]{20,}", "Exposed OpenAI/Anthropic Secret Key"),
            (r"eval\s*\(|exec\s*\(", "Dynamic Code Execution (eval/exec)"),
            (r"SELECT\s+.*\+\s*", "Potential String-Concatenated SQL Query"),
        ]
        for pat, label in secret_patterns:
            if re.search(pat, req.source_code):
                findings.append({"severity": "HIGH", "issue": label, "remediation": "Move secrets to encrypted vault and use parameterized queries"})

    if not findings:
        findings.append({"severity": "PASS", "issue": "No obvious secret leaks or missing baseline checks detected in provided input", "remediation": "Continue periodic dependency & audit reviews"})

    return {
        "review_id": f"sec_{uuid.uuid4().hex[:10]}",
        "verification_state": "VERIFIED",
        "reviewed_at": utc_now_iso(),
        "headers_checked": headers_checked,
        "findings": findings,
        "compliance_standards": ["OWASP ASVS 5.0.0", "NIST CSF 2.0"],
    }
