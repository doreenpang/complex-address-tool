from __future__ import annotations

from pathlib import Path
import argparse
import csv

from google.cloud import bigquery

from address_classifier import infer_building_type

# Simple in-process cache keyed by (start_date, end_date, loosen_filters, max_rows)
_BQ_CACHE: dict[tuple[str, str, bool, int | None], list[dict]] = {}

BASE_QUERY = """
WITH ContactData AS (
  SELECT
    a.SRC_CASE_ID,
    b.slot_dt,
    b.sales_order_num,
    a.ai_issue,
    b.CASE_CONTACT_CATEG_LVL_3,
    b.CASE_CONTACT_CATEG_LVL_2
  FROM `wmt-driver-insights.PIXIE.airr_tagging_embedding` AS a
  JOIN `wmt-driver-insights.LMD_DA.DRIVER_CONTACTS_2_VEDA_` AS b
    ON a.SRC_CASE_ID = b.SRC_CASE_ID
  WHERE
    {filters}
  QUALIFY ROW_NUMBER() OVER (
    PARTITION BY b.sales_order_num
    ORDER BY a.SRC_CASE_ID
  ) = 1
)
SELECT
  c.SRC_CASE_ID,
  c.slot_dt,
  c.sales_order_num,
  c.CASE_CONTACT_CATEG_LVL_2,
  c.CASE_CONTACT_CATEG_LVL_3,
  addr.CUST_RQ_ADDR_LINE_1_TXT,
  addr.CUST_RQ_ADDR_LINE_2_TXT,
  addr.CUST_RQ_CITY_NM,
  addr.CUST_RQ_ST_NM,
  addr.CUST_RQ_POSTAL_CD,
  addr.CUST_RQ_CNTRY_CD
FROM ContactData c
JOIN `wmt-edw-prod.WW_SUPPLY_CHAIN_DL_SECURE.LAST_MI_DLVR_ORDER_ADDR_DTL` AS addr
  ON c.sales_order_num = addr.SRC_SALES_ORDER_NBR
"""


def build_filters(start_date: str, end_date: str, loosen: bool) -> str:
    date_filter = f"b.slot_dt >= DATE '{start_date}' AND b.slot_dt < DATE '{end_date}'"

    if loosen:
        # Just keep date + address-ish contacts; drop pin + lvl_2 restrictions
        parts = [
            "LOWER(b.CASE_CONTACT_CATEG_LVL_3) LIKE '%address%'",
            date_filter,
        ]
    else:
        parts = [
            "LOWER(b.CASE_CONTACT_CATEG_LVL_3) LIKE '%address%'",
            date_filter,
            "LOWER(a.ai_issue) LIKE '%pin%'",
            "b.CASE_CONTACT_CATEG_LVL_2 IN ('Delivery Location')",
        ]

    return "\n    AND ".join(parts)


def run_query(
    start_date: str,
    end_date: str,
    max_rows: int | None = 500,
    loosen_filters: bool = False,
) -> list[dict]:
    # Hard-limit to January 2026 regardless of UI inputs
    start_date = "2026-01-01"
    end_date = "2026-02-01"
    """Run the BigQuery query and return cached, deduped rows.

    We cache the raw BigQuery result per (start_date, end_date, loosen_filters, max_rows)
    so that UX interactions (chips, facet filters, sorting) don't keep re-hitting BQ.

    For performance, if max_rows is None or <= 0, we still cap the initial
    load at an effective_max (currently 1000).
    """

    effective_max = max_rows if max_rows and max_rows > 0 else 1000
    cache_key = (start_date, end_date, bool(loosen_filters), effective_max)

    if cache_key in _BQ_CACHE:
        processed = _BQ_CACHE[cache_key]
    else:
        client = bigquery.Client()

        filters = build_filters(start_date, end_date, loosen_filters)
        sql = BASE_QUERY.format(filters=filters)

        job = client.query(sql)
        result_iter = job.result(page_size=1000)

        processed: list[dict] = []
        for i, row in enumerate(result_iter):
            if effective_max is not None and i >= effective_max:
                break
            line1 = row["CUST_RQ_ADDR_LINE_1_TXT"]
            line2 = row["CUST_RQ_ADDR_LINE_2_TXT"]
            city = row["CUST_RQ_CITY_NM"]
            btype = infer_building_type(line1 or "", line2 or "", city or "")
            processed.append(
                {
                    "SRC_CASE_ID": row["SRC_CASE_ID"],
                    "slot_dt": str(row["slot_dt"]),
                    "sales_order_num": row["sales_order_num"],
                    "CASE_CONTACT_CATEG_LVL_2": row["CASE_CONTACT_CATEG_LVL_2"],
                    "CASE_CONTACT_CATEG_LVL_3": row["CASE_CONTACT_CATEG_LVL_3"],
                    "CUST_RQ_ADDR_LINE_1_TXT": line1,
                    "CUST_RQ_ADDR_LINE_2_TXT": line2,
                    "CUST_RQ_CITY_NM": city,
                    "CUST_RQ_ST_NM": row["CUST_RQ_ST_NM"],
                    "CUST_RQ_POSTAL_CD": row["CUST_RQ_POSTAL_CD"],
                    "CUST_RQ_CNTRY_CD": row["CUST_RQ_CNTRY_CD"],
                    "building_type": btype,
                }
            )

        # De-dupe by SRC_CASE_ID while preserving order; this is the key id
        seen_ids: set[str] = set()
        deduped: list[dict] = []
        for r in processed:
            cid_raw = r.get("SRC_CASE_ID")
            cid = str(cid_raw) if cid_raw is not None else ""
            if cid in seen_ids:
                continue
            seen_ids.add(cid)
            deduped.append(r)

        processed = deduped
        _BQ_CACHE[cache_key] = processed

    return processed


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Query BigQuery for SRC_CASE_ID/slot_dt/sales_order/address and add "
            "a predicted building_type column."
        )
    )
    parser.add_argument(
        "--start-date",
        type=str,
        default="2026-01-01",
        help="Start date (inclusive) in YYYY-MM-DD, defaults to 2026-01-01",
    )
    parser.add_argument(
        "--end-date",
        type=str,
        default="2026-02-01",
        help="End date (exclusive) in YYYY-MM-DD, defaults to 2026-02-01",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("./bq_case_address_sample.csv"),
        help="Path to output CSV (default: ./bq_case_address_sample.csv)",
    )
    parser.add_argument(
        "--max-rows",
        type=int,
        default=500,
        help="Maximum number of rows to write (default: 500)",
    )
    parser.add_argument(
        "--loosen-filters",
        action="store_true",
        help=(
            "Loosen filters: drop ai_issue LIKE '%pin%' and CASE_CONTACT_CATEG_LVL_2 "
            "= 'Delivery Location' so you get more general address-category contacts."
        ),
    )

    args = parser.parse_args()

    rows = run_query(
        start_date=args.start_date,
        end_date=args.end_date,
        max_rows=args.max_rows,
        loosen_filters=args.loosen_filters,
    )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", newline="", encoding="utf-8") as f_out:
        fieldnames = [
            "SRC_CASE_ID",
            "slot_dt",
            "sales_order_num",
            "CUST_RQ_ADDR_LINE_1_TXT",
            "CUST_RQ_ADDR_LINE_2_TXT",
            "CUST_RQ_CITY_NM",
            "CUST_RQ_ST_NM",
            "CUST_RQ_POSTAL_CD",
            "CUST_RQ_CNTRY_CD",
            "building_type",
        ]
        writer = csv.DictWriter(f_out, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    print(f"Wrote BigQuery case/address sample to: {args.output}")


if __name__ == "__main__":  # pragma: no cover
    main()
