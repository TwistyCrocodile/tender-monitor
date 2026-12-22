from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from decimal import Decimal


@dataclass
class Tender:
    source: str
    tender_title: str
    tender_url: str
    source_label: str | None = None
    purchase_number: str | None = None
    customer: str | None = None
    customer_bin: str | None = None
    organizer_bin: str | None = None
    region: str | None = None
    amount: Decimal | float | str | None = None
    application_start_date: str | None = None
    application_deadline: str | None = None
    matched_keyword: str | None = None
    matched_customer_keyword: str | None = None
    collected_at: str = ""

    def __post_init__(self) -> None:
        if not self.source_label:
            self.source_label = source_label_for(self.source)
        if not self.collected_at:
            self.collected_at = datetime.now().isoformat(timespec="seconds")

    def to_row(self) -> dict[str, object]:
        return asdict(self)


EXCEL_COLUMNS = [
    "source_label",
    "source",
    "tender_title",
    "tender_url",
    "purchase_number",
    "customer",
    "customer_bin",
    "organizer_bin",
    "region",
    "amount",
    "application_start_date",
    "application_deadline",
    "matched_keyword",
    "matched_customer_keyword",
    "collected_at",
]


def source_label_for(source: str) -> str:
    labels = {
        "goszakup.gov.kz": "GOSZAKUP",
        "meks.zakup.sk.kz": "MEKS",
        "zakup.sk.kz": "ZAKUP.SK.KZ",
        "EURASIANTECH": "EURASIANTECH",
        "eurasiantech-tender.kz": "EURASIANTECH",
    }
    return labels.get(source, source.upper())
