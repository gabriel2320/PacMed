from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path


DEFAULT_DATABASE_URL = "postgresql://pacmed:pacmed@127.0.0.1:15432/pacmed"


def env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "y", "on"}


def load_dotenv(path: Path = Path(".env")) -> None:
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


@dataclass(frozen=True)
class AppConfig:
    database_url: str
    rut_hash_secret: str
    store_plain_rut: bool
    ollama_url: str
    ollama_model: str

    @classmethod
    def from_env(cls) -> "AppConfig":
        load_dotenv()
        return cls(
            database_url=os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL),
            rut_hash_secret=os.getenv("PACMED_RUT_HASH_SECRET", "pacmed-local-dev"),
            store_plain_rut=env_bool("PACMED_STORE_PLAIN_RUT", False),
            ollama_url=os.getenv("OLLAMA_URL", "http://localhost:11434"),
            ollama_model=os.getenv("OLLAMA_MODEL", "llama3.2"),
        )


@dataclass(frozen=True)
class ExtractionConfig:
    pdf_min_chars: int = 200
    pdf_sample_pages: int = 5
    pdf_sample_min_chars: int = 80
    max_file_mb: int = 500
    max_text_chars: int = 2_000_000
