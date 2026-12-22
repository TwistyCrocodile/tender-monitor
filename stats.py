from __future__ import annotations

from typing import Any

from src.procurement_monitor.config import load_settings
from src.procurement_monitor.history import TenderHistory


SOURCE_LABELS = {
    "goszakup.gov.kz": "goszakup",
    "meks.zakup.sk.kz": "meks",
    "zakup.sk.kz": "zakup.sk.kz",
    "EURASIANTECH": "eurasiantech",
}


def main() -> int:
    settings = load_settings()
    history = TenderHistory.load(settings.history_file)
    by_source = history.stats_by_source()

    print("Seen tenders:")
    print("By source:")

    printed_sources: set[str] = set()
    for source, label in SOURCE_LABELS.items():
        print(f"{label}: {by_source.get(source, 0)}")
        printed_sources.add(source)

    for source in sorted(set(by_source) - printed_sources):
        print(f"{source}: {by_source[source]}")

    print(f"Total: {history.count()}")
    print(f"Oldest record: {_format_record(history.oldest_record())}")
    print(f"Newest record: {_format_record(history.newest_record())}")
    return 0


def _format_record(record: dict[str, Any] | None) -> str:
    if not record:
        return "none"

    first_seen_at = record.get("first_seen_at") or "unknown"
    source = record.get("source") or "unknown"
    identity_value = record.get("identity_value") or record.get("purchase_number") or record.get("tender_url") or "-"
    title = record.get("tender_title") or "-"
    return f"{first_seen_at} | {source} | {identity_value} | {title}"


if __name__ == "__main__":
    raise SystemExit(main())
