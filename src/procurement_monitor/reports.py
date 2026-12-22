from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from src.procurement_monitor.config import PROJECT_ROOT


REPORT_PATTERN = "tenders_*.xlsx"
LATEST_RUN_FILENAME = "latest_run.json"


def build_report_path(output_dir: Path, run_time: datetime) -> Path:
    filename = f"tenders_{run_time.strftime('%Y-%m-%d_%H-%M')}.xlsx"
    return output_dir / filename


def latest_report_path(output_dir: Path) -> Path | None:
    if not output_dir.exists():
        return None

    reports = [path for path in output_dir.glob(REPORT_PATTERN) if path.is_file()]
    if not reports:
        return None

    return max(reports, key=lambda path: (path.stat().st_mtime, path.name))


def latest_run_path(output_dir: Path) -> Path:
    return output_dir / LATEST_RUN_FILENAME


def write_latest_run(output_dir: Path, run_time: datetime, new_tenders: int, report_path: Path | None) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    metadata = {
        "run_date": run_time.date().isoformat(),
        "run_time": run_time.isoformat(timespec="seconds"),
        "new_tenders": new_tenders,
        "report_path": display_path(report_path) if report_path else None,
    }
    path = latest_run_path(output_dir)
    path.write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return path


def read_latest_run(output_dir: Path) -> dict[str, Any]:
    path = latest_run_path(output_dir)
    if not path.exists():
        raise FileNotFoundError(f"Run metadata file not found: {display_path(path)}")

    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"Run metadata file is invalid: {display_path(path)}")
    return payload


def display_path(path: Path) -> str:
    try:
        return path.resolve().relative_to(PROJECT_ROOT).as_posix()
    except ValueError:
        return path.as_posix()
