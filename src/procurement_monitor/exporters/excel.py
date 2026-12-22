from __future__ import annotations

from pathlib import Path

import pandas as pd
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

from src.procurement_monitor.models import EXCEL_COLUMNS, Tender


def export_tenders_to_excel(tenders: list[Tender], output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    rows = [tender.to_row() for tender in tenders]
    df = pd.DataFrame(rows, columns=EXCEL_COLUMNS)
    df = _sort_for_review(df)

    with pd.ExcelWriter(output_path, engine="openpyxl") as writer:
        sheet_name = "tenders"
        df.to_excel(writer, sheet_name=sheet_name, index=False)
        worksheet = writer.sheets[sheet_name]
        _format_worksheet(worksheet, df)


def _sort_for_review(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df

    sortable = df.copy()
    sortable["_deadline_sort"] = pd.to_datetime(
        sortable["application_deadline"],
        format="mixed",
        dayfirst=True,
        errors="coerce",
        utc=True,
    )
    sortable = sortable.sort_values(
        by=["_deadline_sort", "source"],
        ascending=[True, True],
        na_position="last",
        kind="stable",
    )
    return sortable.drop(columns=["_deadline_sort"])


def _format_worksheet(worksheet, df: pd.DataFrame) -> None:
    worksheet.freeze_panes = "A2"

    for cell in worksheet[1]:
        cell.font = Font(bold=True)

    url_column_index = EXCEL_COLUMNS.index("tender_url") + 1
    for row_index in range(2, worksheet.max_row + 1):
        cell = worksheet.cell(row=row_index, column=url_column_index)
        if cell.value:
            cell.hyperlink = str(cell.value)
            cell.style = "Hyperlink"

    for column_index, column_name in enumerate(EXCEL_COLUMNS, start=1):
        column_letter = get_column_letter(column_index)
        values = [column_name]
        values.extend("" if value is None else str(value) for value in df[column_name].tolist())
        max_length = max(len(value) for value in values)
        worksheet.column_dimensions[column_letter].width = min(max(max_length + 2, 12), 80)
