import math
import uuid
from datetime import datetime, timezone
from typing import Optional
from fastapi import APIRouter
from pydantic import BaseModel
from backend.core.database import get_db
from backend.core.memory_vault import vault_set_secret, vault_get_secret
from backend.core.trust_engine import utc_now_iso, build_event_envelope

router = APIRouter(prefix="/api/bike", tags=["Bike Guard Hardware Sentinel"])

class BikeTelemetryIn(BaseModel):
    tracker_id: str = "MiLi-MiTag-Duo-01"
    source_type: str = "APPLE_FINDMY_SHORTCUT_BRIDGE"
    event_type: str = "PARKED_CHECKIN"
    lat: float
    lng: float
    accuracy_m: Optional[float] = None
    speed_kmh: Optional[float] = 0.0
    battery_pct: Optional[int] = None
    observed_at: Optional[str] = None
    details: str = ""

class GeofenceConfig(BaseModel):
    center_lat: float
    center_lng: float
    radius_meters: float = 80.0
    label: str = "Elenga Home Parking"

def _haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))

@router.post("/geofence")
def set_geofence(cfg: GeofenceConfig):
    vault_set_secret("bike_geofence", cfg.model_dump_json())
    return {"verification_state": "VERIFIED", "geofence": cfg.model_dump(), "updated_at": utc_now_iso()}

@router.post("/webhook")
def ingest_bike_event(data: BikeTelemetryIn):
    now = utc_now_iso()
    ev_id = f"bik_{uuid.uuid4().hex[:12]}"
    obs = data.observed_at or now

    geofence_state = "UNKNOWN"
    distance_m = None
    gf_raw = vault_get_secret("bike_geofence", "")
    if gf_raw:
        gf = GeofenceConfig.model_validate_json(gf_raw)
        distance_m = round(_haversine_m(gf.center_lat, gf.center_lng, data.lat, data.lng), 1)
        geofence_state = "INSIDE" if distance_m <= gf.radius_meters else "EXITED"

    with get_db() as db:
        db.execute(
            "INSERT INTO bike_events VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                ev_id,
                data.tracker_id,
                data.source_type,
                data.event_type,
                data.lat,
                data.lng,
                data.accuracy_m,
                data.speed_kmh,
                data.battery_pct,
                obs,
                now,
                f"{data.details} | Geofence: {geofence_state}",
            ),
        )

    is_ble_tag = "FINDMY" in data.source_type.upper() or "MITAG" in data.tracker_id.upper()
    limitation = (
        "MiLi MiTag Duo একটি Apple Find My ব্লুটুথ ট্যাগ; এতে SIM বা পাবলিক API নেই। অবস্থানটি সর্বশেষ iPhone Shortcut/Find My চেক-ইন থেকে নেওয়া।"
        if is_ble_tag
        else None
    )

    return build_event_envelope(
        event_id=ev_id,
        event_type=f"bike.{data.event_type.lower()}",
        source_id=f"{data.tracker_id} ({data.source_type})",
        observed_at=obs,
        verification_state="VERIFIED",
        freshness="RECENT" if is_ble_tag else "LIVE",
        confidence=0.95 if data.accuracy_m and data.accuracy_m < 30 else 0.78,
        payload={
            "lat": data.lat,
            "lng": data.lng,
            "accuracy_m": data.accuracy_m,
            "speed_kmh": data.speed_kmh,
            "battery_pct": data.battery_pct,
            "geofence_state": geofence_state,
            "distance_from_home_m": distance_m,
        },
        evidence_refs=[ev_id],
        limitation_note=limitation,
    )

@router.get("/status")
def get_bike_status():
    with get_db() as db:
        rows = [dict(r) for r in db.execute("SELECT * FROM bike_events ORDER BY ingested_at DESC LIMIT 15").fetchall()]
    if not rows:
        return {
            "verification_state": "UNAVAILABLE",
            "freshness": "UNKNOWN",
            "latest": None,
            "events": [],
            "limitation_note": "এখনো কোনো বাস্তব ট্র্যাকার বা iPhone Shortcut চেক-ইন পাওয়া যায়নি (কোনো কাল্পনিক লোকেশন দেখানো হচ্ছে না)।",
        }
    latest = rows[0]
    try:
        age_sec = (datetime.now(timezone.utc) - datetime.fromisoformat(latest["ingested_at"])).total_seconds()
    except Exception:
        age_sec = 99999
    freshness = "LIVE" if age_sec < 120 else ("RECENT" if age_sec < 1800 else "STALE")
    return {
        "verification_state": "VERIFIED",
        "freshness": freshness,
        "age_seconds": round(age_sec),
        "latest": latest,
        "events": rows,
    }
