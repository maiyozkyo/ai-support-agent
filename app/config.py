"""Runtime settings, read from environment variables (see .env.example)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@dataclass
class Settings:
    db_path: str = field(default_factory=lambda: os.environ.get("DEMO_DB", str(ROOT / "data" / "demo.db")))
    llm_provider: str = field(default_factory=lambda: os.environ.get("LLM_PROVIDER", "mock").lower())
    anthropic_api_key: str = field(default_factory=lambda: os.environ.get("ANTHROPIC_API_KEY", ""))
    anthropic_model: str = field(default_factory=lambda: os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5-5"))
    max_steps: int = field(default_factory=lambda: int(os.environ.get("MAX_STEPS", "6")))
    confidence_threshold: float = field(default_factory=lambda: float(os.environ.get("CONFIDENCE_THRESHOLD", "0.7")))
    return_window_days: int = 30
    reset_on_start: bool = field(default_factory=lambda: os.environ.get("DEMO_RESET", "0") == "1")
