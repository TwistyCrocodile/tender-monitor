from __future__ import annotations

import logging
from urllib.parse import parse_qsl, urljoin
from typing import Any

import httpx

from src.procurement_monitor.clients.base import TenderClient
from src.procurement_monitor.config import Settings
from src.procurement_monitor.keywords import MONITORED_CUSTOMERS
from src.procurement_monitor.models import Tender
from src.procurement_monitor.parsers.goszakup_html import GoszakupHtmlParser
from src.procurement_monitor.utils.matching import match_monitored_customer


logger = logging.getLogger(__name__)


class GoszakupClient(TenderClient):
    source_name = "goszakup.gov.kz"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.http = httpx.Client(timeout=30.0, follow_redirects=True)
        self.html_parser = GoszakupHtmlParser()
        self._configuration_warning_logged = False

    def search(self, keyword: str) -> list[Tender]:
        if self.settings.goszakup_mode == "api":
            if not self.settings.goszakup_api_token:
                self._log_missing_api_config()
                if self.settings.goszakup_html_fallback_enabled:
                    return self._search_html(keyword)
                return []
            return self._search_api(keyword)

        if self.settings.goszakup_mode == "html":
            return self._search_html(keyword)

        logger.warning("Unknown GOSZAKUP_MODE=%s. Use 'html' or 'api'.", self.settings.goszakup_mode)
        return []

    def search_customer(self, keyword: str) -> list[Tender]:
        if self.settings.goszakup_mode == "api":
            return self.search(keyword)
        return self._search_html_customer(keyword)

    def debug_search(self, keyword: str) -> dict[str, Any]:
        if self.settings.goszakup_mode == "api":
            if not self.settings.goszakup_api_token:
                self._log_missing_api_config()
                return {
                    "mode": "api",
                    "keyword": keyword,
                    "error": "GOSZAKUP_API_TOKEN is missing",
                    "items": [],
                }
            payload = self._fetch_api_payload(keyword)
            return {
                "mode": "api",
                "keyword": keyword,
                "request": payload["request"],
                "raw_response": payload["raw_response"],
                "mapped_items": [tender.to_row() for tender in payload["mapped_items"]],
            }

        payload = self._fetch_html_payload(keyword)
        return {
            "mode": "html",
            "keyword": keyword,
            "request": payload["request"],
            "raw_items": payload["raw_items"],
            "mapped_items": [tender.to_row() for tender in payload["mapped_items"]],
        }

    def close(self) -> None:
        self.http.close()

    def _search_api(self, keyword: str) -> list[Tender]:
        return self._fetch_api_payload(keyword)["mapped_items"]

    def _fetch_api_payload(self, keyword: str) -> dict[str, Any]:
        url = f"{self.settings.goszakup_api_base_url.rstrip('/')}/{self.settings.goszakup_api_announce_path.lstrip('/')}"
        headers = {"Authorization": f"Bearer {self.settings.goszakup_api_token}"}
        params = self._api_params()

        logger.info("Searching goszakup OWS API for keyword: %s", keyword)
        raw_pages: list[dict[str, Any]] = []
        items: list[dict[str, Any]] = []
        next_url: str | None = url
        next_params: dict[str, str | int] | None = params

        for _ in range(max(1, self.settings.goszakup_api_page_limit)):
            if not next_url:
                break

            response = self.http.get(next_url, headers=headers, params=next_params)
            if response.status_code in {401, 403}:
                raise RuntimeError(
                    "Goszakup OWS API rejected the request. Check GOSZAKUP_API_TOKEN in .env."
                )
            response.raise_for_status()

            payload = response.json()
            if not isinstance(payload, dict):
                break

            raw_pages.append(payload)
            page_items = payload.get("items", [])
            if isinstance(page_items, list):
                items.extend(item for item in page_items if isinstance(item, dict))

            next_page = payload.get("next_page")
            next_url = urljoin(self.settings.goszakup_api_base_url, next_page) if next_page else None
            next_params = None

        mapped_items = self._parse_api_items(items, keyword)
        return {
            "request": {
                "url": url,
                "params": params,
                "page_limit": self.settings.goszakup_api_page_limit,
            },
            "raw_response": raw_pages[0] if raw_pages else {"items": []},
            "mapped_items": mapped_items,
        }

    def _parse_api_items(self, items: list[dict[str, Any]], keyword: str) -> list[Tender]:
        tenders: list[Tender] = []

        for item in items:
            title = str(_first_present(item, ["name_ru", "name_kz", "name"]) or "")
            customer = _first_present(item, ["customer_name_ru", "customer_name"])
            organizer = _first_present(item, ["org_name_ru", "org_name"])
            customer_bin = _first_present(item, ["customer_bin"])
            organizer_bin = _first_present(item, ["org_bin"])
            customer_match = _first_monitored_customer_match(
                customer_name=str(customer) if customer is not None else None,
                organizer_name=str(organizer) if organizer is not None else None,
                customer_bin=str(customer_bin) if customer_bin is not None else None,
                organizer_bin=str(organizer_bin) if organizer_bin is not None else None,
                fallback_text=title,
            )
            if keyword.casefold() not in title.casefold() and customer_match is None:
                continue

            announce_id = _first_present(item, ["id", "trd_buy_id"])
            purchase_number = _first_present(item, ["number_anno", "trd_buy_number_anno", "lot_number", "id"])
            tender_url = _first_present(item, ["url", "web_url", "href"]) or _announce_url(announce_id)
            display_customer = customer or organizer
            if not display_customer:
                display_customer = f"BIN {customer_bin or organizer_bin}" if customer_bin or organizer_bin else None

            tenders.append(
                Tender(
                    source=self.source_name,
                    tender_title=title,
                    tender_url=str(tender_url),
                    purchase_number=str(purchase_number) if purchase_number is not None else None,
                    customer=str(display_customer) if display_customer is not None else None,
                    customer_bin=str(customer_bin) if customer_bin is not None else None,
                    organizer_bin=str(organizer_bin) if organizer_bin is not None else None,
                    region=_first_present(item, ["region", "region_name", "kato_name"]),
                    amount=_first_present(item, ["total_sum", "amount", "sum"]),
                    application_deadline=_first_present(item, ["end_date", "repeat_end_date", "application_deadline"]),
                    matched_keyword=keyword,
                    matched_customer_keyword=customer_match.reason if customer_match else None,
                )
            )

        return tenders

    def _search_html(self, keyword: str) -> list[Tender]:
        return self._fetch_html_payload(keyword)["mapped_items"]

    def _fetch_html_payload(self, keyword: str) -> dict[str, Any]:
        logger.info("Searching goszakup public HTML for keyword: %s", keyword)
        response = self.http.get(
            self.settings.goszakup_html_announce_search_url,
            params={"filter[name]": keyword},
        )
        response.raise_for_status()
        tenders, raw_items = self.html_parser.parse_announce(response.text, keyword, self.source_name)
        _annotate_monitored_customer_matches(tenders)
        return {
            "request": {
                "url": str(response.url),
                "params": {"filter[name]": keyword},
            },
            "raw_items": raw_items,
            "mapped_items": tenders,
        }

    def _search_html_customer(self, keyword: str) -> list[Tender]:
        tenders: list[Tender] = []
        for params in [
            {"filter[customer]": keyword},
            {"filter[organizer]": keyword},
            {"filter[org_name]": keyword},
            {"filter[org_bin]": keyword},
            {"filter[name]": keyword},
        ]:
            try:
                response = self.http.get(self.settings.goszakup_html_announce_search_url, params=params)
                response.raise_for_status()
            except Exception:
                logger.warning("Goszakup customer search failed for params=%s", params)
                continue
            parsed, _raw_items = self.html_parser.parse_announce(response.text, keyword, self.source_name)
            _annotate_monitored_customer_matches(parsed)
            tenders.extend(tender for tender in parsed if tender.matched_customer_keyword)
        return tenders

    def _api_params(self) -> dict[str, str | int]:
        params: dict[str, str | int] = {}
        if self.settings.goszakup_api_extra_params:
            params.update(dict(parse_qsl(self.settings.goszakup_api_extra_params, keep_blank_values=True)))
        return params

    def _log_missing_api_config(self) -> None:
        if self._configuration_warning_logged:
            return
        logger.warning(
            "Goszakup OWS API mode requires GOSZAKUP_API_TOKEN in .env. "
            "Get a token from Kazakhstan Ministry of Finance for unified services access, "
            "or set GOSZAKUP_MODE=html for public website search."
        )
        self._configuration_warning_logged = True


def _first_present(item: dict[str, Any], keys: list[str]) -> Any:
    for key in keys:
        value = item.get(key)
        if value not in (None, ""):
            return value
    return None


def _announce_url(announce_id: Any) -> str:
    if announce_id in (None, ""):
        return ""
    return f"https://goszakup.gov.kz/ru/announce/index/{announce_id}"


def _first_monitored_customer_match(
    *,
    customer_name: str | None = None,
    organizer_name: str | None = None,
    customer_bin: str | None = None,
    organizer_bin: str | None = None,
    fallback_text: str | None = None,
):
    for customer in MONITORED_CUSTOMERS:
        match = match_monitored_customer(
            customer,
            customer_name=customer_name,
            organizer_name=organizer_name,
            customer_bin=customer_bin,
            organizer_bin=organizer_bin,
            fallback_text=fallback_text,
        )
        if match:
            return match
    return None


def _annotate_monitored_customer_matches(tenders: list[Tender]) -> None:
    for tender in tenders:
        match = _first_monitored_customer_match(
            organizer_name=tender.customer,
            customer_bin=tender.customer_bin,
            organizer_bin=tender.organizer_bin,
            fallback_text=tender.tender_title,
        )
        if match:
            tender.matched_customer_keyword = tender.matched_customer_keyword or match.reason
