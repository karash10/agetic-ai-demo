from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND = Path(__file__).resolve().parents[1]      # .../backend
ROOT = BACKEND.parent                               # project root


class Settings(BaseSettings):
    # Absolute paths so the API, tests, evals and scripts behave the same from any working directory.
    model_config = SettingsConfigDict(env_file=BACKEND / ".env", extra="ignore")

    llm_base_url: str = "https://opencode.ai/inference/openai/v1"
    llm_api_key: str = ""
    llm_model: str = "nemotron-3.5-lightning-free"

    database_url: str = "postgresql+psycopg://truvan_app:truvan_app@localhost:5433/truvan"
    admin_database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5433/truvan"
    jwt_secret: str = "change-me"
    upload_dir: str = str(BACKEND / "data" / "uploads")   # originals stay on local disk (client env), not in the DB
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    scan_root: str = str(ROOT / "samples" / "acme" / "repos")   # the ONLY directory the 'local' connector may read
    github_token: str = ""                 # optional, read-only fine-grained token (Contents: read)
    evals_dir: str = str(ROOT / "evals" / "results")
    grafana_url: str = "http://localhost:3001"
    grafana_user: str = "admin"
    grafana_password: str = "admin"        # local demo default of the otel-lgtm container

    otel_exporter_otlp_endpoint: str = ""
    otel_service_name: str = "truvan-api"
    trace_content: bool = False
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = "https://cloud.langfuse.com"
    langsmith_api_key: str = ""
    langsmith_project: str = "truvan-lite"


settings = Settings()
