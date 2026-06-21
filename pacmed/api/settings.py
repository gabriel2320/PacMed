from __future__ import annotations

from dataclasses import dataclass
import os

from pacmed.config import AppConfig


@dataclass(frozen=True)
class ApiSettings:
    database_url: str
    sqlalchemy_database_url: str
    ollama_url: str
    ollama_model: str
    bind_host: str = "127.0.0.1"

    @classmethod
    def from_env(cls) -> "ApiSettings":
        app_config = AppConfig.from_env()
        database_url = app_config.database_url
        return cls(
            database_url=database_url,
            sqlalchemy_database_url=to_sqlalchemy_url(database_url),
            ollama_url=app_config.ollama_url,
            ollama_model=app_config.ollama_model,
            bind_host=os.getenv("PACMED_API_BIND", "127.0.0.1"),
        )


def to_sqlalchemy_url(database_url: str) -> str:
    if database_url.startswith("postgresql+"):
        return database_url
    if database_url.startswith("postgresql://"):
        return "postgresql+psycopg://" + database_url.removeprefix("postgresql://")
    return database_url

