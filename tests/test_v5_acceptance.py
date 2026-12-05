from fastapi.testclient import TestClient
from backend.main import app

client = TestClient(app)

def test_v5_200_capabilities_and_20_rooms():
    r = client.get("/api/v5/capabilities")
    assert r.status_code == 200
    data = r.json()
    assert data["total"] == 200
    assert len(data["rooms"]) == 20
    assert len(data["divisions"]) == 8

def test_v5_real_hardware_and_radar_truth():
    hw = client.get("/api/v5/telemetry/hardware")
    assert hw.status_code == 200
    assert hw.json()["verification_state"] == "VERIFIED"

    rad = client.get("/api/v5/telemetry/radar-and-globe")
    assert rad.status_code == 200
    assert rad.json()["verification_state"] in ("VERIFIED", "UNAVAILABLE")

def test_v5_feature_lab_11_stage_approval_workflow():
    prop = client.post("/api/v5/feature-lab/propose", json={
        "request_text": "Create an isolated ROI calculator module"
    })
    assert prop.status_code == 200
    pdata = prop.json()
    assert len(pdata["workflow_stages"]) == 11
    assert pdata["current_stage"] == "USER APPROVAL"
    pid = pdata["proposal_id"]

    dec = client.post(f"/api/v5/feature-lab/proposals/{pid}/decide", json={"approved": True})
    assert dec.status_code == 200
    assert dec.json()["current_stage"] == "VERIFICATION"

    rb = client.post(f"/api/v5/feature-lab/proposals/{pid}/rollback")
    assert rb.status_code == 200

def test_v5_verified_pdf_and_zip_report_export():
    pdf_res = client.post("/api/v5/reports/export", json={
        "title": "SOWA V5 Executive Report",
        "content": "Verified business and security findings.",
        "format": "pdf"
    })
    assert pdf_res.status_code == 200
    assert pdf_res.content.startswith(b"%PDF-1.4")
    assert len(pdf_res.headers["X-SHA256-Checksum"]) == 64

    zip_res = client.post("/api/v5/reports/export", json={
        "title": "SOWA V5 Archive",
        "content": "Archive bundle",
        "format": "zip"
    })
    assert zip_res.status_code == 200
    assert len(zip_res.headers["X-SHA256-Checksum"]) == 64
