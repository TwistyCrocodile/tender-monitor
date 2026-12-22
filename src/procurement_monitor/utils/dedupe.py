from __future__ import annotations

from src.procurement_monitor.models import Tender


def deduplicate_tenders(tenders: list[Tender]) -> list[Tender]:
    seen: set[tuple[str, str]] = set()
    unique: list[Tender] = []

    for tender in tenders:
        identity_value = tender.purchase_number or tender.tender_url
        if not identity_value:
            unique.append(tender)
            continue

        key = (tender.source, identity_value)
        if key in seen:
            continue

        seen.add(key)
        unique.append(tender)

    return unique
