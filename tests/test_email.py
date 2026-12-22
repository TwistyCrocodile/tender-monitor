from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.procurement_monitor.notifications.email import (
    EmailSettings,
    load_email_settings,
    send_email,
)


class _FakeSMTP:
    messages: list[object] = []

    def __init__(self, host: str, port: int, timeout: int) -> None:
        self.host = host
        self.port = port
        self.timeout = timeout

    def __enter__(self) -> "_FakeSMTP":
        return self

    def __exit__(self, *args: object) -> None:
        pass

    def starttls(self) -> None:
        pass

    def login(self, user: str, password: str) -> None:
        pass

    def send_message(self, message: object) -> None:
        self.messages.append(message)


class EmailRecipientsTest(unittest.TestCase):
    def setUp(self) -> None:
        _FakeSMTP.messages = []

    def test_single_recipient_remains_supported(self) -> None:
        with patch.dict(os.environ, _email_environment("one@example.com"), clear=False):
            settings = load_email_settings()

        self.assertEqual(settings.to_addresses, ("one@example.com",))
        self.assertEqual(settings.recipients_display, "one@example.com")

    def test_multiple_recipients_receive_same_message_and_attachment(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            attachment = Path(temp_dir) / "tenders.xlsx"
            attachment.write_bytes(b"test excel bytes")
            settings = EmailSettings(
                host="smtp.example.com",
                port=587,
                user="sender@example.com",
                password="not-a-real-password",
                to_address="one@example.com, two@example.com",
                from_address="sender@example.com",
            )

            with patch("src.procurement_monitor.notifications.email.smtplib.SMTP", _FakeSMTP):
                send_email(settings, "Subject", "Body", attachment)

        self.assertEqual(len(_FakeSMTP.messages), 1)
        message = _FakeSMTP.messages[0]
        self.assertEqual(message["To"], "one@example.com, two@example.com")
        self.assertEqual(message.get_payload()[1].get_payload(decode=True), b"test excel bytes")
        self.assertEqual(message.get_payload()[1].get_filename(), "tenders.xlsx")


def _email_environment(to: str) -> dict[str, str]:
    return {
        "EMAIL_HOST": "smtp.example.com",
        "EMAIL_PORT": "587",
        "EMAIL_USER": "sender@example.com",
        "EMAIL_PASSWORD": "not-a-real-password",
        "EMAIL_TO": to,
        "EMAIL_FROM": "sender@example.com",
    }


if __name__ == "__main__":
    unittest.main()
