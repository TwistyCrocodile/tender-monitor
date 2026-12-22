# Tender Monitor

A Python tool that searches public procurement portals in Kazakhstan, picks out tenders matching your keywords or customers, and exports the new ones to Excel. The report can also be sent by email.

Keywords, customers and report data in this repository are fictional examples.

## What it does

- Searches four sources: `goszakup.gov.kz`, `zakup.sk.kz`, `meks.zakup.sk.kz` and `eurasiantech-tender.kz`
- Matches tenders by keyword, customer name or BIN (business identification number)
- Handles spelling variants such as `ё`/`е` and `қ`/`к`, plus company prefixes and abbreviations
- Removes duplicates and remembers tenders it has already reported
- Exports only new tenders to a formatted Excel file, sorted by deadline
- Keeps going when one source is unavailable

## How it works

```text
source clients -> matching -> deduplication -> history check -> Excel -> email (optional)
```

```text
main.py                  Run a search and create a report
send_latest_email.py     Email the result of the latest run
latest_report.py         Print the path of the latest report
stats.py                 Show history statistics
reset_history.py         Delete the history (asks for confirmation)
test_telegram.py         Send a Telegram test message
scripts/run_daily.sh     Wrapper for a local cron job
src/procurement_monitor/
  clients/               One client per source
  parsers/               HTML parsing
  services/              Search orchestration
  utils/                 Matching and deduplication
  exporters/             Excel export
  notifications/         Email and Telegram
  keywords.py            Search keywords and monitored customers
  history.py             Previously seen tenders (local JSON file)
tests/                   Unit tests; no network access needed
```

`zakup.sk.kz` may reject direct HTTP requests with status 418. In that case the client falls back to headless Chrome, so that source may need Chrome installed.

## Getting started

Requires Python 3.12.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python main.py
```

Edit `src/procurement_monitor/keywords.py` to set your own keywords and customers. The default settings need no API token.

Reports are saved to `output/`, and the history to `data/seen_tenders.json`. Both are ignored by Git.

To send the latest result by email, fill in the `EMAIL_*` values in `.env`, then run the command below. `EMAIL_TO` accepts several addresses separated by commas.

```bash
python send_latest_email.py
```

## Example report

Fictional data, showing a subset of the columns:

| source_label | tender_title | purchase_number | customer | amount | application_deadline | matched_keyword |
|---|---|---|---|---|---|---|
| GOSZAKUP | Офисная мебель для читального зала | EXAMPLE-001 | Пример Библиотека | 1 250 000 | 2030-01-15 18:00 | офисная мебель |
| ZAKUP.SK.KZ | Компьютерное оборудование | EXAMPLE-002 | АО Пример Қала Сервис | 4 800 000 | 2030-01-18 12:00 | компьютерное оборудование |
| MEKS | Канцелярские товары | EXAMPLE-003 | Пример Школа | 320 000 | 2030-01-20 10:00 | канцелярские товары |

## Tests

```bash
python -m unittest discover -s tests -v
```

GitHub Actions runs the tests on every push.
