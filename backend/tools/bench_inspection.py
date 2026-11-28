"""Mide GET /vehicles/{plate}/inspection y GET /inspections contra Supabase real.

    .venv\\Scripts\\python.exe -m backend.tools.bench_inspection 1234ABC 1234XYZ [-n 20]

Por cada ruta: p50/p95 en ms, peticiones HTTP a Supabase por llamada (PostgREST + Storage) y bytes de
la respuesta. Corre la app en el proceso (TestClient), sin Auth0, así que no mide la red hasta la API.
"""

import argparse
import os
import statistics
import time
from collections import Counter

os.environ.pop("REQUIRE_AUTH0", None)  # en local no hay token: se mide solo el backend

import httpx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from backend.app import config  # noqa: E402

config.REQUIRE_AUTH0 = False
from backend.main import app  # noqa: E402

calls: Counter = Counter()
_send = httpx.Client.send


def counting_send(self, request, *args, **kwargs):
    if config.SUPABASE_URL and str(request.url).startswith(config.SUPABASE_URL):
        kind = "storage" if "/storage/v1/" in request.url.path else "rest"
        calls[kind] += 1
    return _send(self, request, *args, **kwargs)


httpx.Client.send = counting_send


def bench(client: TestClient, path: str, n: int) -> dict:
    client.get(path)  # calienta conexiones y cachés
    times, sizes, per_call = [], [], []
    for _ in range(n):
        calls.clear()
        start = time.perf_counter()
        response = client.get(path)
        times.append((time.perf_counter() - start) * 1000)
        sizes.append(len(response.content))
        per_call.append(dict(calls))
        if response.status_code not in (200, 304):
            raise SystemExit(f"{path}: HTTP {response.status_code} {response.text[:200]}")
    times.sort()
    return {
        "path": path,
        "p50_ms": round(statistics.median(times)),
        "p95_ms": round(times[max(0, int(len(times) * 0.95) - 1)]),
        "rest": max(c.get("rest", 0) for c in per_call),
        "storage": max(c.get("storage", 0) for c in per_call),
        "bytes": max(sizes),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("plates", nargs="*", default=["1234ABC", "1234XYZ"])
    parser.add_argument("-n", type=int, default=20)
    parser.add_argument("--dump", help="carpeta donde guardar el JSON de cada ruta (para comparar antes/después)")
    args = parser.parse_args()
    with TestClient(app) as client:
        paths = [f"/api/v1/vehicles/{plate}/inspection" for plate in args.plates] + ["/api/v1/inspections"]
        if args.dump:
            from pathlib import Path

            folder = Path(args.dump)
            folder.mkdir(parents=True, exist_ok=True)
            for path in paths:
                name = path.strip("/").replace("/", "_") + ".json"
                (folder / name).write_bytes(client.get(path).content)
        print(f"{'ruta':45} {'p50':>6} {'p95':>6} {'rest':>5} {'stor':>5} {'bytes':>8}")
        for path in paths:
            r = bench(client, path, args.n)
            print(f"{r['path']:45} {r['p50_ms']:>6} {r['p95_ms']:>6} {r['rest']:>5} {r['storage']:>5} {r['bytes']:>8}")


if __name__ == "__main__":
    main()
