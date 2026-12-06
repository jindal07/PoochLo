"""Settings from the environment (.env locally, Secret Manager and service config in the cloud)."""
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

# ADK and google-genai read these from the environment, so they must be set before either is imported.
os.environ.setdefault("GOOGLE_GENAI_USE_VERTEXAI", "true")


@dataclass(frozen=True)
class Settings:
    env: str
    project: str
    location: str
    live_model: str
    flash_model: str
    flash_location: str
    default_vad_mode: str
    server_vad_start_sensitivity: str
    server_vad_silence_ms: int
    frontend_dist: Path

    @staticmethod
    def from_env() -> "Settings":
        return Settings(
            env=os.environ.get("ENV", "dev"),
            project=os.environ.get("GOOGLE_CLOUD_PROJECT", ""),
            location=os.environ.get("GOOGLE_CLOUD_LOCATION", "asia-south1"),
            live_model=os.environ.get("LIVE_MODEL", "gemini-3.8-live"),
            flash_model=os.environ.get("FLASH_MODEL", "gemini-3.8-flash"),
            flash_location=os.environ.get("FLASH_LOCATION", "global"),
            default_vad_mode=os.environ.get("VAD_MODE", "B"),
            server_vad_start_sensitivity=os.environ.get("SERVER_VAD_START_SENSITIVITY", "LOW"),
            server_vad_silence_ms=int(os.environ.get("SERVER_VAD_SILENCE_MS", "500")),
            frontend_dist=ROOT / "frontend" / "dist",
        )


settings = Settings.from_env()
