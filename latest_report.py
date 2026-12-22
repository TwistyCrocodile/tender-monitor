from __future__ import annotations

from src.procurement_monitor.config import load_settings
from src.procurement_monitor.reports import display_path, latest_report_path


def main() -> None:
    settings = load_settings()
    report_path = latest_report_path(settings.output_dir)

    print("Latest report:")
    print(display_path(report_path) if report_path else "No report found.")


if __name__ == "__main__":
    main()
