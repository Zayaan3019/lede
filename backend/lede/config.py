"""Runtime settings, read once from the environment.

Every knob that changes behaviour in production lives here so the admin
dashboard can show the effective configuration and nothing is hard-coded deep
inside the pipeline.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _float(name: str, default: float) -> float:
    raw = _env(name)
    return float(raw) if raw else default


def _int(name: str, default: int) -> int:
    raw = _env(name)
    return int(raw) if raw else default


@dataclass(frozen=True)
class Settings:
    database_url: str = field(default_factory=lambda: _env(
        "DATABASE_URL", "postgresql://lede:lede@localhost:5432/lede"))

    # LLM: Gemini first (several models, each with its own quota), then Groq if
    # a key is present, then an extractive fallback that never fails.
    gemini_api_key: str = field(default_factory=lambda: _env("GEMINI_API_KEY"))
    gemini_models: tuple[str, ...] = field(default_factory=lambda: tuple(
        m for m in _env("GEMINI_MODELS",
        "gemini-flash-lite-latest,gemini-3.5-flash-lite,gemini-2.5-flash-lite,gemini-2.5-flash,gemini-flash-latest").split(",") if m))
    groq_api_key: str = field(default_factory=lambda: _env("GROQ_API_KEY"))
    groq_model: str = field(default_factory=lambda: _env("GROQ_MODEL", "llama-3.3-70b-versatile"))
    llm_rpm: int = field(default_factory=lambda: _int("LLM_RPM", 12))

    # Ingestion cadence. The brief asks for at least every 15 minutes; RSS is
    # polled every 5 (with conditional GET, so an unchanged feed costs a 304)
    # and each X account every 10 (half the accounts per cycle).
    cycle_seconds: int = field(default_factory=lambda: _int("CYCLE_SECONDS", 300))
    x_rotation_groups: int = field(default_factory=lambda: _int("X_ROTATION_GROUPS", 2))
    max_item_age_hours: int = field(default_factory=lambda: _int("MAX_ITEM_AGE_HOURS", 36))

    # Clustering thresholds (cosine on bge-small-en-v1.5), calibrated on 210
    # LLM-labelled cross-outlet pairs from live feeds (scripts/calibrate.py,
    # scripts/calibration.json). Share of same-event pairs by band:
    # >=0.90: 100%, 0.86-0.90: 87%, 0.82-0.86: 83%, 0.78-0.82: 50%,
    # 0.74-0.78: 33%, 0.70-0.74: 17%, <0.70: 3%.
    # So: auto-join above 0.91 (or 0.86 with shared names/figures), let the LLM
    # adjudicate the 0.72-0.86 band where similarity alone is a coin flip.
    join_threshold: float = field(default_factory=lambda: _float("JOIN_THRESHOLD", 0.86))
    gray_threshold: float = field(default_factory=lambda: _float("GRAY_THRESHOLD", 0.72))
    merge_threshold: float = field(default_factory=lambda: _float("MERGE_THRESHOLD", 0.90))
    story_window_hours: int = field(default_factory=lambda: _int("STORY_WINDOW_HOURS", 48))

    summaries_per_cycle: int = field(default_factory=lambda: _int("SUMMARIES_PER_CYCLE", 24))
    adjudications_per_cycle: int = field(default_factory=lambda: _int("ADJUDICATIONS_PER_CYCLE", 150))

    # Shared secrets. EVENTS_KEY is held by the Next.js edge proxy that forwards
    # analytics beacons; ADMIN_TOKEN by the admin dashboard's server side.
    events_key: str = field(default_factory=lambda: _env("EVENTS_KEY"))
    admin_token: str = field(default_factory=lambda: _env("ADMIN_TOKEN"))

    user_agent: str = field(default_factory=lambda: _env(
        "HTTP_USER_AGENT",
        "Mozilla/5.0 (compatible; LedeNewsBot/1.0; +https://github.com/Zayaan3019/lede)"))


settings = Settings()
