from fastapi.testclient import TestClient
from backend.main import app

client = TestClient(app)

def test_full_system_integrity_and_zero_fabrication():
    tel = client.get("/api/brain/telemetry")
    assert tel.status_code == 200
    data = tel.json()
    assert "রিসাল" in data["proactive_briefing"]
    assert data["engine"]["model"] != "সংযোগ বিচ্ছিন্ন"

    cmd = client.post("/api/command", json={"text": "তুমি আমাকে চেনো?"})
    assert cmd.status_code == 200
    assert "রিসাল" in cmd.json()["reply"]

    bike = client.get("/api/bike/status")
    assert bike.status_code == 200
    assert bike.json()["verification_state"] in ("VERIFIED", "UNAVAILABLE")

    acc = client.get("/api/v6/acceptance-report")
    assert acc.status_code == 200
    assert len(acc.json()["acceptance_matrix"]) >= 20
