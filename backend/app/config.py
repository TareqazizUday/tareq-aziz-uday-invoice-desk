"""Centralized runtime configuration loaded from environment / .env."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

# backend/app/config.py -> parents[2] = repository root
ROOT_DIR = Path(__file__).resolve().parents[2]
BACKEND_DIR = ROOT_DIR / "backend"
load_dotenv(ROOT_DIR / ".env")


@dataclass(frozen=True)
class Settings:
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "").strip()
    openai_model: str = os.getenv("OPENAI_MODEL", "gpt-4o").strip()
    accounting_api_url: str = os.getenv("ACCOUNTING_API_URL", "http://localhost:8080").rstrip("/")
    accounting_api_key: str = os.getenv("ACCOUNTING_API_KEY", "demo-key-1234").strip()
    app_port: int = int(os.getenv("APP_PORT", "8000"))

    invoices_dir: Path = BACKEND_DIR / "invoices"
    data_dir: Path = BACKEND_DIR / "data"
    preview_dir: Path = BACKEND_DIR / "data" / "previews"
    upload_dir: Path = BACKEND_DIR / "data" / "uploads"
    db_path: Path = BACKEND_DIR / "data" / "intake.db"
    frontend_dir: Path = ROOT_DIR / "frontend"

    # GPT-4o reference pricing (USD per 1M tokens) for production cost estimates
    input_cost_per_million: float = 2.50
    output_cost_per_million: float = 10.00

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.preview_dir.mkdir(parents=True, exist_ok=True)
        self.upload_dir.mkdir(parents=True, exist_ok=True)


def get_settings() -> Settings:
    load_dotenv(ROOT_DIR / ".env", override=False)
    return Settings(
        openai_api_key=os.getenv("OPENAI_API_KEY", "").strip(),
        openai_model=os.getenv("OPENAI_MODEL", "gpt-4o").strip(),
        accounting_api_url=os.getenv("ACCOUNTING_API_URL", "http://localhost:8080").rstrip("/"),
        accounting_api_key=os.getenv("ACCOUNTING_API_KEY", "demo-key-1234").strip(),
        app_port=int(os.getenv("APP_PORT", "8000")),
    )
