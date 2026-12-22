from __future__ import annotations

from pathlib import Path

from src.procurement_monitor.config import PROJECT_ROOT, load_settings
from src.procurement_monitor.notifications.email import (
    load_email_settings,
    missing_email_vars,
    send_email,
    send_report_email,
)
from src.procurement_monitor.reports import display_path, read_latest_run


def main() -> int:
    settings = load_settings()

    try:
        latest_run = read_latest_run(settings.output_dir)
    except Exception as exc:
        print(str(exc))
        return 1

    missing = missing_email_vars()
    if missing:
        print(f"Missing email environment variables: {', '.join(missing)}")
        return 1

    try:
        run_date = _required_string(latest_run, "run_date")
        new_tenders = _required_int(latest_run, "new_tenders")
        email_settings = load_email_settings()

        subject = f"Procurement Monitor Report - {run_date}"
        if new_tenders > 0:
            report_path = _report_path_from_run(latest_run)
            body = (
                "Hello,\n\n"
                "Procurement Monitor has generated the latest report.\n\n"
                "New tenders report is attached.\n\n"
                f"File: {report_path.name}\n"
            )
            send_report_email(email_settings, report_path, subject, body)
            print(f"Email sent to {email_settings.recipients_display}: {display_path(report_path)}")
            return 0

        body = (
            "Hello,\n\n"
            "Procurement Monitor checked the procurement websites today.\n\n"
            "No new tenders were found.\n"
        )
        send_email(email_settings, subject, body)
    except Exception as exc:
        print(f"Failed to send email: {exc}")
        return 1

    print(f"Email sent to {email_settings.recipients_display}: no new tenders")
    return 0


def _required_string(payload: dict[str, object], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Run metadata is missing required field: {key}")
    return value.strip()


def _required_int(payload: dict[str, object], key: str) -> int:
    value = payload.get(key)
    if not isinstance(value, int):
        raise ValueError(f"Run metadata field must be an integer: {key}")
    return value


def _report_path_from_run(payload: dict[str, object]) -> Path:
    value = payload.get("report_path")
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Run metadata has new_tenders > 0 but report_path is missing.")

    report_path = Path(value.strip())
    if not report_path.is_absolute():
        report_path = PROJECT_ROOT / report_path

    if not report_path.exists():
        raise FileNotFoundError(f"Report file not found: {display_path(report_path)}")
    return report_path


if __name__ == "__main__":
    raise SystemExit(main())
