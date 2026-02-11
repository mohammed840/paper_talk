from pydantic_settings import BaseSettings
from pathlib import Path
from typing import Optional

# Project root: paper_talk/
_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
# Look for .env in project root first, then one level up (workspace root)
_ENV_FILE = _PROJECT_ROOT / ".env"
if not _ENV_FILE.exists():
    _ENV_FILE = _PROJECT_ROOT.parent / ".env"


class Settings(BaseSettings):
    # OpenRouter
    OPENROUTER_API_KEY: str = ""
    OPENROUTER_MODEL: str = "qwen/qwen-2.5-72b-instruct"
    OPENROUTER_EMBED_MODEL: Optional[str] = None
    OPENROUTER_BASE_URL: str = "https://openrouter.ai/api/v1"

    # Groq (TTS)
    GROQ_API_KEY: str = ""

    # Reducto
    REDUCTO_API_KEY: str = ""

    # App
    BASE_URL: str = "http://localhost:8000"
    DATABASE_URL: str = f"sqlite+aiosqlite:///{_PROJECT_ROOT / 'storage' / 'paper_talk.db'}"
    STORAGE_DIR: str = str(_PROJECT_ROOT / "storage")

    # RAG settings
    CHUNK_SIZE: int = 800
    CHUNK_OVERLAP: int = 200
    TOP_K: int = 8
    MIN_CHARS_PER_PAGE_FOR_OCR: int = 50
    OCR_PAGE_THRESHOLD: float = 0.3

    # Embedding
    LOCAL_EMBED_MODEL: str = "all-MiniLM-L6-v2"

    model_config = {
        "env_file": str(_ENV_FILE),
        "env_file_encoding": "utf-8",
        "extra": "ignore",
    }

    @property
    def storage_path(self) -> Path:
        p = Path(self.STORAGE_DIR)
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def audio_path(self) -> Path:
        p = self.storage_path / "audio"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def pdfs_path(self) -> Path:
        p = self.storage_path / "pdfs"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def index_path(self) -> Path:
        p = self.storage_path / "indices"
        p.mkdir(parents=True, exist_ok=True)
        return p


settings = Settings()
