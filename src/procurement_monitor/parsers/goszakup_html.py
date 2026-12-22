from __future__ import annotations

from bs4 import BeautifulSoup

from src.procurement_monitor.models import Tender


class GoszakupHtmlParser:
    def parse(self, html: str, keyword: str, source_name: str) -> list[Tender]:
        tenders, _ = self.parse_announce(html, keyword, source_name)
        return tenders

    def parse_announce(self, html: str, keyword: str, source_name: str) -> tuple[list[Tender], list[dict[str, str]]]:
        soup = BeautifulSoup(html, "html.parser")
        tenders: list[Tender] = []
        raw_items: list[dict[str, str]] = []

        table = soup.select_one("table#search-result, table.search-result")
        if not table:
            return tenders, raw_items

        for row in table.select("tbody tr"):
            cells = [cell.get_text(" ", strip=True) for cell in row.select("td")]
            if len(cells) < 7:
                continue

            title_link = row.select_one("td:nth-of-type(2) a[href]")
            tender_title = title_link.get_text(" ", strip=True) if title_link else _strip_organizer(cells[1])
            href = title_link.get("href", "") if title_link else ""
            tender_url = _absolute_goszakup_url(href)
            purchase_number = cells[0].split()[0] if cells[0] else None
            customer = _extract_after_label(cells[1], "Организатор:")

            raw_items.append(
                {
                    "purchase_number": purchase_number or "",
                    "title_and_customer": cells[1],
                    "method": cells[2],
                    "start_date": cells[3],
                    "end_date": cells[4],
                    "amount": cells[5],
                    "status": cells[6],
                    "url": tender_url,
                }
            )

            tenders.append(
                Tender(
                    source=source_name,
                    tender_title=tender_title,
                    tender_url=tender_url,
                    purchase_number=purchase_number,
                    customer=customer,
                    region=None,
                    amount=cells[5],
                    application_deadline=cells[4],
                    matched_keyword=keyword,
                )
            )

        return tenders, raw_items

    def parse_lots(self, html: str, keyword: str, source_name: str) -> tuple[list[Tender], list[dict[str, str]]]:
        soup = BeautifulSoup(html, "html.parser")
        tenders: list[Tender] = []
        raw_items: list[dict[str, str]] = []

        table = soup.select_one("table#search-result, table.search-result")
        if not table:
            return tenders, raw_items

        for row in table.select("tbody tr"):
            cells = [cell.get_text(" ", strip=True) for cell in row.select("td")]
            if len(cells) < 7:
                continue

            announce_link = row.select_one("td:nth-of-type(2) a[href]")
            lot_link = row.select_one("td:nth-of-type(3) a[href]")
            title_node = lot_link or announce_link
            tender_title = title_node.get_text(" ", strip=True) if title_node else cells[2]
            href = title_node.get("href", "") if title_node else ""
            tender_url = _absolute_goszakup_url(href)
            purchase_number = cells[0].split()[0] if cells[0] else None
            customer = _extract_after_label(cells[1], "Заказчик:")

            raw_items.append(
                {
                    "lot_number": purchase_number or "",
                    "announcement": cells[1],
                    "lot_title": cells[2],
                    "quantity": cells[3],
                    "amount": cells[4],
                    "method": cells[5],
                    "status": cells[6],
                    "url": tender_url,
                }
            )

            tenders.append(
                Tender(
                    source=source_name,
                    tender_title=tender_title,
                    tender_url=tender_url,
                    purchase_number=purchase_number,
                    customer=customer,
                    region=None,
                    amount=cells[4],
                    application_deadline=None,
                    matched_keyword=keyword,
                )
            )

        return tenders, raw_items


def _absolute_goszakup_url(href: str) -> str:
    if href.startswith("http"):
        return href
    if href.startswith("/"):
        return f"https://goszakup.gov.kz{href}"
    return href


def _extract_after_label(text: str, label: str) -> str | None:
    if label not in text:
        return None
    value = text.split(label, 1)[1].strip()
    return value or None


def _strip_organizer(text: str) -> str:
    if "Организатор:" not in text:
        return text
    return text.split("Организатор:", 1)[0].strip()
