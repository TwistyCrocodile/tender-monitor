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

REJECTED_STATUS_CODES = {403, 418, 429}


class ZakupSkClient(TenderClient):
    source_name = "zakup.sk.kz"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.http = httpx.Client(
            timeout=30.0,
            follow_redirects=True,
            headers=_browser_headers(settings.zakup_sk_base_url),
        )
        self._rejected = False

    def search(self, keyword: str) -> list[Tender]:
        payload = self._fetch_payload(keyword)
        return payload["mapped_items"]

    def debug_search(self, keyword: str) -> dict[str, Any]:
        payload = self._fetch_payload(keyword)
        return {
            "source": self.source_name,
            "keyword": keyword,
            "request": payload["request"],
            "raw_items": payload["raw_items"],
            "raw_details": payload["raw_details"],
            "mapped_items": [tender.to_row() for tender in payload["mapped_items"]],
        }

    def close(self) -> None:
        self.http.close()

    def _fetch_payload(self, keyword: str) -> dict[str, Any]:
        if self._rejected:
            return self._payload(keyword, [], {})

        try:
            return self._request_payload(keyword)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code not in REJECTED_STATUS_CODES:
                raise
            logger.warning(
                "zakup.sk.kz rejected the request (HTTP %s); skipping this source for this run",
                exc.response.status_code,
            )
            self._rejected = True
            return self._payload(keyword, [], {})

    def _request_payload(self, keyword: str) -> dict[str, Any]:
        url = self._search_url()
        raw_items: list[dict[str, Any]] = []
        raw_details: dict[str, dict[str, Any]] = {}

        self.http.get(self.settings.zakup_sk_base_url).raise_for_status()

        for page in range(max(1, self.settings.zakup_sk_page_limit)):
            params = self._request_params(page)
            body = self._request_body(keyword)
            logger.info("Searching zakup.sk.kz public API for keyword: %s page=%s", keyword, page)
            response = self.http.post(url, params=params, json=body)
            response.raise_for_status()
            data = response.json()
            if not isinstance(data, list):
                logger.warning("Unexpected zakup.sk.kz response type: %s", type(data).__name__)
                break
            page_items = [item for item in data if isinstance(item, dict)]
            raw_items.extend(page_items)
            if len(page_items) < self.settings.zakup_sk_page_size:
                break

        if self.settings.zakup_sk_detail_enabled:
            raw_details = self._fetch_details(raw_items)

        return self._payload(keyword, raw_items, raw_details)

    def _payload(
        self,
        keyword: str,
        raw_items: list[dict[str, Any]],
        raw_details: dict[str, dict[str, Any]],
    ) -> dict[str, Any]:
        return {
            "request": {
                "url": self._search_url(),
                "params": self._request_params(0),
                "body": self._request_body(keyword),
                "page_limit": self.settings.zakup_sk_page_limit,
            },
            "raw_items": raw_items,
            "raw_details": raw_details,
            "mapped_items": self._map_items(raw_items, raw_details, keyword),
        }

    def _fetch_details(self, items: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        details: dict[str, dict[str, Any]] = {}
        for item in items:
            tender_id = item.get("id")
            if tender_id in (None, ""):
                continue
            try:
                detail_response = self.http.get(self._detail_url(tender_id))
                detail_response.raise_for_status()
                lots_response = self.http.get(self._lots_url(tender_id), params={"size": 10, "page": 0})
                lots_response.raise_for_status()
                details[str(tender_id)] = {
                    "detail": detail_response.json(),
                    "lots": lots_response.json(),
                }
            except Exception:
                logger.warning("Could not enrich zakup.sk.kz tender_id=%s", tender_id)
        return details

    def _search_url(self) -> str:
        return urljoin(
            self.settings.zakup_sk_base_url.rstrip("/") + "/",
            self.settings.zakup_sk_search_path.lstrip("/"),
        )

    def _detail_url(self, tender_id: Any) -> str:
        return f"{self.settings.zakup_sk_base_url.rstrip('/')}/eprocsearch/api/external/4dv3rts/{tender_id}"

    def _lots_url(self, tender_id: Any) -> str:
        return f"{self.settings.zakup_sk_base_url.rstrip('/')}/eprocsearch/api/external/4dv3rts/lots/{tender_id}"

    def _request_params(self, page: int) -> dict[str, str | int]:
        return {
            "size": self.settings.zakup_sk_page_size,
            "page": page,
            "sort": "lastModifiedDate,desc",
        }

    def _request_body(self, keyword: str) -> dict[str, Any]:
        return {
            "tenderSubjectTypes": [],
            "query": keyword,
            "advertStatus": "PUBLISHED",
            "lotStatus": "PUBLISHED",
        }

    def _map_items(
        self,
        items: list[dict[str, Any]],
        raw_details: dict[str, dict[str, Any]],
        keyword: str,
    ) -> list[Tender]:
        tenders: list[Tender] = []
        for item in items:
            tender_id = item.get("id")
            detail_payload = raw_details.get(str(tender_id), {})
            detail = detail_payload.get("detail") if isinstance(detail_payload.get("detail"), dict) else {}
            lots = detail_payload.get("lots") if isinstance(detail_payload.get("lots"), list) else []
            first_lot = next((lot for lot in lots if isinstance(lot, dict)), {})

            tender_title = str(_first_present(item, ["nameRu", "nameKk", "nameEn"]) or "")
            customer = _company_name(detail.get("customer")) or _company_name(first_lot.get("customer"))
            customer_bin = _company_bin(detail.get("customer")) or _company_bin(first_lot.get("customer"))
            description_text = " ".join(
                str(value or "")
                for value in [
                    _first_present(item, ["descriptionRu", "descriptionKk", "descriptionEn"]),
                    _first_present(detail, ["descriptionRu", "descriptionKk", "descriptionEn"]),
                    _first_present(first_lot, ["truHistoryRu", "nameRu", "descriptionRu"]),
                ]
            )
            customer_match = _first_monitored_customer_match(
                customer_name=customer,
                customer_bin=customer_bin,
                fallback_text=" ".join([tender_title, description_text]),
            )
            searchable_text = " ".join([tender_title, description_text])
            if keyword.casefold() not in searchable_text.casefold() and customer_match is None:
                continue
            tenders.append(
                Tender(
                    source=self.source_name,
                    tender_title=tender_title,
                    tender_url=_detail_page_url(self.settings.zakup_sk_base_url, tender_id),
                    purchase_number=str(_first_present(item, ["number", "id"]) or "") or None,
                    customer=customer,
                    customer_bin=customer_bin,
                    region=_region(detail, first_lot),
                    amount=_first_present(item, ["sumTruNoNds", "amount"]),
                    application_start_date=_first_present(item, ["acceptanceBeginDateTime"]),
                    application_deadline=_first_present(item, ["acceptanceEndDateTime"]),
                    matched_keyword=keyword,
                    matched_customer_keyword=customer_match.reason if customer_match else None,
                )
            )
        return tenders


def _browser_headers(base_url: str) -> dict[str, str]:
    return {
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
        "Content-Type": "application/json",
        "Origin": base_url.rstrip("/"),
        "Referer": f"{base_url.rstrip('/')}/",
        "User-Agent": (
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/137.0.0.0 Safari/537.36"
        ),
        "sec-ch-ua": '"Google Chrome";v="137", "Chromium";v="137", "Not/A)Brand";v="24"',
        "sec-ch-ua-mobile": "?0",
        "sec-ch-ua-platform": '"Linux"',
        "Sec-Fetch-Dest": "empty",
        "Sec-Fetch-Mode": "cors",
        "Sec-Fetch-Site": "same-origin",
    }


def _first_present(item: dict[str, Any], keys: list[str]) -> Any:
    for key in keys:
        value = item.get(key)
        if value not in (None, ""):
            return value
    return None


def _company_name(company: Any) -> str | None:
    if not isinstance(company, dict):
        return None
    value = _first_present(company, ["nameRu", "nameKk", "nameEn"])
    return str(value) if value not in (None, "") else None


def _company_bin(company: Any) -> str | None:
    if not isinstance(company, dict):
        return None
    value = _first_present(company, ["bin", "iin", "identifier", "code"])
    return str(value) if value not in (None, "") else None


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


def _region(detail: dict[str, Any], first_lot: dict[str, Any]) -> str | None:
    for source in [
        _nested(detail, ["customer", "legalAddress"]),
        first_lot.get("deliveryKato"),
        first_lot.get("kato"),
        _nested(first_lot, ["customer", "legalAddress"]),
    ]:
        if isinstance(source, dict):
            value = _first_present(source, ["fullRu", "katoFullNameRu", "ru", "katoNameRu"])
            if value not in (None, ""):
                return str(value)
    return None


def _nested(item: dict[str, Any], keys: list[str]) -> Any:
    value: Any = item
    for key in keys:
        if not isinstance(value, dict):
            return None
        value = value.get(key)
    return value


def _detail_page_url(base_url: str, tender_id: Any) -> str:
    if tender_id in (None, ""):
        return f"{base_url.rstrip('/')}/#/ext"
    return f"{base_url.rstrip('/')}/#/ext(popup:item/{tender_id}/advert)?tabs=advert"
