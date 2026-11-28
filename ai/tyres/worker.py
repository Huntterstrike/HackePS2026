"""Worker de neumáticos: consume la cola `tyre_jobs` de Supabase (contrato de Arnau).

    .venv\\Scripts\\python.exe -m ai.tyres.worker                 # escucha la cola sin parar
    .venv\\Scripts\\python.exe -m ai.tyres.worker --once          # procesa como mucho un trabajo
    .venv\\Scripts\\python.exe -m ai.tyres.worker --local flanco.jpg banda.jpg   # sin tocar la cola

Por cada trabajo: reclama (`claim_tyre_job`), descarga flanco (`image_path`) y banda
(`tread_image_path`), analiza el flanco (código + estado) y completa (`complete_tyre_job`).
No devuelve `depth`: con el flujo nuevo los mm los dicta el operario con el pie de rey.
Credenciales: SUPABASE_URL, SUPABASE_SERVICE_KEY y TYRE_BUCKET del `.env` local (no se sube).
"""

import argparse
import json
import os
import sys
import tempfile
import time
import traceback
from pathlib import Path
from uuid import UUID

from .models import TyreSpec
from .sidewall_ai import SidewallAnalysis, SidewallCondition, analyze_sidewall

WORKER_NAME = "eric-tyres-v1"
ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


def code_from_spec(spec: TyreSpec) -> str | None:
    """Código comparable entre visitas: medida + índice/velocidad, sin DOT ('205/55R16 91V')."""
    if spec.width_mm is None or spec.rim_in is None:
        return None
    size = f"{spec.width_mm}/{spec.aspect_ratio}R{spec.rim_in}" if spec.aspect_ratio else f"{spec.width_mm}R{spec.rim_in}"
    service = f"{spec.load_index}{spec.speed_rating}" if spec.load_index and spec.speed_rating else ""
    return f"{size} {service}".strip()


def build_result(analysis: SidewallAnalysis, tread_received: bool, seconds: float,
                 wear_map: dict | None = None, tread_warnings: list[str] | None = None) -> dict:
    """`p_result` del trabajo. El backend lee `spec` (y sus `warnings`); el resto es para el informe."""
    spec = analysis.spec.model_dump()
    spec["brand"], spec["model"] = analysis.brand, analysis.model
    if tread_warnings is None:
        tread_warnings = [] if tread_received else ["no_tread_photo"]
    return {
        "spec": spec,
        "sidewall_condition": analysis.condition.model_dump(),
        "text_bbox": analysis.text_bbox,
        "dot_bbox": analysis.dot_bbox,
        "wear_map": wear_map,  # mapa de calor de la banda (relativo); se ajusta con los mm dictados
        "tread": {"received": tread_received, "warnings": tread_warnings},
        "reader": analysis.reader,
        "notes": analysis.notes,
        "worker": WORKER_NAME,
        "seconds": round(seconds, 1),
    }


MIN_IMAGE_SIDE = 200  # px; por debajo no hay nada que leer
HEARTBEAT_SECONDS = 300
RECONNECT_AFTER_ERRORS = 3


def image_problem(path: Path) -> str | None:
    """None si la foto se puede analizar; si no, el motivo. Evita fallar el trabajo entero con
    fotos rotas o de prueba (p. ej. un JPEG de 4 bytes)."""
    from .sidewall import open_pil

    try:
        width, height = open_pil(path).size
    except Exception:  # noqa: BLE001 — cualquier fallo al abrir = foto no válida
        return "invalid_image"
    return "low_quality_image" if min(width, height) < MIN_IMAGE_SIDE else None


def invalid_photo_result(problem: str, tread_received: bool) -> dict:
    """Resultado para una foto de flanco que no se puede analizar: el front pide repetirla."""
    analysis = SidewallAnalysis(
        spec=TyreSpec(warnings=[problem, "size_not_read"]),
        condition=SidewallCondition(status="unknown", warnings=["sidewall_not_analyzed"]),
        reader="none",
    )
    return build_result(analysis, tread_received, 0.0)


def analyze_tread_photo(tread_path: Path | None, position: str | None) -> tuple[dict | None, list[str]]:
    """Mapa de calor de la foto de banda. Nunca tumba el trabajo: los fallos van a `warnings`."""
    if tread_path is None:
        return None, ["no_tread_photo"]
    problem = image_problem(tread_path)
    if problem:
        return None, [problem]
    from . import gemini
    from .sidewall import open_pil
    from .tread_ai import analyze_tread

    if not gemini.available():
        return None, ["wear_map_unavailable"]
    try:
        return analyze_tread(open_pil(tread_path), position, photo_id=tread_path.stem)
    except gemini.GeminiError:
        return None, ["wear_map_unavailable"]


def process_files(sidewall_path: Path, tread_path: Path | None,
                  position: str | None = None) -> tuple[str | None, float, dict]:
    """Flanco y banda a la vez: son dos llamadas a Gemini independientes (red), así la rueda
    tarda lo que la más lenta y no la suma de las dos."""
    from concurrent.futures import ThreadPoolExecutor

    start = time.time()
    problem = image_problem(sidewall_path)
    with ThreadPoolExecutor(max_workers=2) as pool:
        tread_future = pool.submit(analyze_tread_photo, tread_path, position)
        sidewall_future = None if problem else pool.submit(analyze_sidewall, sidewall_path)
        wear_map, tread_warnings = tread_future.result()
        analysis = sidewall_future.result() if sidewall_future else None
    tread_ok = tread_path is not None and "invalid_image" not in tread_warnings
    if analysis is None:
        result = invalid_photo_result(problem, tread_ok)
        result["wear_map"], result["tread"]["warnings"] = wear_map, tread_warnings
        return None, 0.0, result
    result = build_result(analysis, tread_ok, time.time() - start, wear_map, tread_warnings)
    return code_from_spec(analysis.spec), analysis.spec.confidence, result


def supabase_client():
    import os

    from dotenv import load_dotenv
    from supabase import ClientOptions, create_client

    load_dotenv(ENV_FILE)
    url, key = os.getenv("SUPABASE_URL", ""), os.getenv("SUPABASE_SERVICE_KEY", "")
    if not url or not key:
        sys.exit("Faltan SUPABASE_URL y SUPABASE_SERVICE_KEY en el .env local.")
    # Límites de tiempo cortos: con la red a medias, el valor por defecto (120 s + reintentos)
    # dejó el worker parado sin avisar mientras otras ruedas esperaban.
    options = ClientOptions(postgrest_client_timeout=15, storage_client_timeout=60)
    return create_client(url, key, options=options), os.getenv("TYRE_BUCKET", "tyre-images")


def download(bucket, path: str, folder: Path) -> Path:
    target = folder / Path(path).name
    target.write_bytes(bucket.download(path))
    return target


def handle_job(client, bucket_name: str, job: dict) -> None:
    bucket = client.storage.from_(bucket_name)
    print(f"→ {job['id']} {job.get('plate')} {job.get('position')}", flush=True)
    try:
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            sidewall = download(bucket, job["image_path"], folder)
            tread = download(bucket, job["tread_image_path"], folder) if job.get("tread_image_path") else None
            code, confidence, result = process_files(sidewall, tread, job.get("position"))
        done = client.rpc("complete_tyre_job", {
            "p_id": job["id"], "p_new_code": code, "p_confidence": confidence, "p_result": result,
        }).execute().data
        row = done[0] if done else {}
        print(f"  hecho en {result['seconds']} s: {code} ({result['reader']}) flanco={result['sidewall_condition']['status']}"
              f" matches={row.get('matches')}", flush=True)
    except Exception as exc:  # noqa: BLE001 — un trabajo roto no tumba el worker
        traceback.print_exc()
        try:
            client.rpc("fail_tyre_job", {"p_id": job["id"], "p_error": f"{type(exc).__name__}: {exc}"[:500]}).execute()
        except Exception:  # noqa: BLE001 — si no se puede marcar, la cola lo recupera a los 5 min
            pass


def claim_cloud_job(client, job_id: str, task_attempt: int):
    jobs = (
        client.table("tyre_jobs").update({"attempts": task_attempt + 1})
        .eq("id", job_id).eq("status", "processing").is_("claimed_at", "null")
        .eq("result->>queue", "cloud").lte("attempts", task_attempt).execute().data
    )
    return jobs[0] if jobs else None


def run(client, bucket_name: str, *, interval: float = 2.0, once: bool = False, drain: bool = False,
        idle_polls: int = 2, max_seconds: float | None = None, reconnect=None) -> int:
    """Bucle de la cola. Devuelve cuántos trabajos ha procesado.

    - normal: escucha sin parar (portátil o servicio siempre encendido).
    - once: como mucho un trabajo.
    - drain: procesa hasta que la cola lleva `idle_polls` consultas vacías seguidas o se pasa de
      `max_seconds`, y termina. Es el modo del Cloud Run Job: la API lo arranca al crear cada
      trabajo de rueda (como el job del 360)."""
    reconnect = reconnect or supabase_client
    start = time.time()
    errors, processed, idle, last_beat = 0, 0, 0, time.time()
    while True:
        try:
            jobs = client.rpc("claim_tyre_job").execute().data
            errors = 0
        except Exception as exc:  # noqa: BLE001 — sin red o Supabase caído: reintenta
            errors += 1
            print(f"  sin conexión con la cola ({type(exc).__name__}); reintento en {interval} s", flush=True)
            if errors >= RECONNECT_AFTER_ERRORS:
                client, bucket_name = reconnect()  # conexión nueva: la anterior puede quedar rota
                print("  conexión con Supabase recreada", flush=True)
                errors = 0
            jobs = []
        if jobs:
            handle_job(client, bucket_name, jobs[0])
            processed, idle = processed + 1, 0
        else:
            idle += 1
        if once:
            if not jobs:
                print("  no hay trabajos pendientes", flush=True)
            return processed
        if drain and (idle >= idle_polls or (max_seconds and time.time() - start >= max_seconds)):
            print(f"  cola vacía · {processed} trabajos procesados · fin", flush=True)
            return processed
        if time.time() - last_beat >= HEARTBEAT_SECONDS:
            print(f"  sigo escuchando · {processed} trabajos procesados · {time.strftime('%H:%M')}", flush=True)
            last_beat = time.time()
        if not jobs:
            time.sleep(interval)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Worker de neumáticos para la cola tyre_jobs")
    parser.add_argument("--once", action="store_true", help="procesa como mucho un trabajo y sale")
    parser.add_argument("--drain", action="store_true",
                        help="procesa lo pendiente y termina (modo Cloud Run Job)")
    parser.add_argument("--max-seconds", type=float, default=540,
                        help="con --drain: tiempo máximo antes de salir (el job corta a los 600 s)")
    parser.add_argument("--interval", type=float, default=2.0, help="segundos entre consultas a la cola")
    parser.add_argument("--job-id", type=UUID, help="procesa una reserva de Cloud Run")
    parser.add_argument("--local", nargs="+", type=Path, metavar="FOTO",
                        help="flanco [banda]: procesa fotos locales y muestra el resultado, sin tocar la cola")
    parser.add_argument("--position", choices=("front_left", "front_right", "rear_left", "rear_right"),
                        help="con --local: rueda, para orientar el mapa de calor de interior a exterior")
    args = parser.parse_args(argv)

    if args.local:
        code, confidence, result = process_files(args.local[0], args.local[1] if len(args.local) > 1 else None,
                                                 args.position)
        print(json.dumps({"p_new_code": code, "p_confidence": confidence, "p_result": result},
                         ensure_ascii=False, indent=2))
        return 0

    client, bucket_name = supabase_client()
    if args.job_id:
        job = claim_cloud_job(client, str(args.job_id), int(os.getenv("CLOUD_RUN_TASK_ATTEMPT", "0")))
        if job:
            handle_job(client, bucket_name, job)
        return 0
    print(f"{WORKER_NAME} escuchando tyre_jobs…", flush=True)
    run(client, bucket_name, interval=args.interval, once=args.once, drain=args.drain,
        max_seconds=args.max_seconds if args.drain else None)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
