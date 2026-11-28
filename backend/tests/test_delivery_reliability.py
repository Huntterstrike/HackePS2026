"""Fiabilidad del envío por n8n (sin red): reintentos, `sending` atascado y avisos de envíos anteriores."""

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app import config, delivery


def response(status):
    return httpx.Response(status, request=httpx.Request("POST", "https://n8n.example/webhook"))


@pytest.fixture
def n8n(monkeypatch):
    monkeypatch.setattr(config, "N8N_WEBHOOK_URL", "https://n8n.example/webhook")
    monkeypatch.setattr(config, "N8N_SECRET", "secret")
    monkeypatch.setattr(delivery, "set_delivery", MagicMock())


def test_retries_5xx_then_succeeds(n8n):
    sleeps = []
    with patch.object(delivery.httpx, "post", side_effect=[response(502), response(503), response(200)]) as post:
        assert delivery.post_webhook({}, "insp", "a1", sleep=sleeps.append) == 3
    assert post.call_count == 3
    assert sleeps == [2, 10]


def test_network_error_retries_until_the_end(n8n):
    sleeps = []
    with patch.object(delivery.httpx, "post", side_effect=httpx.ConnectError("down")) as post:
        with pytest.raises(httpx.ConnectError) as error:
            delivery.post_webhook({}, "insp", "a1", sleep=sleeps.append)
    assert post.call_count == 4 and sleeps == [2, 10, 30]
    assert error.value.attempts == 4


def test_4xx_is_not_retried(n8n):
    with patch.object(delivery.httpx, "post", return_value=response(403)) as post:
        with pytest.raises(httpx.HTTPStatusError) as error:
            delivery.post_webhook({}, "insp", "a1", sleep=lambda _: None)
    assert post.call_count == 1 and error.value.attempts == 1


def test_stale_sending_is_shown_as_timeout():
    old = (datetime.now(timezone.utc) - timedelta(minutes=11)).isoformat()
    fresh = datetime.now(timezone.utc).isoformat()
    assert delivery.effective_delivery({"status": "sending", "updated_at": old}) == {
        "status": "send_failed", "updated_at": old, "error": "timeout"}
    assert delivery.effective_delivery({"status": "sending", "updated_at": fresh})["status"] == "sending"
    assert delivery.effective_delivery(None) is None


def test_stale_sending_can_be_relaunched():
    old = (datetime.now(timezone.utc) - timedelta(minutes=11)).isoformat()
    row = {"id": "insp", "delivery": {"status": "sending", "updated_at": old}}
    background = MagicMock()
    with patch.object(delivery, "db") as database:
        claim = database.return_value.table.return_value.update.return_value.eq.return_value.eq.return_value
        claim.execute.return_value.data = [{"id": "insp"}]
        pending = delivery.request_delivery(row, background)
    assert pending["status"] == "sending" and pending["attempt"]
    background.add_task.assert_called_once()


def callback(body, current):
    from backend.main import app

    with patch.object(delivery, "db") as database, patch.object(config, "N8N_SECRET", "secret"), \
            patch.object(config, "REQUIRE_AUTH0", False):
        table = database.return_value.table.return_value
        table.select.return_value.eq.return_value.execute.return_value.data = [{"id": "x", "delivery": current}]
        reply = TestClient(app).post("/api/v1/inspections/00000000-0000-0000-0000-000000000001/delivery",
                                     json=body, headers={"X-Rodi-Secret": "secret"})
        return reply, table.update


def test_callback_from_an_older_attempt_is_ignored():
    reply, update = callback({"status": "failed", "delivery_attempt": "old"}, {"status": "sending", "attempt": "new"})
    assert reply.status_code == 200 and reply.json()["ignored"] is True
    update.assert_not_called()


def test_callback_of_the_current_attempt_is_saved():
    reply, update = callback({"status": "sent", "channel": "email", "delivery_attempt": "new"},
                             {"status": "sending", "attempt": "new", "attempts": 1})
    assert reply.status_code == 200 and reply.json()["status"] == "sent" and reply.json()["attempt"] == "new"
    update.assert_called_once()


def test_callback_without_attempt_still_works():  # workflow de n8n anterior
    reply, update = callback({"status": "sent"}, {"status": "sending", "attempt": "new"})
    assert reply.json()["status"] == "sent"
    update.assert_called_once()
