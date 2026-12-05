from fastapi.testclient import TestClient
from backend.main import app

client = TestClient(app)

def test_system_health_truth():
    r = client.get("/api/system/health")
    assert r.status_code == 200
    data = r.json()
    assert data["verification_state"] == "VERIFIED"
    assert data["active_modules"] == 15

def test_bike_guard_no_fake_live_location():
    r = client.get("/api/bike/status")
    assert r.status_code == 200
    body = r.json()
    assert body["verification_state"] in ("UNAVAILABLE", "VERIFIED")

def test_forensic_sha256_evidence_and_cirt_approval():
    ev = client.post("/api/cyber/forensics/evidence", json={
        "asset_id": "ast_sowa_core",
        "source": "auth_log_sample",
        "raw_content": "2026-12-05T00:10:00Z FAILED_LOGIN ip=203.0.113.45"
    })
    assert ev.status_code == 200
    ev_data = ev.json()
    assert ev_data["verification_state"] == "VERIFIED"
    assert len(ev_data["data"]["sha256_hash"]) == 64

    rep = client.post("/api/cyber/bangladesh-cirt/prepare-report", json={
        "incident_title": "Test Unauthorized Probe",
        "affected_asset": "sowa-neural-core",
        "observed_facts": ["Multiple failed logins"],
        "analyst_inference": ["Automated credential stuffing"],
        "unknown_items": ["Operator identity unknown"],
        "evidence_ids": [ev_data["event_id"]]
    })
    assert rep.status_code == 200
    assert rep.json()["verification_state"] == "PENDING_APPROVAL"

def test_file_generation_checksum_verification():
    res = client.post("/api/studio/files/generate", json={
        "filename": "acceptance_check.txt",
        "content": "SOWA V3.0 Verified Artifact"
    })
    assert res.status_code == 200
    ver = res.json()["verification"]
    assert ver["exists"] is True
    assert ver["verification_state"] == "VERIFIED"
    assert len(ver["sha256"]) == 64


def test_iphone_control_room_ui_served():
    r = client.get("/iphone/")
    assert r.status_code == 200
    assert "SOWA NEURAL MATRIX V3.0" in r.text


def test_laptop_3d_theatre_and_device_routing():
    r = client.get("/laptop/")
    assert r.status_code == 200
    assert "3D Operations Theatre" in r.text

    mob = client.get("/", headers={"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)"}, follow_redirects=False)
    assert mob.headers["location"] == "/iphone/"

    desk = client.get("/", headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64)"}, follow_redirects=False)
    assert desk.headers["location"] == "/laptop/"
