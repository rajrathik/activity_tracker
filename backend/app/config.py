"""Settings read from environment variables (backend/.env locally, Railway variables in production)."""
import os

_env_path = os.path.join(os.path.dirname(__file__), "..", ".env")
if os.path.exists(_env_path):
    with open(_env_path) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip())

POSTGRES_URL = os.environ.get("POSTGRES_URL", "")
DB_SCHEMA = os.environ.get("DB_SCHEMA", "at_dev")
ALLOWED_SCHEMAS = ("at_dev", "at_prod")

# Auth0 tenant domain (e.g. dev-xxxx.us.auth0.com). Optional until sign-in is added;
# when set, the browser is allowed to talk to it (Content-Security-Policy).
AUTH0_DOMAIN = os.environ.get("AUTH0_DOMAIN", "")

# AI trip entry. The Anthropic SDK reads ANTHROPIC_API_KEY itself; the key is never logged.
AI_ENABLED = bool(os.environ.get("ANTHROPIC_API_KEY"))
AI_MODEL = os.environ.get("AI_MODEL", "claude-opus-5-5")
AI_MAX_INPUT_CHARS = 20_000

# Railway sets RAILWAY_ENVIRONMENT on its services; it is absent on a local run.
ON_RAILWAY = bool(os.environ.get("RAILWAY_ENVIRONMENT"))
# Escape hatch for a deliberate local run against production data.
ALLOW_PROD_LOCAL = os.environ.get("ALLOW_PROD_LOCAL") == "1"

# Local-only test sign-in until Auth0 is set up: every request acts as this family member.
# Refused on Railway and on at_prod (see check_dev_user).
DEV_USER_EMAIL = os.environ.get("DEV_USER_EMAIL", "").strip().lower()
DEV_USER_NAME = os.environ.get("DEV_USER_NAME", "").strip()


def check_dev_user(dev_email: str, on_railway: bool, schema: str) -> None:
    """Stop the app if the test sign-in is switched on anywhere but a local run on at_dev."""
    if not dev_email:
        return
    if on_railway:
        raise RuntimeError("DEV_USER_EMAIL is set on Railway. Remove it; it is for local runs only.")
    if schema != "at_dev":
        raise RuntimeError("DEV_USER_EMAIL only works with DB_SCHEMA=at_dev.")


def check_schema(schema: str, on_railway: bool, allow_prod_local: bool) -> None:
    """Stop the app if the schema is unknown, or if a local run points at production."""
    if schema not in ALLOWED_SCHEMAS:
        raise RuntimeError(f"DB_SCHEMA must be one of {ALLOWED_SCHEMAS}")
    if schema == "at_prod" and not on_railway and not allow_prod_local:
        raise RuntimeError(
            "Local run is pointed at at_prod (production). Use DB_SCHEMA=at_dev, "
            "or set ALLOW_PROD_LOCAL=1 if you really mean it."
        )
