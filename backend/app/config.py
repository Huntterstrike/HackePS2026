import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")

SUPABASE_URL = os.getenv("SUPABASE_URL", "")
SUPABASE_SERVICE_KEY = os.getenv("SUPABASE_SERVICE_KEY", "")
TYRE_BUCKET = os.getenv("TYRE_BUCKET", "tyre-images")
SIGNED_URL_TTL = int(os.getenv("SIGNED_URL_TTL", "3600"))
# Informe PDF (docs/INFORME-PDF.md): bucket privado y validez de la URL firmada que se envía al cliente.
REPORTS_BUCKET = os.getenv("REPORTS_BUCKET", "reports")
PDF_URL_TTL = int(os.getenv("PDF_URL_TTL", str(7 * 24 * 3600)))

# Envío del informe por n8n.
N8N_WEBHOOK_URL = os.getenv("N8N_WEBHOOK_URL", "")   # p. ej. https://<n8n>/webhook/rodi-report
N8N_SECRET = os.getenv("N8N_SECRET", "")             # valor de la cabecera X-Rodi-Secret en los dos sentidos
# URL pública del front (sirve /r/{token} y hace de proxy de /api). Va en el QR del PDF, en el enlace del
# correo y en el callback de n8n. En Cloud Run (K_SERVICE) sin la variable se usa la web de producción:
# nunca un localhost que el cliente no puede abrir.
CLOUD_PUBLIC_URL = "https://rodi-vision.web.app"
PUBLIC_BASE_URL = (os.getenv("PUBLIC_BASE_URL")
                   or (CLOUD_PUBLIC_URL if os.getenv("K_SERVICE") or os.getenv("CLOUD_RUN_JOB") else "http://localhost:5173")
                   ).rstrip("/")
# Chat de Telegram al que se envía el informe si el cliente no tiene `owner_telegram_chat_id` (demo).
TELEGRAM_DEFAULT_CHAT_ID = os.getenv("TELEGRAM_DEFAULT_CHAT_ID", "")

# Desplegament del 360 i autenticació.
WALKAROUND_BUCKET = os.getenv("WALKAROUND_BUCKET", "walkaround-media")
WALKAROUND_JOB = os.getenv("WALKAROUND_JOB", "")
WALKAROUND_MODELS = os.getenv("WALKAROUND_MODELS", "data/raw/vehicle360/models")
WALKAROUND_LOCAL = os.getenv("WALKAROUND_LOCAL", "") == "1"
# Worker de neumáticos en la nube: ruta completa del Cloud Run Job
# (projects/PROYECTO/locations/REGIÓN/jobs/rodi-tyre-worker). Vacía en local: el worker corre aparte.
TYRE_JOB = os.getenv("TYRE_JOB", "")
TYRE_TARGETED_JOBS = os.getenv("TYRE_TARGETED_JOBS", "") == "1"
REQUIRE_AUTH0 = os.getenv("REQUIRE_AUTH0", "") == "1"
AUTH0_DOMAIN = os.getenv("AUTH0_DOMAIN") or os.getenv("VITE_AUTH0_DOMAIN", "")
AUTH0_AUDIENCE = os.getenv("AUTH0_AUDIENCE") or os.getenv("VITE_AUTH0_AUDIENCE", "")
AUTH0_OPERATOR_SUBJECTS = {item.strip() for item in os.getenv("AUTH0_OPERATOR_SUBJECTS", "").split(",") if item.strip()}
CORS_ORIGINS = [item.strip() for item in os.getenv("CORS_ORIGINS", "").split(",") if item.strip()]

GEMINI_AVAILABLE = bool(os.getenv("GEMINI_API_KEY"))
