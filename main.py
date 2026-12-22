from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

from src.procurement_monitor.config import load_settings
from src.procurement_monitor.exporters.excel import export_tenders_to_excel
from src.procurement_monitor.history import TenderHistory
from src.procurement_monitor.logging_config import configure_logging
from src.procurement_monitor.reports import build_report_path, display_path, write_latest_run
from src.procurement_monitor.services.search import TenderSearchService


def main() -> Path | None:
    settings = load_settings()
    configure_logging(settings.log_level)
    logger = logging.getLogger(__name__)

    logger.info("Starting procurement tender search")
    run_time = datetime.now()
    history = TenderHistory.load(settings.history_file)
    logger.info("Loaded %s seen tenders", history.count())

    service = TenderSearchService(settings)
    tenders = service.search_all()
    logger.info("Collected %s tenders", len(tenders))

    new_tenders, already_seen = history.filter_new(tenders)
    logger.info("New tenders: %s", len(new_tenders))
    logger.info("Already seen: %s", already_seen)

    if new_tenders:
        output_path = build_report_path(settings.output_dir, run_time)
        export_tenders_to_excel(new_tenders, output_path)
    else:
        logger.info("No new tenders found.")
        print("No new tenders found.")
        output_path = None

    latest_run_file = write_latest_run(settings.output_dir, run_time, len(new_tenders), output_path)
    logger.info("Wrote run metadata to %s", latest_run_file)
    history.add_tenders(new_tenders)
    history.save()
    logger.info("Saved total history: %s", history.count())
    logger.info("Finished. Exported %s new tenders to %s", len(new_tenders), output_path)

    _print_summary(len(new_tenders), output_path)
    return output_path


def _print_summary(new_tender_count: int, output_path: Path | None) -> None:
    print("====================================")
    print(f"New tenders: {new_tender_count}")
    print("Excel:")
    print(display_path(output_path) if output_path else "No report available.")
    if output_path:
        print("Ready to send.")
    else:
        print("No Excel to send.")
    print("====================================")


if __name__ == "__main__":
    main()
