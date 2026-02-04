from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass  # unused, kept for backward compatibility
from pathlib import Path
from typing import Iterable, Optional  # unused, kept for backward compatibility


@dataclass
class AddressRecord:
    slot_dt: str
    sales_order_num: str
    line1: str
    line2: str
    city: str
    state: str
    postal_code: str
    country: str


from address_classifier import infer_building_type


def infer_building_type_legacy(line1: str, line2: str, city: str) -> str:
    """Heuristic building-type classifier based on text only.

    This does *not* call any external APIs. It just looks at:
    - presence of unit indicators (apt, unit, #, bldg, fl, etc.)
    - commercial keywords (suite, ste, plaza, mall, center, business-y terms)
    - corridor-like street types (blvd, hwy) in certain city contexts

    Categories (coarse on purpose):
    - "apartment" (multi-unit residential)
    - "multi-unit residential" (for non-apt but likely condos)
    - "single_family" (likely detached/semi-detached home)
    - "business" (general commercial/retail/office)
    - "unknown" when we really can’t tell
    """

    full = " ".join(x for x in [line1 or "", line2 or ""] if x).lower()
    city_l = (city or "").lower()

    # Unit / apartment signals
    apt_tokens = ["apt", "apartment", "unit", "#", "bldg", "building", "fl", "floor"]
    for token in apt_tokens:
        if token == "#":
            if " #" in full or full.startswith("#"):
                return "apartment"
        elif token in full:
            return "apartment"

    # Commercial / business signals
    business_tokens = [
        "suite",
        "ste ",
        "ste.",
        "plaza",
        "mall",
        "ctr",
        "center",
        "centre",
        "shop",
        "shops",
        "store",
        "office",
        "offices",
        "industrial",
        "warehouse",
        "corp",
        "corporate",
        "llc",
        "inc",
        "co.",
    ]
    if any(tok in full for tok in business_tokens):
        return "business"

    # Hotel-like signals
    hotel_tokens = ["hotel", "motel", "inn", "resort", "suites"]
    if any(tok in full for tok in hotel_tokens):
        return "hotel"

    # Corridor / heavy commercial street types (very coarse)
    street = (line1 or "").lower()
    if " blvd" in street or street.endswith(" blvd"):
        # On big corridors, bias toward business
        if city_l in {"compton", "los angeles", "phoenix", "houston", "miami"}:
            return "business"

    # Very high-end multi-unit patterns (e.g., Fisher Island)
    if "fisher island" in full or "fisher island" in city_l:
        return "multi-unit residential"

    # Default assumption in US suburbs: single-family
    return "single_family"


def classify_addresses(input_csv: Path, output_csv: Path) -> None:
    with input_csv.open("r", newline="", encoding="utf-8") as f_in, output_csv.open(
        "w", newline="", encoding="utf-8"
    ) as f_out:
        reader = csv.DictReader(f_in)
        fieldnames = reader.fieldnames or []

        # We’ll add building_type as a new column if not present
        if "building_type" not in fieldnames:
            fieldnames = fieldnames + ["building_type"]

        writer = csv.DictWriter(f_out, fieldnames=fieldnames)
        writer.writeheader()

        for row in reader:
            line1 = row.get("CUST_RQ_ADDR_LINE_1_TXT", "")
            line2 = row.get("CUST_RQ_ADDR_LINE_2_TXT", "")
            city = row.get("CUST_RQ_CITY_NM", "")

            btype = infer_building_type(line1, line2, city)
            row["building_type"] = btype
            writer.writerow(row)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Classify addresses into coarse building types (apartment, single_family, "
            "business, hotel, etc.) using simple text heuristics."
        )
    )
    parser.add_argument(
        "input_csv",
        type=Path,
        help="Path to input CSV (e.g. the BigQuery export with address fields)",
    )
    parser.add_argument(
        "output_csv",
        type=Path,
        help="Path to output CSV with an added 'building_type' column",
    )

    args = parser.parse_args()
    classify_addresses(args.input_csv, args.output_csv)
    print(f"Wrote classified addresses to: {args.output_csv}")


if __name__ == "__main__":  # pragma: no cover
    main()
