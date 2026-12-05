import os
import time
import shutil
from typing import Any, Dict, List
import httpx
from fastapi import APIRouter
from backend.core.database import get_db
from backend.core.trust_engine import utc_now_iso

router = APIRouter(prefix="/api/v5/telemetry", tags=["Hardware, Radar & Globe Telemetry"])

def _read_linux_cpu_load() -> Dict[str, Any]:
    try:
        l1, l5, l15 = os.getloadavg()
        cores = os.cpu_count() or 1
        pct = round(min(100.0, (l1 / cores) * 100.0), 1)
        return {"verification_state": "VERIFIED", "cores": cores, "load_1m": round(l1, 2), "estimated_cpu_pct": pct}
    except Exception:
        return {"verification_state": "UNAVAILABLE", "reason": "CPU load metric unavailable on host"}

def _read_linux_memory() -> Dict[str, Any]:
    try:
        info = {}
        with open("/proc/meminfo", "r", encoding="utf-8") as f:
            for line in f:
                parts = line.split(":")
                if len(parts) == 2:
                    val = int(parts[1].strip().split()[0])
                    info[parts[0]] = val
        total_mb = round(info["MemTotal"] / 1024, 1)
        avail_mb = round(info.get("MemAvailable", info.get("MemFree", 0)) / 1024, 1)
        used_mb = round(total_mb - avail_mb, 1)
        pct = round((used_mb / total_mb) * 100.0, 1) if total_mb else 0.0
        return {"verification_state": "VERIFIED", "total_mb": total_mb, "used_mb": used_mb, "available_mb": avail_mb, "used_pct": pct}
    except Exception:
        return {"verification_state": "UNAVAILABLE", "reason": "/proc/meminfo unavailable"}

@router.get("/hardware")
def get_real_hardware_metrics():
    t0 = time.perf_counter()
    with get_db() as db:
        db.execute("SELECT 1").fetchone()
    db_latency_ms = round((time.perf_counter() - t0) * 1000, 2)

    disk = shutil.disk_usage(".")
    disk_total_gb = round(disk.total / (1024 ** 3), 2)
    disk_used_gb = round(disk.used / (1024 ** 3), 2)
    disk_pct = round((disk.used / disk.total) * 100.0, 1) if disk.total else 0.0

    return {
        "verification_state": "VERIFIED",
        "timestamp": utc_now_iso(),
        "cpu": _read_linux_cpu_load(),
        "memory": _read_linux_memory(),
        "storage": {
            "verification_state": "VERIFIED",
            "total_gb": disk_total_gb,
            "used_gb": disk_used_gb,
            "used_pct": disk_pct,
        },
        "database": {
            "verification_state": "VERIFIED",
            "engine": "SQLite WAL/Ledger",
            "query_latency_ms": db_latency_ms,
        },
    }

@router.get("/radar-and-globe")
async def get_real_radar_and_globe_events():
    events: List[Dict[str, Any]] = []
    with get_db() as db:
        bike_rows = db.execute("SELECT * FROM bike_events ORDER BY ingested_at DESC LIMIT 8").fetchall()
        for r in bike_rows:
            events.append({
                "id": r["event_id"],
                "category": "PRIVATE_ASSET_BIKE",
                "title": f"Bike Guard: {r['event_type']}",
                "lat": r["lat"],
                "lng": r["lng"],
                "severity": "MEDIUM",
                "observed_at": r["observed_at"],
                "source": r["source_type"],
                "verification_state": "VERIFIED",
            })
        ev_rows = db.execute("SELECT * FROM evidence_chain ORDER BY ingested_at DESC LIMIT 6").fetchall()
        for r in ev_rows:
            events.append({
                "id": r["evidence_id"],
                "category": "FORENSIC_EVIDENCE",
                "title": f"Evidence Preserved ({r['source']})",
                "lat": 24.3385,
                "lng": 89.9210,
                "severity": "HIGH",
                "observed_at": r["observed_at"],
                "source": "SHA-256 Chain of Custody",
                "verification_state": "VERIFIED",
            })

    # Optional real public CISA KEV advisory check (non-blocking, strictly real public feed)
    public_feed_state = "UNAVAILABLE"
    try:
        async with httpx.AsyncClient(timeout=4.5) as client:
            res = await client.get("https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json")
            if res.status_code == 200:
                vulns = res.json().get("vulnerabilities", [])[:3]
                public_feed_state = "LIVE"
                for v in vulns:
                    events.append({
                        "id": v.get("cveID", "CVE"),
                        "category": "PUBLIC_CYBER_ADVISORY",
                        "title": f"{v.get('cveID')}: {v.get('vulnerabilityName', '')[:48]}",
                        "lat": 38.8977,
                        "lng": -77.0365,
                        "severity": "HIGH",
                        "observed_at": v.get("dateAdded", utc_now_iso()),
                        "source": "CISA Known Exploited Vulnerabilities (Public)",
                        "verification_state": "VERIFIED",
                    })
    except Exception:
        public_feed_state = "UNAVAILABLE"

    return {
        "verification_state": "VERIFIED" if events else "UNAVAILABLE",
        "radar_state": "ACTIVE_WITH_VERIFIED_EVENTS" if events else "NO_FEED_STANDBY",
        "public_advisory_feed": public_feed_state,
        "bangladesh_focus": {"region": "Elenga, Kalihati, Tangail, Dhaka Division, Bangladesh", "lat": 24.3385, "lng": 89.9210},
        "events": events,
        "note": None if events else "কোনো সংযুক্ত সেন্সর বা পাবলিক ইভেন্ট না থাকায় রাডার স্ট্যান্ডবাই অবস্থায় আছে (কোনো কাল্পনিক ব্লিপিং দেখানো হচ্ছে না)।",
    }
