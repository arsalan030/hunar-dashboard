from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load_dotenv() -> None:
    env = ROOT / ".env"
    if not env.exists():
        return
    for line in env.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip())


_load_dotenv()


@dataclass(frozen=True)
class Settings:
    data_mode: str = field(default_factory=lambda: os.getenv("DATA_MODE", "demo").lower())
    odoo_url: str = field(default_factory=lambda: os.getenv("ODOO_URL", ""))
    odoo_db: str = field(default_factory=lambda: os.getenv("ODOO_DB", ""))
    odoo_login: str = field(default_factory=lambda: os.getenv("ODOO_LOGIN", ""))
    odoo_api_key: str = field(default_factory=lambda: os.getenv("ODOO_API_KEY", ""))
    head_office_company_id: int = field(default_factory=lambda: int(os.getenv("HEAD_OFFICE_COMPANY_ID", "1")))
    cache_ttl: int = field(default_factory=lambda: int(os.getenv("CACHE_TTL_SECONDS", "900")))
    mapping_file: Path = field(default_factory=lambda: ROOT / os.getenv("MAPPING_FILE", "config/mapping.yaml"))
    dashboard_user: str = field(default_factory=lambda: os.getenv("DASHBOARD_USER", ""))
    dashboard_password: str = field(default_factory=lambda: os.getenv("DASHBOARD_PASSWORD", ""))


def get_settings() -> Settings:
    return Settings()
