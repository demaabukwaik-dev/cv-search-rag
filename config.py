from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict
from datetime import date

BASE_DIR = Path(__file__).resolve().parent


class Settings(BaseSettings):
    """Every value from .env, with its type. A missing or wrong one stops the code at start, with its name.
    A value set in the shell wins over .env (for example DB_NAME=ragdb_eval for the evaluation)."""
    model_config = SettingsConfigDict(env_file=BASE_DIR / ".env", extra="ignore")

    # PostgreSQL with pgvector
    DB_HOST: str
    DB_PORT: int
    DB_NAME: str
    DB_USER: str
    DB_PASSWORD: str

    # Gemini
    GEMINI_API_KEY: str
    EMBEDDING_MODEL: str
    EMBEDDING_DIMENSIONS: int
    REWRITE_MODEL: str            # the small call that reads the conversation
    GENERATION_MODEL: str         # the answer call

    # Google Drive: the folder the CVs arrive in
    DRIVE_FOLDER_ID: str

    # LlamaParse: only for the extraction comparison
    LLAMA_CLOUD_API_KEY: str | None = None

    # Sizes: set one in .env to change it
    SEARCH_LIMIT: int = 5         # CVs per search
    MAX_LIST: int = 10            # most candidates in one conversation
    RECENT_MESSAGES: int = 3      # earlier questions the small call reads
    MAX_PDF_MB: int = 20

    TIMEZONE: str = "Asia/Hebron"
    TODAY: date | None = None     # fixed date for evaluation, empty means the real date


settings = Settings()

CVS_DIR = BASE_DIR / "data" / "cvs"
EXTRACTED_DIR = BASE_DIR / "data" / "extracted"
CHUNKS_DIR = BASE_DIR / "data" / "chunks"


# ---------- Intake: ATS template ----------
MAX_FAR_RIGHT_SHARE = 0.25   # more than this share of a page's lines starting after its first third -> two columns (review)


# The standard CV sections, and the headings that mean each one
SECTIONS = {
    "SUMMARY":              ["summary", "professional summary", "career summary", "profile", "about me", "objective"],
    "WORK EXPERIENCE":      ["experience", "work experience", "professional experience", "employment history"],
    "VOLUNTEER EXPERIENCE": ["volunteer experience"],
    "EDUCATION":            ["education"],
    "SKILLS":               ["skills", "technical skills", "core skills", "key skills", "core competencies"],
    "PROJECTS":             ["projects", "selected projects"],
    "CERTIFICATIONS":       ["certifications", "certificates", "licenses & certifications"],
    "LANGUAGES":            ["languages"],
    "AWARDS":               ["awards", "achievements"],
}

# The sections an ATS-compliant CV must have
REQUIRED_SECTIONS = ["SUMMARY", "WORK EXPERIENCE", "EDUCATION", "SKILLS"]


SECRETS_DIR = BASE_DIR / "secrets"                # Google sign-in files (never committed)


def cv_file(drive_file_id, filename):
    """Where a CV is kept on disk: a folder per Drive file, so two files with the same name never clash."""
    return CVS_DIR / drive_file_id / filename


