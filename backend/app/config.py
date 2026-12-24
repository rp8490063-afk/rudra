import os
from pathlib import Path
import secrets

from dotenv import load_dotenv

from .owner_password import is_valid_password_hash

ROOT_ENV = Path(__file__).resolve().parent.parent.parent / ".env"
load_dotenv(ROOT_ENV)

GEMINI_MODEL = "gemini-2.5-flash"
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
if GEMINI_API_KEY == "your_gemini_api_key_here":
    GEMINI_API_KEY = ""
APP_ENV = os.getenv("APP_ENV", "development").lower()
AUTH_SECRET_KEY = os.getenv("AUTH_SECRET_KEY", "")
ADMIN_PASSWORD_HASH = os.getenv("ADMIN_PASSWORD_HASH", "").strip()
MONGODB_URI = os.getenv("MONGODB_URI", "").strip()
MONGODB_DATABASE = os.getenv("MONGODB_DATABASE", "rude_ai").strip()

if os.getenv("ADMIN_PASSWORD", ""):
    raise RuntimeError(
        "Plaintext ADMIN_PASSWORD is unsupported; configure ADMIN_PASSWORD_HASH instead."
    )

placeholder_secret = "replace_with_" in AUTH_SECRET_KEY.lower()
if APP_ENV == "production" and (len(AUTH_SECRET_KEY) < 32 or placeholder_secret):
    raise RuntimeError("Production requires AUTH_SECRET_KEY with at least 32 characters.")
if AUTH_SECRET_KEY and not placeholder_secret and len(AUTH_SECRET_KEY) < 32:
    raise RuntimeError("AUTH_SECRET_KEY must have at least 32 characters.")
if not AUTH_SECRET_KEY or placeholder_secret:
    local_secret_path = Path(__file__).resolve().parent / ".auth-secret"
    try:
        AUTH_SECRET_KEY = local_secret_path.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        generated_secret = secrets.token_urlsafe(48)
        try:
            with local_secret_path.open("x", encoding="utf-8") as secret_file:
                secret_file.write(generated_secret)
            AUTH_SECRET_KEY = generated_secret
        except FileExistsError:
            AUTH_SECRET_KEY = local_secret_path.read_text(encoding="utf-8").strip()
    if len(AUTH_SECRET_KEY) < 32:
        raise RuntimeError("Local AUTH_SECRET_KEY file must contain at least 32 characters.")

if APP_ENV == "production" and not MONGODB_URI:
    raise RuntimeError("Production requires MONGODB_URI to be configured.")
if APP_ENV == "production" and not GEMINI_API_KEY:
    raise RuntimeError("Production requires GEMINI_API_KEY to be configured.")
if MONGODB_URI and not MONGODB_URI.startswith(("mongodb://", "mongodb+srv://")):
    raise RuntimeError("MONGODB_URI must use mongodb:// or mongodb+srv://.")
if not MONGODB_DATABASE or any(
    character in MONGODB_DATABASE for character in '/\\. "$*<>:|?'
):
    raise RuntimeError("MONGODB_DATABASE contains invalid characters.")

configured_origins = os.getenv("CORS_ORIGINS", "")
if not configured_origins and APP_ENV == "production":
    configured_origins = os.getenv(
        "PUBLIC_APP_ORIGIN",
        os.getenv("RENDER_EXTERNAL_URL", ""),
    )
if APP_ENV == "production" and not configured_origins.strip():
    raise RuntimeError(
        "Production requires CORS_ORIGINS, PUBLIC_APP_ORIGIN, or RENDER_EXTERNAL_URL."
    )
CORS_ORIGINS = (
    [origin.strip().rstrip("/") for origin in configured_origins.split(",") if origin.strip()]
    if configured_origins.strip()
    else ["http://localhost:5173", "http://127.0.0.1:5173"]
)
if APP_ENV == "production" and any(not origin.startswith("https://") for origin in CORS_ORIGINS):
    raise RuntimeError("Production CORS_ORIGINS entries must use HTTPS.")
if APP_ENV == "production" and not ADMIN_PASSWORD_HASH:
    raise RuntimeError("Production requires ADMIN_PASSWORD_HASH to be configured.")
if ADMIN_PASSWORD_HASH and not is_valid_password_hash(ADMIN_PASSWORD_HASH):
    raise RuntimeError("ADMIN_PASSWORD_HASH must be a valid scrypt password hash.")
