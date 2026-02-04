from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List

from openpyxl import load_workbook
from openpyxl.worksheet.worksheet import Worksheet


HEADER_NAME = "Sales Order Number"
DUP_HEADER = "Duplicates"
WORK_QUEUE_SHEET = "Work Queue"
IGNORE_SHEETS = {"Queries", "Total"}


@dataclass
class OrderLocation:
    sheet_name: str
    row: int


def _find_header_col(ws: Worksheet, header_name: str) -> int | None:
    """Return 1-based index of the column whose row-1 header matches header_name."""

    target = header_name.strip().lower()
    for col_idx, cell in enumerate(ws[1], start=1):
        if isinstance(cell.value, str) and cell.value.strip().lower() == target:
            return col_idx
    return None


def build_work_queue(workbook_path: Path) -> Path:
    """Make workbook team-friendly for a global review workflow.

    Behavior:
    - Treat each sheet except those in IGNORE_SHEETS as a data source.
    - Find the "Sales Order Number" column on each data-source sheet.
    - Build a global map of order number -> list of locations (sheet, row).
    - On each data-source sheet, insert a "Duplicates" column BEFORE
      "Sales Order Number" and flag rows whose order number appears more than
      once across ANY sheet.
    - (Re)create a central "Work Queue" sheet that lists each *unique* order
      exactly once with:
        - Sales Order Number
        - Total Occurrences (across all data-source sheets)
        - Primary Sheet (where to work the order)
        - Primary Row
        - Other Sheets (comma-separated list)
        - Status (blank for team to use)
        - Assignee (blank for team to use)

    The original workbook is left untouched; a new file with suffix
    "_with_duplicates" is written in the same directory.
    """

    workbook_path = Path(workbook_path)
    if not workbook_path.exists():
        raise FileNotFoundError(f"Workbook not found: {workbook_path}")

    wb = load_workbook(workbook_path)

    # First: gather all order numbers and their locations across data-source sheets
    order_locations: Dict[str, List[OrderLocation]] = defaultdict(list)
    sheet_order_col_indices: Dict[str, int] = {}

    for ws in wb.worksheets:
        if ws.title in IGNORE_SHEETS:
            continue

        order_col_index = _find_header_col(ws, HEADER_NAME)
        if order_col_index is None:
            continue

        sheet_order_col_indices[ws.title] = order_col_index

        for row in range(2, ws.max_row + 1):
            cell = ws.cell(row=row, column=order_col_index)
            value = cell.value
            if value is None:
                continue
            key = str(value).strip()
            if not key:
                continue
            order_locations[key].append(OrderLocation(sheet_name=ws.title, row=row))

    counts = Counter({k: len(v) for k, v in order_locations.items()})

    # Second: insert/refresh Duplicates column on each data-source sheet
    for ws in wb.worksheets:
        if ws.title not in sheet_order_col_indices:
            continue

        # Find fresh order column index (sheet may have shifted over time)
        order_col_index = _find_header_col(ws, HEADER_NAME)
        if order_col_index is None:
            continue

        # If there's already a Duplicates column immediately before, clear it;
        # otherwise insert a new column.
        dup_col_index = order_col_index
        dup_header_cell = ws.cell(row=1, column=dup_col_index)
        if not (
            isinstance(dup_header_cell.value, str)
            and dup_header_cell.value.strip().lower() == DUP_HEADER.lower()
        ):
            ws.insert_cols(dup_col_index)
            dup_header_cell = ws.cell(row=1, column=dup_col_index)

        dup_header_cell.value = DUP_HEADER

        # Mark duplicates based on global counts; note the Sales Order column
        # shifted right by one if we inserted a new column.
        sales_col_index = dup_col_index + 1
        for row in range(2, ws.max_row + 1):
            order_cell = ws.cell(row=row, column=sales_col_index)
            value = order_cell.value
            if value is None:
                continue
            key = str(value).strip()
            if not key:
                continue

            dup_cell = ws.cell(row=row, column=dup_col_index)
            dup_cell.value = 1 if counts.get(key, 0) > 1 else None

    # Third: (re)build Work Queue sheet
    if WORK_QUEUE_SHEET in wb.sheetnames:
        # Remove old version so we can regenerate cleanly
        old_ws = wb[WORK_QUEUE_SHEET]
        wb.remove(old_ws)

    wq = wb.create_sheet(WORK_QUEUE_SHEET)

    # Define Work Queue headers
    headers = [
        HEADER_NAME,
        "Total Occurrences",
        "Primary Sheet",
        "Primary Row",
        "Other Sheets",
        "Status",
        "Assignee",
    ]

    for col_idx, name in enumerate(headers, start=1):
        wq.cell(row=1, column=col_idx, value=name)

    # Populate one row per unique order
    row_idx = 2
    for order_value, locations in sorted(order_locations.items()):
        total_occurrences = len(locations)

        primary = locations[0]
        other_locations = locations[1:]
        other_sheets = ", ".join(sorted({loc.sheet_name for loc in other_locations})) or ""

        wq.cell(row=row_idx, column=1, value=order_value)
        wq.cell(row=row_idx, column=2, value=total_occurrences)
        wq.cell(row=row_idx, column=3, value=primary.sheet_name)
        wq.cell(row=row_idx, column=4, value=primary.row)
        wq.cell(row=row_idx, column=5, value=other_sheets)
        # Status (col 6) & Assignee (col 7) left blank for the team to fill

        row_idx += 1

    # Build output path
    output_path = workbook_path.with_name(
        f"{workbook_path.stem}_with_duplicates{workbook_path.suffix}"
    )
    wb.save(output_path)
    return output_path


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(
        description=(
            "Build a global work queue and Duplicates flags around 'Sales Order "
            "Number' across all data-source sheets."
        )
    )
    parser.add_argument("workbook", type=Path, help="Path to the Excel workbook (.xlsx)")
    args = parser.parse_args()

    output_path = build_work_queue(args.workbook)
    print(f"Updated workbook written to: {output_path}")


if __name__ == "__main__":  # pragma: no cover
    main()
