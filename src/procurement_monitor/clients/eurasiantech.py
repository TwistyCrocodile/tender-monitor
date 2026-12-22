from __future__ import annotations

import logging
import re
from typing import Any
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from src.procurement_monitor.clients.base import TenderClient
from src.procurement_monitor.config import Settings
from src.procurement_monitor.models import Tender


logger = logging.getLogger(__name__)


class EurasianTechClient(TenderClient):
    source_name = "EURASIANTECH"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.http = httpx.Client(
            timeout=30.0,
            follow_redirects=True,
            headers={
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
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
            "raw_items": payload["raw_items"],
            "mapped_items": [tender.to_row() for tender in payload["mapped_items"]],
        }

    def close(self) -> None:
        self.http.close()

    def _fetch_payload(self, keyword: str) -> dict[str, Any]:
        url = urljoin(
            self.settings.eurasiantech_base_url.rstrip("/") + "/",
            self.settings.eurasiantech_purchases_path.lstrip("/"),
        )
        raw_items: list[dict[str, str | None]] = []

        for page in range(1, max(1, self.settings.eurasiantech_page_limit) + 1):
            params = self._request_params(keyword, page)
            logger.info("Searching EurasianTech public list for keyword: %s page=%s", keyword, page)
            response = self.http.get(url, params=params)
            response.raise_for_status()

            page_items = self._parse_raw_items(response.text)
            raw_items.extend(page_items)
            if not page_items:
                break

        return {
            "request": {
                "url": url,
                "params": self._request_params(keyword, 1),
                "page_limit": self.settings.eurasiantech_page_limit,
            },
            "raw_items": raw_items,
            "mapped_items": self._map_items(raw_items, keyword),
        }

    def _request_params(self, keyword: str, page: int) -> dict[str, str | int | bool]:
        return {
            "Filter.PageSize": self.settings.eurasiantech_page_size,
            "Filter.PageNumber": page,
            "Filter.SortOption": 0,
            "Filter.FilterString": keyword,
            "Filter.PurchaseMethod_ZCP": "true",
            "Filter.PurchaseMethod_ZOI": "true",
            "Filter.PurchaseMethod_ZCI": "true",
            "Filter.PurchaseMethod_COMPETITION": "true",
            "Filter.IncludeAuctions": "true",
            "Filter.NomenclatureCategoriesType_TMC": "true",
            "Filter.NomenclatureCategoriesType_Work": "true",
            "Filter.NomenclatureCategoriesType_Services": "true",
        }

    def _parse_raw_items(self, html: str) -> list[dict[str, str | None]]:
        soup = BeautifulSoup(html, "html.parser")
        grid = soup.select_one("#purchase_grid") or soup
        rows = grid.select("tbody tr")
        raw_items: list[dict[str, str | None]] = []

        for row in rows:
            cells = row.find_all("td")
            if len(cells) < 5:
                continue

            title_link = cells[0].find("a", href=True)
            notice_raw = cells[0].get_text("\n", strip=True)
            notice_text = _clean_text(notice_raw)
            purchase_number = _extract_purchase_number(notice_raw)
            tender_title = _extract_title(notice_raw)
            tender_url = urljoin(self.settings.eurasiantech_base_url.rstrip("/") + "/", title_link["href"]) if title_link else ""

            raw_items.append(
                {
                    "notice_text": notice_text,
                    "purchase_number": purchase_number,
                    "title": tender_title,
                    "url": tender_url,
                    "amount": _clean_text(cells[1].get_text(" ", strip=True)),
                    "customer": _clean_text(cells[2].get_text(" ", strip=True)),
                    "application_start_date": _clean_text(cells[3].get_text(" ", strip=True)),
                    "application_end_date": _clean_text(cells[4].get_text(" ", strip=True)),
                }
            )

        return raw_items

    def _map_items(self, items: list[dict[str, str | None]], keyword: str) -> list[Tender]:
        tenders: list[Tender] = []
        for item in items:
            title = item.get("title") or ""
            tenders.append(
                Tender(
                    source=self.source_name,
                    tender_title=title,
                    tender_url=item.get("url") or "",
                    purchase_number=item.get("purchase_number"),
                    customer=item.get("customer"),
                    amount=item.get("amount"),
                    application_start_date=item.get("application_start_date"),
                    application_deadline=item.get("application_end_date"),
                    matched_keyword=keyword,
                )
            )
        return tenders


def _clean_text(value: str) -> str:
    return " ".join(value.split())


def _extract_purchase_number(notice_text: str) -> str | None:
    match = re.search(r"№\s*([0-9]+)", notice_text)
    if not match:
        return None
    return match.group(1)


def _extract_title(notice_text: str) -> str:
    lines = [line.strip() for line in notice_text.splitlines() if line.strip()]
    if len(lines) >= 2:
        return lines[-1]

    return re.sub(r"^№\s*[0-9]+\s*-\s*\S+\s*", "", notice_text).strip()
