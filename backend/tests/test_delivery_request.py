from unittest.mock import MagicMock, patch

from backend.app import delivery


def test_email_button_claims_dispatch_once():
    row = {"id": "inspection", "delivery": None}
    background = MagicMock()
    with patch.object(delivery, "db") as database:
        table = database.return_value.table.return_value
        claim = table.update.return_value.eq.return_value.is_.return_value
        claim.execute.return_value.data = [{"id": row["id"]}]
        pending = delivery.request_delivery(row, background, email_only=True)

    assert pending["status"] == "sending"
    background.add_task.assert_called_once_with(delivery.send_report, "inspection", email_only=True,
                                                attempt=pending["attempt"])


def test_email_button_does_not_queue_if_another_request_won():
    row = {"id": "inspection", "delivery": None}
    background = MagicMock()
    with patch.object(delivery, "db") as database:
        table = database.return_value.table.return_value
        table.update.return_value.eq.return_value.is_.return_value.execute.return_value.data = []
        table.select.return_value.eq.return_value.execute.return_value.data = [{"delivery": {"status": "sending"}}]
        assert delivery.request_delivery(row, background, email_only=True)["status"] == "sending"

    background.add_task.assert_not_called()


def test_email_payload_uses_the_saved_address_and_skips_telegram():
    inspection = {
        "id": "inspection", "plate": "QA", "report_token": "token",
        "report": {"vehicle": {}, "summary": {}, "tyres": [], "damages": []},
    }
    vehicle = {"owner_name": "Client", "owner_email": "recipient@example.invalid",
               "owner_phone": None, "owner_telegram_chat_id": "123"}
    payload = delivery.build_payload(inspection, vehicle, email_only=True)
    assert payload["customer"]["email"] == "recipient@example.invalid"
    assert payload["customer"]["telegram_chat_id"] is None
