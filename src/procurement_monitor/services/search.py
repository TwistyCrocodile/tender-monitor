from __future__ import annotations

import logging

import httpx

from src.procurement_monitor.clients.eurasiantech import EurasianTechClient
from src.procurement_monitor.clients.goszakup import GoszakupClient
from src.procurement_monitor.clients.meks import MeksClient
from src.procurement_monitor.clients.zakup_sk import ZakupSkClient
from src.procurement_monitor.config import Settings
from src.procurement_monitor.keywords import CUSTOMER_KEYWORDS, MONITORED_CUSTOMERS, SEARCH_KEYWORDS
from src.procurement_monitor.models import Tender
from src.procurement_monitor.utils.dedupe import deduplicate_tenders
from src.procurement_monitor.utils.matching import first_matched_keyword, monitored_customer_search_terms


logger = logging.getLogger(__name__)


class TenderSearchService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def search_all(self) -> list[Tender]:
        clients = [GoszakupClient(self.settings)]
        if self.settings.meks_enabled:
            clients.append(MeksClient(self.settings))
        if self.settings.zakup_sk_enabled:
            clients.append(ZakupSkClient(self.settings))
        if self.settings.eurasiantech_enabled:
            clients.append(EurasianTechClient(self.settings))

        all_tenders: list[Tender] = []

        try:
            for client in clients:
                for keyword in SEARCH_KEYWORDS:
                    try:
                        tenders = client.search(keyword)
                    except Exception as exc:
                        logger.exception("Search failed for source=%s keyword=%s", client.source_name, keyword)
                        if _should_stop_source(exc):
                            logger.error(
                                "Stopping source=%s for this run after source-level failure; continuing with remaining sources",
                                client.source_name,
                            )
                            break
                        continue

                    for tender in tenders:
                        tender.matched_keyword = tender.matched_keyword or keyword
                        tender.matched_customer_keyword = tender.matched_customer_keyword or first_matched_keyword(
                            " ".join(filter(None, [tender.customer, tender.tender_title])),
                            CUSTOMER_KEYWORDS,
                        )
                    all_tenders.extend(tenders)

                for keyword in _monitored_customer_keywords():
                    try:
                        search = getattr(client, "search_customer", client.search)
                        tenders = search(keyword)
                    except Exception as exc:
                        logger.exception("Customer search failed for source=%s keyword=%s", client.source_name, keyword)
                        if _should_stop_source(exc):
                            logger.error(
                                "Stopping source=%s customer searches after source-level failure; continuing with remaining sources",
                                client.source_name,
                            )
                            break
                        continue

                    for tender in tenders:
                        if not tender.matched_customer_keyword:
                            continue
                        tender.matched_keyword = tender.matched_keyword or keyword
                        all_tenders.append(tender)
        finally:
            for client in clients:
                close = getattr(client, "close", None)
                if callable(close):
                    close()

        deduped = deduplicate_tenders(all_tenders)
        logger.info("Collected %s tenders, %s after deduplication", len(all_tenders), len(deduped))
        return deduped


def _should_stop_source(exc: Exception) -> bool:
    if isinstance(exc, (httpx.NetworkError, httpx.TimeoutException, TimeoutError)):
        return True
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code >= 500
    return False


def _monitored_customer_keywords() -> list[str]:
    keywords: list[str] = []
    seen: set[str] = set()
    for customer in MONITORED_CUSTOMERS:
        for keyword in monitored_customer_search_terms(customer):
            normalized = keyword.casefold()
            if normalized in seen:
                continue
            seen.add(normalized)
            keywords.append(keyword)
    return keywords
