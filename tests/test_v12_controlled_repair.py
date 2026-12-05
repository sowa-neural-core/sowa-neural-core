from fastapi.testclient import TestClient
from backend.main import app

client = TestClient(app)

def test_v12_system_status_and_providers_command():
    res = client.post("/api/command", json={"text": "SOWA, show system status and list connected AI providers."})
    assert res.status_code == 200
    data = res.json()
    assert data["intent"] == "SYSTEM_STATUS"
    reply = data["reply"]
    assert "Google Gemini" in reply
    assert "OpenAI" in reply
    assert "Anthropic Claude" in reply
    assert "SOWA Local Bangla Core" in reply
    assert data.get("code") is None

def test_v12_nl_feature_builder_sandbox_and_approval_gate():
    res = client.post("/api/command", json={"text": "SOWA, build this feature: Prescription Summary Helper"})
    assert res.status_code == 200
    data = res.json()
    assert data["intent"] == "BUILD_FEATURE"
    assert data["verification_state"] == "PENDING_APPROVAL"
    mid = data.get("sandbox_module_id")
    assert mid is not None

    apr = client.post(f"/api/v11/research/approve/{mid}")
    assert apr.status_code == 200
    assert apr.json()["status"] == "APPROVED"

    rb = client.post(f"/api/v11/research/rollback/{mid}")
    assert rb.status_code == 200
    assert rb.json()["status"] == "ROLLED_BACK"

def test_v12_all_20_rooms_functional():
    for room_id in range(1, 21):
        r = client.get(f"/api/v11/rooms/{room_id}")
        assert r.status_code == 200
        body = r.json()
        assert body["id"] == room_id
        assert body["status"] == "IMPLEMENTED & VERIFIED"

def test_v12_zero_fabrication_and_no_secret_leak():
    bike = client.get("/api/bike/status")
    assert bike.status_code == 200
    assert bike.json()["verification_state"] in ("UNAVAILABLE", "VERIFIED", "IMPLEMENTED & VERIFIED")

    geo = client.get("/api/v11/geospatial/status")
    assert geo.status_code == 200
    assert geo.json()["base_reference"]["mode"] == "STATIC REFERENCE"

    biz = client.get("/api/v11/business/overview")
    assert biz.status_code == 200
    assert "actual_revenue_bdt" in biz.json()
    assert "projected_monthly_revenue_bdt" in biz.json()

    tel = client.get("/api/brain/telemetry?probe=false")
    assert tel.status_code == 200
    assert "AIzaSy" not in tel.text
    assert "sk-ant-" not in tel.text

def test_v12_laptop_iphone_favicon_and_12_reports():
    assert client.get("/laptop/").status_code == 200
    iph = client.get("/iphone/")
    assert iph.status_code == 200
    assert "toggleLowBw" in iph.text
    assert client.get("/favicon.ico").status_code == 200
    assert client.get("/static/default_avatar.svg").status_code == 200

    mc = client.get("/api/v11/master-completion")
    assert mc.status_code == 200
    assert len(mc.json()["reports"]) == 12
