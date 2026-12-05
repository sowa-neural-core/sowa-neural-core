from fastapi.testclient import TestClient
from backend.main import app

client = TestClient(app)

def test_v6_autonomous_research_and_scheduler():
    r = client.post("/api/v6/research/discover", json={"topic": "fastapi", "category": "Web Tech"})
    assert r.status_code == 200
    assert r.json()["count"] >= 1

    sc = client.get("/api/v6/research/schedules")
    assert sc.status_code == 200
    assert len(sc.json()["schedules"]) == 3

def test_v6_self_audit_and_website_studio():
    aud = client.get("/api/v6/self-audit/inspect")
    assert aud.status_code == 200
    assert aud.json()["missing_modules"] == []

    web = client.post("/api/v6/websites/build", json={"business_name": "Kanya Kothon"})
    assert web.status_code == 200
    sid = web.json()["site_id"]

    z = client.get(f"/api/v6/websites/{sid}/export-zip")
    assert z.status_code == 200
    assert len(z.headers["X-SHA256-Checksum"]) == 64

    rep = client.post("/api/v6/websites/diagnose-and-repair", json={
        "target": "test.html",
        "raw_html": "<html><head></head><body><img src='a.png'></body></html>"
    })
    assert rep.status_code == 200
    assert rep.json()["verification_state"] == "PENDING_APPROVAL"
    assert rep.json()["after_score"] > rep.json()["before_score"]

def test_v6_architecture_security_creative_and_office_docs():
    arch = client.post("/api/v6/arch-sec/architecture/generate", json={"system_name": "SOWA Cloud"})
    assert arch.status_code == 200
    assert "graph TD" in arch.json()["mermaid_diagram"]

    brand = client.post("/api/v6/creative/brand-factory", json={"brand_name": "Risal Tech"})
    assert brand.status_code == 200
    assert "<svg" in brand.json()["logo_svg"]

    for fmt in ("docx", "xlsx", "pptx"):
        doc = client.post("/api/v6/products/office-export", json={"title": "V6 Report", "content": "Line 1\nLine 2", "format": fmt})
        assert doc.status_code == 200
        assert doc.content[:2] == b"PK"

    acc = client.get("/api/v6/acceptance-report")
    assert acc.status_code == 200
    assert len(acc.json()["acceptance_matrix"]) >= 20
