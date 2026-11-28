"""Envío del informe al cliente por n8n (contrato D de rodi-vision-contexto.md).

1. Al confirmar con `send: true`, el backend marca `delivery.status = sending` y, en segundo plano,
   hace POST al webhook de n8n con los datos del cliente, el resumen y los enlaces.
2. n8n envía el correo y el Telegram (los que tengan dato), con el informe PDF adjunto, y llama a `callback_url` con
   `{status: sent | failed, channel, channels: {email, telegram}, ...}`.
3. El backend guarda el resultado en `delivery` (`sent` o `send_failed`).
"""

import base64
import hmac
import json
import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import UUID, uuid4

import httpx
from fastapi import APIRouter, Header
from pydantic import BaseModel

from backend.app import config
from backend.app.common import db, fail, first
from backend.app.report_pdf import ensure_pdf, pdf_filename, signed_pdf_url

router = APIRouter(prefix="/api/v1", tags=["delivery"])
log = logging.getLogger("rodi.delivery")


RETRY_DELAYS = (2, 10, 30)  # segundos entre intentos del webhook ante error de red o 5xx (4 intentos en total)
SENDING_TIMEOUT = timedelta(minutes=10)


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def effective_delivery(delivery: dict | None) -> dict | None:
    """Un `sending` de más de 10 min no va a terminar (la tarea se perdió: reinicio, CPU congelada…):
    se enseña como `send_failed` con `error: "timeout"` para que el front ofrezca «Reenviar». No escribe."""
    if not delivery or delivery.get("status") != "sending":
        return delivery
    try:
        updated = datetime.fromisoformat(delivery["updated_at"])
    except (KeyError, TypeError, ValueError):
        return delivery
    if datetime.now(timezone.utc) - updated > SENDING_TIMEOUT:
        return {**delivery, "status": "send_failed", "error": "timeout"}
    return delivery


def set_delivery(inspection_id: str, status: str, **extra) -> dict:
    delivery = {"status": status, "channel": "email", "message_id": None, "error": None, "updated_at": now(), **extra}
    db().table("inspections").update({"delivery": delivery}).eq("id", inspection_id).execute()
    return delivery


def telegram_chat_id(vehicle: dict) -> str | None:
    return vehicle.get("owner_telegram_chat_id") or config.TELEGRAM_DEFAULT_CHAT_ID or None


def build_payload(inspection: dict, vehicle: dict, pdf: tuple[str, bytes] | None = None, *, email_only=False,
                  attempt: str | None = None) -> dict:
    """Contrato D + informe PDF: `pdf_base64` para adjuntarlo sin que n8n tenga que descargarlo."""
    report = inspection["report"]
    base = config.PUBLIC_BASE_URL
    return {
        "event": "report.confirmed",
        "inspection_id": inspection["id"],
        "customer": {
            "name": vehicle["owner_name"],
            "email": vehicle["owner_email"],
            "phone": vehicle["owner_phone"],
            "telegram_chat_id": None if email_only else telegram_chat_id(vehicle),
        },
        "vehicle": {"plate": inspection["plate"], **report["vehicle"]},
        "technician": report.get("technician"),
        "summary": report["summary"],
        "tyres": report["tyres"],
        "damages": report["damages"],
        "order_number": report.get("order_number") or inspection.get("order_number"),
        "pdf_url": signed_pdf_url(pdf[0]) if pdf else None,
        "pdf_filename": pdf_filename(inspection) if pdf else None,
        "pdf_base64": base64.b64encode(pdf[1]).decode("ascii") if pdf else None,
        "public_url": f"{base}/r/{inspection['report_token']}",
        "callback_url": f"{base}/api/v1/inspections/{inspection['id']}/delivery",
        # n8n lo devuelve en el callback: el backend ignora los avisos de envíos anteriores.
        "delivery_attempt": attempt,
    }


def send_report(inspection_id: str, *, email_only=False, attempt: str | None = None) -> None:
    """Tarea en segundo plano: llama al webhook de n8n. El resultado final llega por el callback.

    Cualquier error deja el envío en `send_failed` (nunca se queda en `sending` por un fallo del backend).
    """
    try:
        _send_report(inspection_id, email_only=email_only, attempt=attempt)
    except Exception as exc:  # noqa: BLE001
        log.exception("Fallo al enviar el informe %s", inspection_id)
        try:
            set_delivery(inspection_id, "send_failed", error=f"backend: {exc}", attempt=attempt)
        except Exception:  # noqa: BLE001 — Supabase caído: queda en el log
            log.exception("No se pudo guardar el fallo del envío %s", inspection_id)


def retryable(exc: httpx.HTTPError) -> bool:
    """Red caída o n8n con un 5xx: merece otro intento. Un 4xx (secreto, URL) no se arregla repitiendo."""
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code >= 500
    return isinstance(exc, httpx.TransportError)


def post_webhook(payload: dict, inspection_id: str, attempt: str | None, sleep=time.sleep) -> int:
    """POST a n8n con reintentos (2, 10 y 30 s). Devuelve el nº de intentos; relanza el último error
    con `exc.attempts`. Entre intentos, `delivery` sigue en `sending` con `attempts` y el último error."""
    for tries, delay in enumerate((*RETRY_DELAYS, None), start=1):
        try:
            response = httpx.post(
                config.N8N_WEBHOOK_URL, json=payload, headers={"X-Rodi-Secret": config.N8N_SECRET},
                timeout=60,  # el PDF va en el cuerpo (1–3 MB)
            )
            response.raise_for_status()
            return tries
        except httpx.HTTPError as exc:
            if delay is None or not retryable(exc):
                exc.attempts = tries
                raise
            log.warning("Webhook de n8n falló (%s, intento %d): reintento en %d s", exc, tries, delay)
            set_delivery(inspection_id, "sending", attempt=attempt, attempts=tries, error=f"webhook: {exc}")
            sleep(delay)
    raise AssertionError("unreachable")


def _send_report(inspection_id: str, *, email_only=False, attempt: str | None = None) -> None:
    inspection = first(db().table("inspections").select("*").eq("id", inspection_id).execute().data)
    if not inspection or inspection["status"] != "confirmed":
        return
    vehicle = None
    if inspection["vehicle_id"]:
        vehicle = first(
            db().table("vehicles").select("owner_name,owner_email,owner_phone,owner_telegram_chat_id")
            .eq("id", inspection["vehicle_id"]).execute().data
        )
    if not vehicle or not (vehicle["owner_email"] or (not email_only and telegram_chat_id(vehicle))):
        set_delivery(inspection_id, "send_failed", error="no_customer_contact", attempt=attempt)
        return
    if not config.N8N_WEBHOOK_URL or not config.N8N_SECRET:
        set_delivery(inspection_id, "send_failed", error="n8n_not_configured", attempt=attempt)
        return
    pdf = None
    try:
        pdf = ensure_pdf(inspection)
    except Exception:  # noqa: BLE001 — sin PDF se envía igual, sin adjunto
        log.exception("No se pudo generar el PDF de %s", inspection_id)
    payload = build_payload(inspection, vehicle, pdf, email_only=email_only, attempt=attempt)
    try:
        tries = post_webhook(payload, inspection_id, attempt)
    except httpx.HTTPError as exc:
        set_delivery(inspection_id, "send_failed", error=f"webhook: {exc}", attempt=attempt,
                     attempts=getattr(exc, "attempts", 1))
        return
    if tries > 1:  # n8n ya lo tiene: queda en `sending` hasta el callback, sin el error del intento fallido
        set_delivery(inspection_id, "sending", attempt=attempt, attempts=tries)


def request_delivery(inspection: dict, background_tasks, force: bool = False, *, email_only=False) -> dict:
    """Solo la petición que cambia el estado programa el envío."""
    previous = inspection.get("delivery")
    current = effective_delivery(previous) or {}  # un `sending` atascado (> 10 min) se puede relanzar
    email = (current.get("channels") or {}).get("email") or {}
    sent = current.get("status") == "sent"
    if email_only:
        sent = email.get("status") == "sent" if email else sent and "email" in (current.get("channel") or "").split(",")
    if current.get("status") == "sending" or (sent and not force):
        return current

    inspection_id = inspection["id"]
    attempt = str(uuid4())
    pending = {"status": "sending", "channel": "email", "message_id": None, "error": None, "updated_at": now(),
               "attempt": attempt, "attempts": 0}
    table = db().table("inspections")
    update = table.update({"delivery": pending}).eq("id", inspection_id)
    update = update.is_("delivery", "null") if previous is None else update.eq("delivery", json.dumps(previous))
    if not update.execute().data:
        latest = first(table.select("delivery").eq("id", inspection_id).execute().data)
        return effective_delivery((latest or {}).get("delivery")) or {}
    background_tasks.add_task(send_report, inspection_id, email_only=email_only, attempt=attempt)
    return pending


class DeliveryResult(BaseModel):
    status: Literal["sent", "failed"]
    channel: str = "email"  # canales que han funcionado, p. ej. "email,telegram"
    message_id: str | None = None
    error: str | None = None
    channels: dict[str, dict] | None = None  # {email: {status, message_id, error}, telegram: {...}}
    delivery_attempt: str | None = None  # el del webhook; si es de un envío anterior, el aviso se ignora


@router.post("/inspections/{inspection_id}/delivery")
def delivery_callback(inspection_id: UUID, payload: DeliveryResult,
                      x_rodi_secret: str | None = Header(default=None)):
    """Callback de n8n con el resultado del envío."""
    if not config.N8N_SECRET:
        fail(503, "n8n_not_configured", "Falta N8N_SECRET en el .env del backend.", retryable=True)
    if not x_rodi_secret or not hmac.compare_digest(x_rodi_secret.encode(), config.N8N_SECRET.encode()):
        fail(401, "invalid_secret", "Cabecera X-Rodi-Secret incorrecta.")
    inspection = first(db().table("inspections").select("id,delivery").eq("id", str(inspection_id)).execute().data)
    if not inspection:
        fail(404, "inspection_not_found", "Inspección no encontrada.")
    current = inspection.get("delivery") or {}
    if payload.delivery_attempt and current.get("attempt") and payload.delivery_attempt != current["attempt"]:
        # Aviso de un envío anterior (p. ej. tras «Reenviar»): no pisa el estado del envío en curso.
        return {**current, "ignored": True}
    status = "sent" if payload.status == "sent" else "send_failed"
    return set_delivery(
        str(inspection_id), status, channel=payload.channel, message_id=payload.message_id, error=payload.error,
        channels=payload.channels, attempt=current.get("attempt"), attempts=current.get("attempts"),
    )
