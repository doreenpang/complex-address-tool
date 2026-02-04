from __future__ import annotations

from collections import Counter
from datetime import date, timedelta
from pathlib import Path

from fastapi import FastAPI, Form
from fastapi.responses import HTMLResponse

from bq_case_address_classifier import run_query

app = FastAPI(title="Address Type Dashboard")


def render_dashboard(
    base_rows: list[dict],
    start_date: str,
    end_date: str,
    max_rows: int | None,
    loosen_filters: bool,
    lvl2_values: list[str],
    lvl3_values: list[str],
    type_filter: str,
    sort_by: str,
    sort_dir: str,
    error: str | None = None,
) -> str:
    # Compute facet options based on base_rows first
    all_lvl2 = sorted({(r.get("CASE_CONTACT_CATEG_LVL_2") or "").strip() for r in base_rows if r.get("CASE_CONTACT_CATEG_LVL_2")})
    all_lvl3 = sorted({(r.get("CASE_CONTACT_CATEG_LVL_3") or "").strip() for r in base_rows if r.get("CASE_CONTACT_CATEG_LVL_3")})

    # Apply L2/L3 and type filters to get working set
    def matches_any(value: str | None, selected: list[str]) -> bool:
        if not selected:
            return True
        if value is None:
            return False
        v = (value or "").strip()
        return any(v == s for s in selected)

    rows = [
        r
        for r in base_rows
        if matches_any(r.get("CASE_CONTACT_CATEG_LVL_2"), lvl2_values)
        and matches_any(r.get("CASE_CONTACT_CATEG_LVL_3"), lvl3_values)
        and (not type_filter or r.get("building_type") == type_filter)
    ]

    # Recompute facet options under current filters for cascading multi-selects
    filtered_lvl2 = sorted({(r.get("CASE_CONTACT_CATEG_LVL_2") or "").strip() for r in rows if r.get("CASE_CONTACT_CATEG_LVL_2")})
    filtered_lvl3 = sorted({(r.get("CASE_CONTACT_CATEG_LVL_3") or "").strip() for r in rows if r.get("CASE_CONTACT_CATEG_LVL_3")})

    total = len(rows)

    # Sorting
    sortable_key = sort_by or "slot_dt"
    reverse = sort_dir == "desc"
    try:
        rows_sorted = sorted(rows, key=lambda r: r.get(sortable_key) or "", reverse=reverse)
    except Exception:
        rows_sorted = rows

    by_type = Counter(r.get("building_type") or "unknown" for r in rows_sorted)

    # Build summary chips dynamically
    chips_html = "".join(
        f"<button type='submit' name='type_filter' value='{t}' class='chip-button {'chip-selected' if type_filter == t else ''}'>"
        f"<span class='chip-label'>{t}</span><span class='chip-value'>{c}</span>"
        "</button>"
        for t, c in sorted(by_type.items(), key=lambda kv: (-kv[1], kv[0]))
    )

    # Build a small table of rows (top N)
    table_rows = []
    for r in rows_sorted[:100]:
        table_rows.append(
            """
            <tr>
              <td>{SRC_CASE_ID}</td>
              <td>{slot_dt}</td>
              <td>{sales_order_num}</td>
              <td>{CUST_RQ_ADDR_LINE_1_TXT}</td>
              <td>{CUST_RQ_ADDR_LINE_2_TXT}</td>
              <td>{CUST_RQ_CITY_NM}</td>
              <td>{CUST_RQ_ST_NM}</td>
              <td>{CUST_RQ_POSTAL_CD}</td>
              <td>{building_type}</td>
            </tr>
            """.format(**r)
        )

    table_body = "".join(table_rows) or "<tr><td colspan='11' class='empty'>No rows returned for this filter.</td></tr>"

    error_html = (
        f"<div class='error-banner'>BigQuery error: {error}</div>" if error else ""
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>Address Type Dashboard</title>
  <style>
    :root {{
      --wmt-blue: #0053e2;
      --wmt-blue-hover: #1a63e8;
      --wmt-spark: #ffc220;
      --gray-bg: #f4f4f5;
      --gray-border: #d4d4d8;
      --gray-text: #111827;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      min-height: 100vh;
      font-family: system-ui, -apple-system, BlinkMacSystemFont, sans-serif;
      background: #f3f4f6;
      color: var(--gray-text);
      display: flex;
      justify-content: center;
    }}
    .shell {{
      max-width: 1200px;
      width: 100%;
      padding: 1.5rem 2rem 2rem;
    }}
    .topbar {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      margin-bottom: 1rem;
    }}
    .topbar-title {{
      display: flex;
      flex-direction: column;
      gap: 0.1rem;
    }}
    .topbar-title h1 {{
      margin: 0;
      font-size: 1.5rem;
      color: var(--wmt-blue);
    }}
    .topbar-title p {{
      margin: 0;
      font-size: 0.85rem;
      color: #4b5563;
    }}
    .topbar-badge {{
      font-size: 0.75rem;
      background: #e0ebff;
      color: #1f2937;
      padding: 0.25rem 0.65rem;
      border-radius: 999px;
      border: 1px solid var(--wmt-blue);
      font-weight: 600;
    }}
    .layout {{
      margin-top: 0.75rem;
      display: grid;
      grid-template-columns: 290px minmax(0, 1fr);
      gap: 1.25rem;
      align-items: flex-start;
    }}
    .card {{
      background: white;
      border-radius: 12px;
      border: 1px solid var(--gray-border);
      box-shadow: 0 8px 22px rgba(15, 23, 42, 0.05);
      padding: 1.1rem 1.3rem 1.3rem;
    }}
    .badge {{
      display: inline-flex;
      align-items: center;
      gap: 0.35rem;
      font-size: 0.75rem;
      background: var(--wmt-spark);
      color: #1f2933;
      padding: 0.2rem 0.55rem;
      border-radius: 999px;
      font-weight: 600;
      margin-bottom: 0.75rem;
    }}
    .field-label {{
      font-size: 0.8rem;
      font-weight: 600;
      margin-bottom: 0.25rem;
    }}
    .field-input {{
      display: block;
      width: 100%;
      padding: 0.35rem 0.45rem;
      border-radius: 6px;
      border: 1px solid var(--gray-border);
      background: var(--gray-bg);
      font-size: 0.85rem;
    }}
    select.field-input {{
      background: white;
      height: auto;
    }}
    .hint {{
      font-size: 0.75rem;
      color: #6b7280;
      margin-top: 0.4rem;
    }}
    .filter-grid {{
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 0.6rem 0.75rem;
    }}
    .filter-grid > div:nth-child(1),
    .filter-grid > div:nth-child(2) {{ grid-column: span 1; }}
    .filter-grid > div:nth-child(3) {{ grid-column: span 2; }}
    .filter-grid > div:nth-child(4),
    .filter-grid > div:nth-child(5) {{ grid-column: span 1; }}
    .filter-grid > div:nth-child(6) {{ grid-column: span 2; }}
    button[type=submit] {{
      background-color: var(--wmt-blue);
      color: white;
      border: none;
      border-radius: 999px;
      padding: 0.5rem 1.3rem;
      font-size: 0.9rem;
      font-weight: 600;
      cursor: pointer;
      margin-top: 0.75rem;
    }}
    button[type=submit]:hover {{
      background-color: var(--wmt-blue-hover);
    }}
    .summary {{
      display: flex;
      justify-content: space-between;
      align-items: flex-start;
      margin-bottom: 0.75rem;
      gap: 1rem;
      flex-wrap: wrap;
    }}
    .summary-title {{
      font-weight: 600;
      font-size: 0.95rem;
    }}
    .summary-total {{
      font-size: 0.9rem;
      color: #374151;
    }}
    .chips {{
      display: flex;
      flex-wrap: wrap;
      gap: 0.5rem;
    }}
    .chip-button {{
      border: 1px solid var(--gray-border);
      border-radius: 999px;
      padding: 0.2rem 0.55rem;
      display: inline-flex;
      align-items: center;
      gap: 0.35rem;
      background: #f9fafb;
      font-size: 0.78rem;
      cursor: pointer;
    }}
    .chip-button.chip-selected {{
      border-color: var(--wmt-blue);
      background: #e0ebff;
    }}
    .chip-label {{ color: #4b5563; }}
    .chip-value {{ font-weight: 600; color: var(--gray-text); }}
    .hint-strong {{ font-size: 0.75rem; color: #b91c1c; margin-top: 0.25rem; }}
    .sortable {{ cursor: pointer; }}
    .sort-indicator {{ font-size: 0.7rem; color: #6b7280; margin-left: 0.15rem; }}
    table {{
      width: 100%;
      border-collapse: collapse;
      font-size: 0.78rem;
      margin-top: 0.5rem;
    }}
    th, td {{
      border-bottom: 1px solid #e5e7eb;
      padding: 0.3rem 0.35rem;
      text-align: left;
    }}
    th {{
      font-weight: 600;
      background: #f9fafb;
      position: sticky;
      top: 0;
      z-index: 1;
    }}
    tbody tr:nth-child(even) {{ background: #fdfdfd; }}
    .table-wrapper {{
      max-height: 420px;
      overflow: auto;
      border-radius: 8px;
      border: 1px solid #e5e7eb;
      background: white;
    }}
    .empty {{
      text-align: center;
      color: #6b7280;
      font-style: italic;
    }}
    .error-banner {{
      margin-top: 0.75rem;
      padding: 0.5rem 0.75rem;
      background: #fef2f2;
      border: 1px solid #fecaca;
      color: #991b1b;
      border-radius: 8px;
      font-size: 0.8rem;
    }}
  </style>
</head>
<body>
  <div class="shell">
    <div class="topbar">
      <div class="topbar-title">
        <h1>Address Type Dashboard</h1>
        <p>Last-mile "cannot find address" contacts enriched with a heuristic <code>building_type</code> classifier.</p>
      </div>
      <div class="topbar-badge">Local prototype · BigQuery-backed</div>
    </div>
    <div class="layout">
      <div class="card">
        <div class="badge">Filters</div>
        <form method="post" action="/">
          <div class="filter-grid">
            <div>
              <label class="field-label" for="start_date">Start date (slot_dt)</label>
              <input id="start_date" name="start_date" type="date" class="field-input" value="{start_date}" />
            </div>
            <div>
              <label class="field-label" for="end_date">End date (exclusive)</label>
              <input id="end_date" name="end_date" type="date" class="field-input" value="{end_date}" />
            </div>
            <div>
              <label class="field-label" for="max_rows">Max rows (blank ≈ 1000)</label>
              <input id="max_rows" name="max_rows" type="number" min="1" max="5000" value="{max_rows if max_rows is not None else ''}" class="field-input" />
              <div class="hint-strong">Blank will cap at 1000 rows to keep things responsive.</div>
            </div>
            <div>
              <label class="field-label" for="lvl2_filter">CASE_CONTACT_CATEG_LVL_2</label>
              <select id="lvl2_filter" name="lvl2_filter" multiple size="4" class="field-input">
                {''.join(f"<option value='{opt}' {'selected' if opt in lvl2_values else ''}>{opt}</option>" for opt in filtered_lvl2 or all_lvl2)}
              </select>
            </div>
            <div>
              <label class="field-label" for="lvl3_filter">CASE_CONTACT_CATEG_LVL_3</label>
              <select id="lvl3_filter" name="lvl3_filter" multiple size="4" class="field-input">
                {''.join(f"<option value='{opt}' {'selected' if opt in lvl3_values else ''}>{opt}</option>" for opt in filtered_lvl3 or all_lvl3)}
              </select>
            </div>
            <div style="display:flex;align-items:center;gap:0.4rem;margin-top:0.25rem;">
              <input id="loosen_filters" name="loosen_filters" type="checkbox" {'checked' if loosen_filters else ''} />
              <label for="loosen_filters" style="font-size:0.78rem;">Loosen filters (drop pin + Delivery Location restriction)</label>
            </div>
          </div>
          <div class="hint">Requires BigQuery access from this environment.</div>
          <button type="submit" name="type_filter" value="">Refresh dashboard</button>
        </form>
        {error_html}
      </div>
      <div class="card">
        <div class="summary">
          <div>
            <div class="summary-title">Summary</div>
            <div class="summary-total">{total} rows (first 100 shown below)</div>
          </div>
          <form method="post" action="/">
            <input type="hidden" name="start_date" value="{start_date}" />
            <input type="hidden" name="end_date" value="{end_date}" />
            <input type="hidden" name="max_rows" value="{max_rows if max_rows is not None else ''}" />
            <input type="hidden" name="loosen_filters" value="{'on' if loosen_filters else ''}" />
            <input type="hidden" name="sort_by" value="{sort_by}" />
            <input type="hidden" name="sort_dir" value="{sort_dir}" />
            <!-- Clear type filter chip -->
            <button type="submit" name="type_filter" value="" class="chip-button {'' if type_filter else 'chip-selected'}">
              <span class="chip-label">All types</span>
            </button>
            <div class="chips">{chips_html}</div>
          </form>
        </div>
        <div class="table-wrapper">
          <form method="post" action="/">
            <input type="hidden" name="start_date" value="{start_date}" />
            <input type="hidden" name="end_date" value="{end_date}" />
            <input type="hidden" name="max_rows" value="{max_rows if max_rows is not None else ''}" />
            <input type="hidden" name="loosen_filters" value="{'on' if loosen_filters else ''}" />
            <input type="hidden" name="type_filter" value="{type_filter}" />
            <input type="hidden" name="sort_by" value="{sort_by}" />
            <input type="hidden" name="sort_dir" value="{sort_dir}" />
            <table>
              <thead>
                <tr>
                  <th>
                    <button type="submit" name="sort_by" value="SRC_CASE_ID" class="sortable">SRC_CASE_ID
                      <span class="sort-indicator">{'▼' if sort_by == 'SRC_CASE_ID' and sort_dir == 'desc' else '▲' if sort_by == 'SRC_CASE_ID' else ''}</span>
                    </button>
                  </th>
                  <th>
                    <button type="submit" name="sort_by" value="slot_dt" class="sortable">slot_dt
                      <span class="sort-indicator">{'▼' if sort_by == 'slot_dt' and sort_dir == 'desc' else '▲' if sort_by == 'slot_dt' else ''}</span>
                    </button>
                  </th>
                  <th>
                    <button type="submit" name="sort_by" value="sales_order_num" class="sortable">sales_order_num
                      <span class="sort-indicator">{'▼' if sort_by == 'sales_order_num' and sort_dir == 'desc' else '▲' if sort_by == 'sales_order_num' else ''}</span>
                    </button>
                  </th>
                  <th>Address 1</th>
                  <th>Address 2</th>
                  <th>City</th>
                  <th>State</th>
                  <th>ZIP</th>
                  <th>building_type</th>
                </tr>
              </thead>
            <tbody>
              {table_body}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  </div>
</body>
</html>
"""


@app.get("/", response_class=HTMLResponse)
async def index() -> str:
    # Default: Jan 2026 window (hard-limited in backend), strict filters
    start_date = "2026-01-01"
    end_date = "2026-02-01"
    max_rows: int | None = 500
    loosen = False
    lvl2_values: list[str] = []
    lvl3_values: list[str] = []
    type_filter = ""

    try:
        base_rows = run_query(
            start_date=start_date,
            end_date=end_date,
            max_rows=max_rows,
            loosen_filters=loosen,
        )
        error = None
    except Exception as exc:  # pragma: no cover - simple error surfacing
        base_rows = []
        error = str(exc)

    sort_by = "slot_dt"
    sort_dir = "desc"

    return render_dashboard(
        base_rows,
        start_date,
        end_date,
        max_rows,
        loosen,
        lvl2_values,
        lvl3_values,
        type_filter,
        sort_by,
        sort_dir,
        error=error,
    )


@app.post("/", response_class=HTMLResponse)
async def refresh(
    start_date: str = Form(...),
    end_date: str = Form(...),
    max_rows: str = Form("500"),
    lvl2_filter: list[str] = Form(default_factory=list),
    lvl3_filter: list[str] = Form(default_factory=list),
    loosen_filters: str = Form("") or "",
    type_filter: str = Form(""),
    sort_by: str = Form("slot_dt"),
    sort_dir: str = Form("desc"),
) -> str:
    loosen = bool(loosen_filters)
    max_rows_int: int | None
    if max_rows.strip() == "":
        max_rows_int = None
    else:
        max_rows_int = int(max_rows)

    try:
        base_rows = run_query(
            start_date=start_date,
            end_date=end_date,
            max_rows=max_rows_int,
            loosen_filters=loosen,
        )
        error = None
    except Exception as exc:  # pragma: no cover
        base_rows = []
        error = str(exc)

    lvl2_values = lvl2_filter or []
    lvl3_values = lvl3_filter or []

    return render_dashboard(
        base_rows,
        start_date,
        end_date,
        max_rows_int,
        loosen,
        lvl2_values,
        lvl3_values,
        type_filter,
        sort_by,
        sort_dir,
        error=error,
    )
