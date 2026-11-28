import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")

SUPABASE_URL = os.getenv("SUPABASE_URL", "")
SUPABASE_SERVICE_KEY = os.getenv("SUPABASE_SERVICE_KEY", "")
TYRE_BUCKET = os.getenv("TYRE_BUCKET", "tyre-images")
SIGNED_URL_TTL = int(os.getenv("SIGNED_URL_TTL", "3600"))

# Envío del informe por n8n.
N8N_WEBHOOK_URL = os.getenv("N8N_WEBHOOK_URL", "")   # p. ej. https://<n8n>/webhook/rodi-report
N8N_SECRET = os.getenv("N8N_SECRET", "")             # valor de la cabecera X-Rodi-Secret en los dos sentidos
# URL pública del front (sirve /r/{token} y hace de proxy de /api). n8n la usa para el enlace y el callback.
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "http://localhost:5173").rstrip("/")
# Chat de Telegram al que se envía el informe si el cliente no tiene `owner_telegram_chat_id` (demo).
TELEGRAM_DEFAULT_CHAT_ID = os.getenv("TELEGRAM_DEFAULT_CHAT_ID", "")
