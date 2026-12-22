from __future__ import annotations

from src.procurement_monitor.config import load_settings


def main() -> int:
    settings = load_settings()
    history_file = settings.history_file

    if not history_file.exists():
        print(f"No history file found at {history_file}")
        return 0

    confirmation = input(f"Delete tender history at {history_file}? Type DELETE to confirm: ")
    if confirmation != "DELETE":
        print("Cancelled. History was not changed.")
        return 0

    history_file.unlink()
    print(f"Deleted tender history: {history_file}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
