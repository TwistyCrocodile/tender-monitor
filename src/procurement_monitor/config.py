from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    log_level: str
    output_dir: Path
    history_file: Path
    bot_token: str | None
    chat_id: str | None
    goszakup_mode: str
    goszakup_api_token: str | None
    goszakup_api_base_url: str
    goszakup_api_announce_path: str
    goszakup_api_page_limit: int
    goszakup_api_extra_params: str | None
    goszakup_html_fallback_enabled: bool
    goszakup_html_announce_search_url: str
    goszakup_html_lots_search_url: str
    meks_enabled: bool
    meks_base_url: str
    meks_public_announcement_path: str
    meks_page_size: int
    meks_page_limit: int
    meks_statuses: str | None
    zakup_sk_enabled: bool
    zakup_sk_base_url: str
    zakup_sk_search_path: str
    zakup_sk_page_size: int
    zakup_sk_page_limit: int
    zakup_sk_detail_enabled: bool
    zakup_sk_chrome_fallback_enabled: bool
    zakup_sk_chrome_binary: str
    eurasiantech_enabled: bool
    eurasiantech_base_url: str
    eurasiantech_purchases_path: str
    eurasiantech_page_size: int
    eurasiantech_page_limit: int


def load_settings() -> Settings:
    load_dotenv(PROJECT_ROOT / ".env")

    output_dir = Path(os.getenv("OUTPUT_DIR", "output"))
    if not output_dir.is_absolute():
        output_dir = PROJECT_ROOT / output_dir

    history_file = Path(os.getenv("HISTORY_FILE", "data/seen_tenders.json"))
    if not history_file.is_absolute():
        history_file = PROJECT_ROOT / history_file

    return Settings(
        log_level=os.getenv("LOG_LEVEL", "INFO"),
        output_dir=output_dir,
        history_file=history_file,
        bot_token=_empty_to_none(os.getenv("BOT_TOKEN")),
        chat_id=_empty_to_none(os.getenv("CHAT_ID")),
        goszakup_mode=os.getenv("GOSZAKUP_MODE", "html").strip().lower(),
        goszakup_api_token=_empty_to_none(os.getenv("GOSZAKUP_API_TOKEN")),
        goszakup_api_base_url=os.getenv("GOSZAKUP_API_BASE_URL", "https://ows.goszakup.gov.kz"),
        goszakup_api_announce_path=os.getenv("GOSZAKUP_API_ANNOUNCE_PATH", "/trd-buy/all"),
        goszakup_api_page_limit=int(os.getenv("GOSZAKUP_API_PAGE_LIMIT", "1")),
        goszakup_api_extra_params=_empty_to_none(os.getenv("GOSZAKUP_API_EXTRA_PARAMS")),
        goszakup_html_fallback_enabled=_as_bool(os.getenv("GOSZAKUP_HTML_FALLBACK_ENABLED", "false")),
        goszakup_html_announce_search_url=os.getenv(
            "GOSZAKUP_HTML_ANNOUNCE_SEARCH_URL",
            "https://goszakup.gov.kz/ru/search/announce",
        ),
        goszakup_html_lots_search_url=os.getenv(
            "GOSZAKUP_HTML_LOTS_SEARCH_URL",
            "https://goszakup.gov.kz/ru/search/lots",
        ),
        meks_enabled=_as_bool(os.getenv("MEKS_ENABLED", "true")),
        meks_base_url=os.getenv("MEKS_BASE_URL", "https://meks.zakup.sk.kz"),
        meks_public_announcement_path=os.getenv(
            "MEKS_PUBLIC_ANNOUNCEMENT_PATH",
            "/api/pub/application-announcement-311/list",
        ),
        meks_page_size=int(os.getenv("MEKS_PAGE_SIZE", "20")),
        meks_page_limit=int(os.getenv("MEKS_PAGE_LIMIT", "1")),
        meks_statuses=_empty_to_none(os.getenv("MEKS_STATUSES")),
        zakup_sk_enabled=_as_bool(os.getenv("ZAKUP_SK_ENABLED", "true")),
        zakup_sk_base_url=os.getenv("ZAKUP_SK_BASE_URL", "https://zakup.sk.kz"),
        zakup_sk_search_path=os.getenv("ZAKUP_SK_SEARCH_PATH", "/eprocsearch/api/external/4dv3rts/filter"),
        zakup_sk_page_size=int(os.getenv("ZAKUP_SK_PAGE_SIZE", "10")),
        zakup_sk_page_limit=int(os.getenv("ZAKUP_SK_PAGE_LIMIT", "1")),
        zakup_sk_detail_enabled=_as_bool(os.getenv("ZAKUP_SK_DETAIL_ENABLED", "true")),
        zakup_sk_chrome_fallback_enabled=_as_bool(os.getenv("ZAKUP_SK_CHROME_FALLBACK_ENABLED", "true")),
        zakup_sk_chrome_binary=os.getenv("ZAKUP_SK_CHROME_BINARY", "google-chrome"),
        eurasiantech_enabled=_as_bool(os.getenv("EURASIANTECH_ENABLED", "true")),
        eurasiantech_base_url=os.getenv("EURASIANTECH_BASE_URL", "https://eurasiantech-tender.kz"),
        eurasiantech_purchases_path=os.getenv("EURASIANTECH_PURCHASES_PATH", "/Home/Purchases"),
        eurasiantech_page_size=int(os.getenv("EURASIANTECH_PAGE_SIZE", "20")),
        eurasiantech_page_limit=int(os.getenv("EURASIANTECH_PAGE_LIMIT", "1")),
    )


def _empty_to_none(value: str | None) -> str | None:
    if value is None or not value.strip():
        return None
    return value.strip()


def _as_bool(value: str) -> bool:
    return value.strip().lower() in {"1", "true", "yes", "y", "on"}
