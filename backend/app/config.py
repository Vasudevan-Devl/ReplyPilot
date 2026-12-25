import os
from urllib.parse import urlsplit
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field


class Settings(BaseSettings):
    model_config = SettingsConfigDict(hide_input_in_errors=True, extra="ignore")

    database_url: str
    secret_key: str = Field(min_length=40)
    origin: str = "http://127.0.0.1:8000"
    smtp_host: str = ""
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    brevo_api_key: str = ""
    gemini_api_key: str = ""
    generation_model: str = ""
    embedding_model: str = ""
    qdrant_url: str = ""
    qdrant_api_key: str = ""
    redis_url: str = ""
    retrieval_threshold: float = Field(default=0.55, ge=0, le=1)
    input_usd_per_million: float | None = Field(default=None, ge=0)
    output_usd_per_million: float | None = Field(default=None, ge=0)
    embedding_usd_per_million: float | None = Field(default=None, ge=0)
    meta_app_id: str = ""
    meta_app_secret: str = ""
    meta_graph_version: str = "v21.0"
    whatsapp_verify_token: str = ""
    whatsapp_config_id: str = ""
    instagram_verify_token: str = ""
    credential_encryption_key: str = ""
    razorpay_key_id: str = ""
    razorpay_key_secret: str = ""
    razorpay_webhook_secret: str = ""
    cashfree_app_id: str = ""
    cashfree_secret_key: str = ""
    cashfree_env: str = "sandbox"


backend_dir = Path(__file__).resolve().parent.parent
settings = Settings(_env_file=(backend_dir.parent / ".env", backend_dir / ".env"))


def container_qdrant_url(url: str) -> str:
    if not url or urlsplit(url).hostname in {"127.0.0.1", "localhost", "::1"}:
        return "http://qdrant:6333"
    return url


if os.getenv("REPLYPILOT_CONTAINER") == "1":
    settings.qdrant_url = container_qdrant_url(settings.qdrant_url)
