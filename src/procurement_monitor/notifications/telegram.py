from __future__ import annotations

import logging
from collections import Counter
from datetime import date
from pathlib import Path

import httpx

from src.procurement_monitor.models import Tender


logger = logging.getLogger(__name__)


SOURCE_LABELS = {
    "goszakup.gov.kz": "goszakup",
    "meks.zakup.sk.kz": "meks",
}


class TelegramNotifier:
    def __init__(self, bot_token: str | None, chat_id: str | None, retries: int = 3) -> None:
        self.bot_token = bot_token
        self.chat_id = chat_id
        self.retries = retries
        self.base_url = f"https://api.telegram.org/bot{bot_token}" if bot_token else ""

    def is_configured(self) -> bool:
        return bool(self.bot_token and self.chat_id)

    def notify_run_finished(self, new_tenders: list[Tender], excel_path: Path, run_date: date) -> None:
        if not self.is_configured():
            logger.warning("Telegram is not configured. Set BOT_TOKEN and CHAT_ID in .env.")
            return

        if new_tenders:
            message = _new_tenders_message(new_tenders, run_date)
            if self._send_message(message):
                self._send_document(excel_path, caption="Excel file attached below.")
            return

        self._send_message("✅ Procurement Monitor\n\nNo new tenders today.")

    def send_test_message(self) -> bool:
        if not self.is_configured():
            logger.warning("Telegram is not configured. Set BOT_TOKEN and CHAT_ID in .env.")
            return False
        return self._send_message("Telegram integration works.")

    def _send_message(self, text: str) -> bool:
        return self._request(
            method="sendMessage",
            data={
                "chat_id": self.chat_id,
                "text": text,
            },
        )

    def _send_document(self, path: Path, caption: str | None = None) -> bool:
        if not path.exists():
            logger.warning("Telegram document was not sent because file does not exist: %s", path)
            return False

        data = {"chat_id": self.chat_id}
        if caption:
            data["caption"] = caption

        url = f"{self.base_url}/sendDocument"
        for attempt in range(1, self.retries + 1):
            try:
                logger.info("Telegram request method=sendDocument attempt=%s", attempt)
                with path.open("rb") as file:
                    with httpx.Client(timeout=60.0) as client:
                        response = client.post(
                            url,
                            data=data,
                            files={"document": (path.name, file)},
                        )
                logger.info("Telegram response method=sendDocument status=%s", response.status_code)

                if response.is_success:
                    return True

                logger.warning(
                    "Telegram request failed method=sendDocument attempt=%s status=%s body=%s",
                    attempt,
                    response.status_code,
                    response.text[:500],
                )
            except Exception as exc:
                logger.warning(
                    "Telegram request error method=sendDocument attempt=%s error=%s",
                    attempt,
                    exc,
                )

        logger.warning("Telegram request failed after %s attempts: sendDocument", self.retries)
        return False

    def _request(self, method: str, data: dict[str, object]) -> bool:
        url = f"{self.base_url}/{method}"

        for attempt in range(1, self.retries + 1):
            try:
                logger.info("Telegram request method=%s attempt=%s", method, attempt)
                with httpx.Client(timeout=60.0) as client:
                    response = client.post(url, data=data)
                logger.info("Telegram response method=%s status=%s", method, response.status_code)

                if response.is_success:
                    return True

                logger.warning(
                    "Telegram request failed method=%s attempt=%s status=%s body=%s",
                    method,
                    attempt,
                    response.status_code,
                    response.text[:500],
                )
            except Exception as exc:
                logger.warning(
                    "Telegram request error method=%s attempt=%s error=%s",
                    method,
                    attempt,
                    exc,
                )

        logger.warning("Telegram request failed after %s attempts: %s", self.retries, method)
        return False


def _new_tenders_message(new_tenders: list[Tender], run_date: date) -> str:
    counts = Counter(tender.source for tender in new_tenders)
    source_lines = []
    for source, label in SOURCE_LABELS.items():
        source_lines.append(f"{label}: {counts.get(source, 0)}")

    for source in sorted(set(counts) - set(SOURCE_LABELS)):
        source_lines.append(f"{source}: {counts[source]}")

    sources = "\n".join(source_lines)
    return (
        "✅ Procurement Monitor\n\n"
        "Found:\n"
        f"{len(new_tenders)} new tenders\n\n"
        "Sources:\n"
        f"{sources}\n\n"
        "Date:\n"
        f"{run_date.isoformat()}\n\n"
        "Excel file attached below."
    )
