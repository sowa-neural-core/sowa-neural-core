import sqlite3
from contextlib import contextmanager
from backend.core.config import DB_PATH

def init_v3_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    c.execute("CREATE TABLE IF NOT EXISTS secrets_vault (k TEXT PRIMARY KEY, v TEXT, updated_at TEXT)")

    c.execute('''CREATE TABLE IF NOT EXISTS memories (
        memory_id TEXT PRIMARY KEY,
        type TEXT NOT NULL,
        content TEXT NOT NULL,
        source TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        confidence REAL DEFAULT 0.85,
        sensitivity TEXT DEFAULT 'normal',
        retention_policy TEXT DEFAULT 'permanent',
        project_id TEXT DEFAULT 'default',
        user_approval INTEGER DEFAULT 1,
        conflict_flag INTEGER DEFAULT 0
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS task_ledger (
        task_id TEXT PRIMARY KEY,
        intent TEXT,
        plan_json TEXT,
        agent TEXT,
        provider_used TEXT,
        status TEXT,
        verification_state TEXT,
        evidence_json TEXT,
        started_at TEXT,
        finished_at TEXT
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS approvals (
        approval_id TEXT PRIMARY KEY,
        task_id TEXT,
        action_type TEXT,
        action_summary TEXT,
        risk_level TEXT,
        scope TEXT,
        payload_json TEXT,
        decision TEXT DEFAULT 'PENDING_APPROVAL',
        decided_at TEXT
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS evidence_chain (
        evidence_id TEXT PRIMARY KEY,
        asset_id TEXT,
        source TEXT,
        sha256_hash TEXT,
        observed_at TEXT,
        ingested_at TEXT,
        timezone TEXT,
        custody_note TEXT,
        metadata_json TEXT
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS cyber_assets (
        asset_id TEXT PRIMARY KEY,
        name TEXT,
        asset_type TEXT,
        owner TEXT,
        scope TEXT,
        authorized_confirmed INTEGER DEFAULT 1,
        tls_ok INTEGER DEFAULT 1,
        mfa_ok INTEGER DEFAULT 1,
        backup_ok INTEGER DEFAULT 1,
        last_seen TEXT
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS bike_events (
        event_id TEXT PRIMARY KEY,
        tracker_id TEXT,
        source_type TEXT,
        event_type TEXT,
        lat REAL,
        lng REAL,
        accuracy_m REAL,
        speed_kmh REAL,
        battery_pct INTEGER,
        observed_at TEXT,
        ingested_at TEXT,
        details TEXT
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS health_logs (
        id TEXT PRIMARY KEY,
        heart_rate INTEGER,
        systolic INTEGER,
        diastolic INTEGER,
        source TEXT,
        recorded_at TEXT
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS automations (
        id TEXT PRIMARY KEY,
        name TEXT,
        trigger_type TEXT,
        webhook_url TEXT,
        payload TEXT,
        status TEXT,
        receipt_json TEXT,
        created_at TEXT
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS module_registry (
        module_id TEXT PRIMARY KEY,
        code_letter TEXT,
        name TEXT,
        version TEXT,
        enabled INTEGER DEFAULT 1,
        health_status TEXT DEFAULT 'HEALTHY',
        last_checked TEXT
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS project_files (
        file_id TEXT PRIMARY KEY,
        filename TEXT,
        file_path TEXT,
        mime_type TEXT,
        size_bytes INTEGER,
        sha256_checksum TEXT,
        created_at TEXT
    )''')

    conn.commit()
    conn.close()

@contextmanager
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()
