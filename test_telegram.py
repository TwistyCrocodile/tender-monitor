from __future__ import annotations

import logging

from src.procurement_monitor.config import load_settings
from src.procurement_monitor.logging_config import configure_logging
from src.procurement_monitor.notifications.telegram import TelegramNotifier


def main() -> int:
    settings = load_settings()
    configure_logging(settings.log_level)
    logger = logging.getLogger(__name__)

    notifier = TelegramNotifier(settings.bot_token, settings.chat_id)
    if notifier.send_test_message():
        print("Telegram test message sent.")
        return 0

    logger.warning("Telegram test message was not sent.")
    print("Telegram test message was not sent. Check BOT_TOKEN and CHAT_ID in .env.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
