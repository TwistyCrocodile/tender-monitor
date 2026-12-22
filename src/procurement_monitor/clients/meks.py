from __future__ import annotations

import logging
from typing import Any
from urllib.parse import urljoin

import httpx

from src.procurement_monitor.clients.base import TenderClient
from src.procurement_monitor.config import Settings
from src.procurement_monitor.keywords import MONITORED_CUSTOMERS
from src.procurement_monitor.models import Tender
from src.procurement_monitor.utils.matching import match_monitored_customer


logger = logging.getLogger(__name__)


class MeksClient(TenderClient):
    source_name = "meks.zakup.sk.kz"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.http = httpx.Client(
            timeout=30.0,
            follow_redirects=True,
            headers={
                "Accept": "application/json, text/plain, */*",
                "Referer": f"{self.settings.meks_base_url.rstrip('/')}/board",
                "User-Agent": "Mozilla/5.0 (compatible; tender-monitor/0.1)",
            },
        )

    def search(self, keyword: str) -> list[Tender]:
        payload = self._fetch_payload(keyword)
        return payload["mapped_items"]

    def debug_search(self, keyword: str) -> dict[str, Any]:
        payload = self._fetch_payload(keyword)
        return {
            "source": self.source_name,
            "keyword": keyword,
            "request": payload["request"],
            "raw_response": payload["raw_response"],
            "raw_items": payload["raw_items"],
            "mapped_items": [tender.to_row() for tender in payload["mapped_items"]],
        }

    def close(self) -> None:
        self.http.close()

    def _fetch_payload(self, keyword: str) -> dict[str, Any]:
        url = urljoin(self.settings.meks_base_url.rstrip("/") + "/", self.settings.meks_public_announcement_path.lstrip("/"))
        raw_pages: list[dict[str, Any]] = []
        raw_items: list[dict[str, Any]] = []

        for page in range(max(1, self.settings.meks_page_limit)):
            params = self._request_params(keyword, page)
            logger.info("Searching MEKS public API for keyword: %s page=%s", keyword, page)
            response = self.http.get(url, params=params)
            response.raise_for_status()
            data = response.json()

            if not isinstance(data, dict):
                logger.warning("Unexpected MEKS response type: %s", type(data).__name__)
                break

            raw_pages.append(data)
            page_items = data.get("content", [])
            if isinstance(page_items, list):
                raw_items.extend(item for item in page_items if isinstance(item, dict))

            if data.get("last") is True:
                break

        return {
            "request": {
                "url": url,
                "params": self._request_params(keyword, 0),
                "page_limit": self.settings.meks_page_limit,
            },
            "raw_response": raw_pages[0] if raw_pages else {"content": []},
            "raw_items": raw_items,
            "mapped_items": self._parse_items(raw_items, keyword),
        }

    def _request_params(self, keyword: str, page: int) -> dict[str, str | int]:
        params: dict[str, str | int] = {
            "page": page,
            "size": self.settings.meks_page_size,
            "concursName": keyword,
        }
        if self.settings.meks_statuses:
            params["status"] = self.settings.meks_statuses
        return params

    def _parse_items(self, items: list[dict[str, Any]], keyword: str) -> list[Tender]:
        tenders: list[Tender] = []

        for item in items:
            data = item.get("data") if isinstance(item.get("data"), dict) else {}
            tender_title = str(_first_present(item, ["concursName", "nameRu", "title"]) or "")
            customer = _first_present(item, ["customerName", "organizationName"])
            customer_bin = _first_present(item, ["customerBin", "organizationBin"])
            enstru_text = " ".join(
                str(value or "")
                for value in [
                    data.get("enstruName"),
                    data.get("enstruDescription"),
                ]
            )
            searchable_text = " ".join([tender_title, enstru_text])
            customer_match = _first_monitored_customer_match(
                customer_name=str(customer) if customer is not None else None,
                customer_bin=str(customer_bin) if customer_bin is not None else None,
                fallback_text=searchable_text,
            )
            if keyword.casefold() not in searchable_text.casefold() and customer_match is None:
                continue

            tender_id = _first_present(item, ["id", "announcementId"])
            purchase_number = _first_present(item, ["concursNum", "announcementNum", "number"])

            tenders.append(
                Tender(
                    source=self.source_name,
                    tender_title=tender_title,
                    tender_url=_announcement_url(self.settings.meks_base_url, tender_id),
                    purchase_number=str(purchase_number) if purchase_number is not None else None,
                    customer=str(customer) if customer is not None else None,
                    customer_bin=str(customer_bin) if customer_bin is not None else None,
                    region=_first_present(
                        data,
                        [
                            "placeProjectImplementationName",
                            "placeProjectImplementationNameRu",
                            "regionName",
                            "katoName",
                        ],
                    ),
                    amount=_first_present(data, ["totalSumWithoutNDS", "marginCost", "plannedPrice", "amount"]),
                    application_deadline=_first_present(data, ["endDate", "applicationEndDate"]),
                    matched_keyword=keyword,
                    matched_customer_keyword=customer_match.reason if customer_match else None,
                )
            )

        return tenders


def _first_present(item: dict[str, Any], keys: list[str]) -> Any:
    for key in keys:
        value = item.get(key)
        if value not in (None, ""):
            return value
    return None


def _announcement_url(base_url: str, tender_id: Any) -> str:
    if tender_id in (None, ""):
        return f"{base_url.rstrip('/')}/board"
    return f"{base_url.rstrip('/')}/board/announcement-view/{tender_id}"


def _first_monitored_customer_match(
    *,
    customer_name: str | None = None,
    customer_bin: str | None = None,
    fallback_text: str | None = None,
):
    for customer in MONITORED_CUSTOMERS:
        match = match_monitored_customer(
            customer,
            customer_name=customer_name,
            customer_bin=customer_bin,
            fallback_text=fallback_text,
        )
        if match:
            return match
    return None
