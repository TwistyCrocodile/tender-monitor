from __future__ import annotations

import unittest
from pathlib import Path

from src.procurement_monitor.clients.goszakup import GoszakupClient
from src.procurement_monitor.clients.meks import MeksClient
from src.procurement_monitor.clients.zakup_sk import ZakupSkClient
from src.procurement_monitor.config import Settings
from src.procurement_monitor.keywords import MONITORED_CUSTOMERS
from src.procurement_monitor.models import Tender
from src.procurement_monitor.utils.dedupe import deduplicate_tenders
from src.procurement_monitor.utils.matching import match_monitored_customer
from src.procurement_monitor.services.search import _monitored_customer_keywords


EXAMPLE_CUSTOMER = MONITORED_CUSTOMERS[0]


class MonitoredCustomerMatchingTest(unittest.TestCase):
    def test_exact_bin_match(self) -> None:
        match = match_monitored_customer(EXAMPLE_CUSTOMER, customer_bin="000000000000")

        self.assertIsNotNone(match)
        self.assertEqual(match.reason, "Customer BIN: 000000000000")

    def test_full_russian_name_match(self) -> None:
        match = match_monitored_customer(EXAMPLE_CUSTOMER, customer_name='АО "Пример Кала Сервис"')

        self.assertIsNotNone(match)
        self.assertEqual(match.reason, "Customer: Пример Кала Сервис")

    def test_kazakh_q_spelling_match(self) -> None:
        match = match_monitored_customer(EXAMPLE_CUSTOMER, customer_name="Пример Қала Сервис")

        self.assertIsNotNone(match)
        self.assertEqual(match.reason, "Customer: Пример Кала Сервис")

    def test_lowercase_match(self) -> None:
        match = match_monitored_customer(EXAMPLE_CUSTOMER, customer_name="пример кала сервис")

        self.assertIsNotNone(match)
        self.assertEqual(match.reason, "Customer: Пример Кала Сервис")

    def test_name_with_ao_prefix_match(self) -> None:
        match = match_monitored_customer(EXAMPLE_CUSTOMER, customer_name='Акционерное общество "Пример Қала Сервис"')

        self.assertIsNotNone(match)
        self.assertEqual(match.reason, "Customer: Пример Кала Сервис")

    def test_abbreviation_fallback_match(self) -> None:
        match = match_monitored_customer(EXAMPLE_CUSTOMER, fallback_text="Закупка услуг для ПКС")

        self.assertIsNotNone(match)
        self.assertEqual(match.reason, "Keyword: ПКС")

    def test_unrelated_occurrence_does_not_match(self) -> None:
        match = match_monitored_customer(EXAMPLE_CUSTOMER, fallback_text="Сервисная поддержка СПКСО")

        self.assertIsNone(match)

    def test_abbreviation_is_not_used_as_broad_search_term(self) -> None:
        self.assertNotIn("ПКС", _monitored_customer_keywords())
        self.assertIn("000000000000", _monitored_customer_keywords())
        self.assertIn("Пример Қала Сервис", _monitored_customer_keywords())


class MonitoredCustomerSourceMappingTest(unittest.TestCase):
    def setUp(self) -> None:
        self.settings = _settings()

    def test_duplicate_prevention_for_keyword_and_customer_rule(self) -> None:
        tenders = [
            Tender(
                source="goszakup.gov.kz",
                tender_title="Офисная мебель",
                tender_url="https://goszakup.gov.kz/ru/announce/index/1",
                purchase_number="1",
                matched_keyword="офисная мебель",
            ),
            Tender(
                source="goszakup.gov.kz",
                tender_title="Офисная мебель",
                tender_url="https://goszakup.gov.kz/ru/announce/index/1",
                purchase_number="1",
                matched_keyword="Пример Кала Сервис",
                matched_customer_keyword="Customer: Пример Кала Сервис",
            ),
        ]

        self.assertEqual(len(deduplicate_tenders(tenders)), 1)

    def test_goszakup_matching(self) -> None:
        client = GoszakupClient(self.settings)
        try:
            tenders = client._parse_api_items(
                [
                    {
                        "id": 171,
                        "number_anno": "171-1",
                        "name_ru": "Поставка оборудования",
                        "customer_name_ru": "АО Пример Кала Сервис",
                        "customer_bin": "000000000000",
                    }
                ],
                "Пример Кала Сервис",
            )
        finally:
            client.close()

        self.assertEqual(len(tenders), 1)
        self.assertEqual(tenders[0].source, "goszakup.gov.kz")
        self.assertEqual(tenders[0].customer_bin, "000000000000")
        self.assertEqual(tenders[0].matched_customer_keyword, "Customer BIN: 000000000000")

    def test_goszakup_customer_search_discards_unconfirmed_rows(self) -> None:
        client = GoszakupClient(self.settings)
        client.http = _FakeHttpClient(
            """
            <table id="search-result">
              <tbody>
                <tr>
                  <td>1000001-1</td>
                  <td><a href="/ru/announce/index/1000001">Unrelated title</a> Организатор: Unrelated customer</td>
                  <td>method</td>
                  <td>start</td>
                  <td>end</td>
                  <td>100</td>
                  <td>Опубликовано</td>
                </tr>
              </tbody>
            </table>
            """
        )
        try:
            tenders = client._search_html_customer("000000000000")
        finally:
            client.close()

        self.assertEqual(tenders, [])

    def test_zakup_sk_matching(self) -> None:
        client = ZakupSkClient(self.settings)
        try:
            tenders = client._map_items(
                [{"id": 42, "number": "ZK-42", "nameRu": "Поставка оборудования"}],
                {
                    "42": {
                        "detail": {
                            "customer": {
                                "nameRu": "АО Пример Қала Сервис",
                                "bin": "000000000000",
                            }
                        },
                        "lots": [],
                    }
                },
                "Пример Қала Сервис",
            )
        finally:
            client.close()

        self.assertEqual(len(tenders), 1)
        self.assertEqual(tenders[0].source, "zakup.sk.kz")
        self.assertEqual(tenders[0].customer_bin, "000000000000")
        self.assertEqual(tenders[0].matched_customer_keyword, "Customer BIN: 000000000000")

    def test_meks_matching(self) -> None:
        client = MeksClient(self.settings)
        try:
            tenders = client._parse_items(
                [
                    {
                        "id": "abc",
                        "concursNum": "MEKS-1",
                        "concursName": "Поставка оборудования",
                        "customerName": "АО Пример Қала Сервис",
                        "customerBin": "000000000000",
                        "data": {},
                    }
                ],
                "Пример Қала Сервис",
            )
        finally:
            client.close()

        self.assertEqual(len(tenders), 1)
        self.assertEqual(tenders[0].source, "meks.zakup.sk.kz")
        self.assertEqual(tenders[0].customer_bin, "000000000000")
        self.assertEqual(tenders[0].matched_customer_keyword, "Customer BIN: 000000000000")


def _settings() -> Settings:
    return Settings(
        log_level="INFO",
        output_dir=Path("output"),
        history_file=Path("data/seen_tenders.json"),
        bot_token=None,
        chat_id=None,
        goszakup_mode="api",
        goszakup_api_token="token",
        goszakup_api_base_url="https://ows.goszakup.gov.kz",
        goszakup_api_announce_path="/trd-buy/all",
        goszakup_api_page_limit=1,
        goszakup_api_extra_params=None,
        goszakup_html_fallback_enabled=False,
        goszakup_html_announce_search_url="https://goszakup.gov.kz/ru/search/announce",
        goszakup_html_lots_search_url="https://goszakup.gov.kz/ru/search/lots",
        meks_enabled=True,
        meks_base_url="https://meks.zakup.sk.kz",
        meks_public_announcement_path="/api/pub/application-announcement-311/list",
        meks_page_size=20,
        meks_page_limit=1,
        meks_statuses=None,
        zakup_sk_enabled=True,
        zakup_sk_base_url="https://zakup.sk.kz",
        zakup_sk_search_path="/eprocsearch/api/external/4dv3rts/filter",
        zakup_sk_page_size=10,
        zakup_sk_page_limit=1,
        zakup_sk_detail_enabled=True,
        zakup_sk_chrome_fallback_enabled=False,
        zakup_sk_chrome_binary="google-chrome",
        eurasiantech_enabled=False,
        eurasiantech_base_url="https://eurasiantech-tender.kz",
        eurasiantech_purchases_path="/Home/Purchases",
        eurasiantech_page_size=20,
        eurasiantech_page_limit=1,
    )


class _FakeHttpClient:
    def __init__(self, text: str) -> None:
        self.text = text

    def get(self, *args, **kwargs):
        return _FakeResponse(self.text)

    def close(self) -> None:
        pass


class _FakeResponse:
    url = "https://goszakup.gov.kz/ru/search/announce"

    def __init__(self, text: str) -> None:
        self.text = text

    def raise_for_status(self) -> None:
        pass


if __name__ == "__main__":
    unittest.main()
