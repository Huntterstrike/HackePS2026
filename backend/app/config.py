import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")

SUPABASE_URL = os.getenv("SUPABASE_URL", "")
SUPABASE_SERVICE_KEY = os.getenv("SUPABASE_SERVICE_KEY", "")
TYRE_BUCKET = os.getenv("TYRE_BUCKET", "tyre-images")
SIGNED_URL_TTL = int(os.getenv("SIGNED_URL_TTL", "3600"))
