"""Arranque del Cloud Run Job del worker de neumáticos al crear un trabajo."""

import sys
import types

from backend.app import config, tyres


def test_sin_tyre_job_no_hace_nada(monkeypatch):
    monkeypatch.setattr(config, "TYRE_JOB", "")
    monkeypatch.setitem(sys.modules, "google.auth", None)  # si lo importara, fallaría
    tyres.launch_tyre_worker()


def test_con_tyre_job_llama_a_cloud_run(monkeypatch):
    calls = []

    class Session:
        def __init__(self, credentials):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def post(self, url, json, timeout):
            calls.append(url)
            return types.SimpleNamespace(raise_for_status=lambda: None)

    google = types.ModuleType("google")
    auth = types.ModuleType("google.auth")
    auth.default = lambda scopes: ("credenciales", "proyecto")
    google.auth = auth  # `import google.auth` lo busca como atributo del paquete
    requests_mod = types.ModuleType("google.auth.transport.requests")
    requests_mod.AuthorizedSession = Session
    monkeypatch.setitem(sys.modules, "google", google)
    monkeypatch.setitem(sys.modules, "google.auth", auth)
    monkeypatch.setitem(sys.modules, "google.auth.transport", types.ModuleType("google.auth.transport"))
    monkeypatch.setitem(sys.modules, "google.auth.transport.requests", requests_mod)
    monkeypatch.setattr(config, "TYRE_JOB", "projects/p/locations/europe-west1/jobs/rodi-tyre-worker")
    tyres.launch_tyre_worker()
    assert calls == ["https://run.googleapis.com/v2/projects/p/locations/europe-west1/jobs/rodi-tyre-worker:run"]


def test_si_cloud_run_falla_la_subida_sigue(monkeypatch, capsys):
    auth = types.ModuleType("google.auth")

    def boom(scopes):
        raise RuntimeError("sin credenciales")

    auth.default = boom
    monkeypatch.setitem(sys.modules, "google.auth", auth)
    monkeypatch.setitem(sys.modules, "google.auth.transport.requests", types.ModuleType("x"))
    monkeypatch.setattr(config, "TYRE_JOB", "projects/p/locations/r/jobs/j")
    tyres.launch_tyre_worker()  # no lanza
    assert "No se pudo arrancar" in capsys.readouterr().out


def test_cloud_worker_claims_only_its_unclaimed_reservation():
    from unittest.mock import MagicMock
    from ai.tyres.worker import claim_cloud_job

    table = MagicMock()
    client = MagicMock()
    client.table.return_value = table
    claim = table.update.return_value.eq.return_value.eq.return_value.is_.return_value.eq.return_value.lte.return_value
    claim.execute.return_value.data = [{"id": "job-id"}]

    assert claim_cloud_job(client, "job-id", 1) == {"id": "job-id"}
    table.update.assert_called_once_with({"attempts": 2})
    table.update.return_value.eq.assert_called_once_with("id", "job-id")
    table.update.return_value.eq.return_value.eq.return_value.is_.assert_called_once_with("claimed_at", "null")
