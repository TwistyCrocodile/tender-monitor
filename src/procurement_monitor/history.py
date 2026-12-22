from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from src.procurement_monitor.models import Tender


HISTORY_VERSION = 1


@dataclass(frozen=True)
class TenderIdentity:
    key: str
    identity_type: str
    identity_value: str


class TenderHistory:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.records: dict[str, dict[str, Any]] = {}

    @classmethod
    def load(cls, path: Path) -> "TenderHistory":
        history = cls(path)
        if not path.exists():
            return history

        payload = json.loads(path.read_text(encoding="utf-8"))
        records = payload.get("records", {}) if isinstance(payload, dict) else {}
        if isinstance(records, dict):
            history.records = {
                str(key): value
                for key, value in records.items()
                if isinstance(value, dict)
            }
        return history

    def count(self) -> int:
        return len(self.records)

    def filter_new(self, tenders: list[Tender]) -> tuple[list[Tender], int]:
        new_tenders: list[Tender] = []
        already_seen = 0

        for tender in tenders:
            identity = tender_identity(tender)
            if identity and identity.key in self.records:
                already_seen += 1
                continue
            new_tenders.append(tender)

        return new_tenders, already_seen

    def add_tenders(self, tenders: list[Tender]) -> int:
        added = 0
        now = datetime.now().isoformat(timespec="seconds")

        for tender in tenders:
            identity = tender_identity(tender)
            if identity is None or identity.key in self.records:
                continue

            self.records[identity.key] = {
                "id": identity.key,
                "source": tender.source,
                "source_label": tender.source_label,
                "identity_type": identity.identity_type,
                "identity_value": identity.identity_value,
                "purchase_number": tender.purchase_number,
                "tender_url": tender.tender_url,
                "tender_title": tender.tender_title,
                "customer": tender.customer,
                "customer_bin": tender.customer_bin,
                "organizer_bin": tender.organizer_bin,
                "region": tender.region,
                "amount": tender.amount,
                "application_start_date": tender.application_start_date,
                "application_deadline": tender.application_deadline,
                "matched_keyword": tender.matched_keyword,
                "matched_customer_keyword": tender.matched_customer_keyword,
                "first_seen_at": now,
            }
            added += 1

        return added

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": HISTORY_VERSION,
            "updated_at": datetime.now().isoformat(timespec="seconds"),
            "records": self.records,
        }
        temp_path = self.path.with_suffix(self.path.suffix + ".tmp")
        temp_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, default=str),
            encoding="utf-8",
        )
        temp_path.replace(self.path)

    def stats_by_source(self) -> Counter[str]:
        return Counter(str(record.get("source") or "unknown") for record in self.records.values())

    def oldest_record(self) -> dict[str, Any] | None:
        return _record_by_seen_at(self.records.values(), reverse=False)

    def newest_record(self) -> dict[str, Any] | None:
        return _record_by_seen_at(self.records.values(), reverse=True)


def tender_identity(tender: Tender) -> TenderIdentity | None:
    purchase_number = _normalize(tender.purchase_number)
    if purchase_number:
        return TenderIdentity(
            key=f"{tender.source}|purchase_number|{purchase_number}",
            identity_type="purchase_number",
            identity_value=purchase_number,
        )

    tender_url = _normalize(tender.tender_url)
    if tender_url:
        return TenderIdentity(
            key=f"{tender.source}|tender_url|{tender_url}",
            identity_type="tender_url",
            identity_value=tender_url,
        )

    return None


def _normalize(value: object) -> str:
    if value is None:
        return ""
    return " ".join(str(value).strip().split())


def _record_by_seen_at(records, reverse: bool) -> dict[str, Any] | None:
    sortable = [record for record in records if record.get("first_seen_at")]
    if not sortable:
        return None
    return sorted(sortable, key=lambda record: str(record.get("first_seen_at")), reverse=reverse)[0]
