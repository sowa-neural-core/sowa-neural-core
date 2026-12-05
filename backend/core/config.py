import os

SYSTEM_VERSION = "3.0.0"
SYSTEM_NAME = "SOWA NEURAL MATRIX V3.0"
DB_PATH = os.getenv("SOWA_SQLITE_PATH", "sowa_v3_ledger.db")
DATABASE_URL = os.getenv("DATABASE_URL", "")
ARTIFACT_DIR = os.getenv("SOWA_ARTIFACT_DIR", "artifacts")

ALLOWED_VERIFICATION_STATES = {
    "VERIFIED",
    "PARTIAL",
    "FAILED",
    "PENDING_APPROVAL",
    "NOT_TESTED",
    "UNAVAILABLE",
}

ALLOWED_FRESHNESS_STATES = {
    "LIVE",
    "RECENT",
    "STALE",
    "HISTORICAL",
    "UNKNOWN",
}

PROVIDER_REGISTRY = {
    "gemini": {
        "name": "Google Gemini Cascade",
        "models": ["gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.0-flash"],
        "supports_vertex_aq": True,
    },
    "openai": {
        "name": "OpenAI ChatGPT Adapter",
        "models": ["gpt-4o-mini", "gpt-4.1-mini"],
    },
    "anthropic": {
        "name": "Anthropic Claude Adapter",
        "models": ["claude-3-5-sonnet-latest"],
    },
}
