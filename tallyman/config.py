"""Configuration from environment variables and an optional .env file."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from tallyman.policy import Limits


def load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


@dataclass
class Config:
    home: Path
    owner: str
    llm_base_url: str
    llm_model: str
    llm_api_key: str
    llm_price_per_1k: float
    llm_timeout: int
    poll_seconds: int
    trusted_unverified: list[str]
    large_threshold_cents: int
    monitor_port: int
    ui: str = "classic"
    limits: Limits = field(default_factory=Limits)

    def path(self, name: str) -> Path:
        return self.home / name

    @property
    def trace_dir(self) -> Path:
        return Path(os.environ.get("TALLYMAN_TRACE_DIR", str(self.home / "traces")))

    @classmethod
    def load(cls, env_file: str = ".env") -> "Config":
        load_dotenv(Path(env_file))
        limits = Limits(max_llm_calls=_int("TALLYMAN_MAX_LLM_CALLS", 6),
                        max_llm_tokens=_int("TALLYMAN_MAX_LLM_TOKENS", 30_000))
        return cls(
            home=Path(os.environ.get("TALLYMAN_HOME", "tallyman-data")).resolve(),
            owner=os.environ.get("TALLYMAN_OWNER", "me@localhost"),
            llm_base_url=os.environ.get("TALLYMAN_LLM_BASE_URL", "http://localhost:11434/v1"),
            llm_model=os.environ.get("TALLYMAN_LLM_MODEL", "qwen2.5-coder:3b"),
            llm_api_key=os.environ.get("TALLYMAN_LLM_API_KEY", ""),
            llm_price_per_1k=float(os.environ.get("TALLYMAN_LLM_PRICE_PER_1K", "0") or 0),
            llm_timeout=_int("TALLYMAN_LLM_TIMEOUT", 300),
            poll_seconds=_int("TALLYMAN_POLL_SECONDS", 20),
            trusted_unverified=[a.strip() for a in os.environ.get("TALLYMAN_TRUST_UNVERIFIED", "").split(",") if a.strip()],
            large_threshold_cents=_int("TALLYMAN_LARGE_TXN_CENTS", 50_000),
            monitor_port=_int("TALLYMAN_MONITOR_PORT", 8788),
            ui=os.environ.get("TALLYMAN_UI", "classic"),
            limits=limits,
        )
