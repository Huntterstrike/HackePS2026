"""Worker falso de neumáticos: simula el servicio de visión de Eric contra la cola real.

    .venv\\Scripts\\python.exe -m backend.tools.fake_worker            # repite el código anterior
    .venv\\Scripts\\python.exe -m backend.tools.fake_worker --mismatch # devuelve otro código

Es el mismo ciclo que debe implementar el worker real (ver docs/CONTRATO.md).
"""

import argparse
import time

from ai.tyres.mock import mock_tread_measurements, mock_tyre_spec
from backend.app import config
from backend.app.db import get_client


def process(job, mismatch):
    bucket = get_client().storage.from_(config.TYRE_BUCKET)
    image = bucket.download(job["image_path"])  # flanco (o la foto única de /tyres/scans)
    tread = bucket.download(job["tread_image_path"]) if job.get("tread_image_path") else b""  # banda
    spec = mock_tyre_spec()
    new_code = spec["raw_text"] if mismatch or not job["previous_code"] else job["previous_code"]
    spec["raw_text"] = new_code
    return {
        "p_new_code": new_code,
        "p_confidence": spec["confidence"],
        # Forma que lee el backend v2: spec (TyreSpec) y depth (tres zonas en mm).
        "p_result": {
            "spec": spec,
            "depth": mock_tread_measurements(job["position"]),
            "image_bytes": len(image),
            "tread_bytes": len(tread),
            "worker": "fake",
        },
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mismatch", action="store_true", help="devuelve un código distinto")
    parser.add_argument("--interval", type=float, default=2.0, help="segundos entre polls")
    args = parser.parse_args()
    client = get_client()
    print("fake_worker escuchando tyre_jobs…")
    while True:
        try:
            jobs = client.rpc("claim_tyre_job").execute().data
        except Exception as exc:  # noqa: BLE001 — sin red o Supabase caído: reintenta, no se cae en plena demo
            print(f"  sin conexión con la cola ({exc}); reintento en {args.interval} s")
            time.sleep(args.interval)
            continue
        if not jobs:
            time.sleep(args.interval)
            continue
        job = jobs[0]
        print(f"→ {job['id']} {job['plate']} {job['position']}")
        try:
            done = client.rpc("complete_tyre_job", {"p_id": job["id"], **process(job, args.mismatch)}).execute().data
            print(f"  done: {done[0]['new_code']} matches={done[0]['matches']}")
        except Exception as exc:  # noqa: BLE001 — cualquier fallo marca el trabajo como failed
            print(f"  failed: {exc}")
            try:
                client.rpc("fail_tyre_job", {"p_id": job["id"], "p_error": str(exc)}).execute()
            except Exception:  # noqa: BLE001 — si tampoco se puede marcar, la cola lo recupera a los 5 min
                pass


if __name__ == "__main__":
    main()
