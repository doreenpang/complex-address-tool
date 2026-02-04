from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Address:
    line1: str
    line2: str
    city: str


def infer_building_type(line1: str, line2: str, city: str) -> str:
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
    - "hotel" (hotel/motel/inn)
    - "university" (university/college campus)
    - "resort" (resorts, theme/hospitality complexes)
    - "disney" (explicit Disney locations / theme parks)
    - "military_base" (bases, forts, camps)
    - "mobile_home_park" (trailer / mobile home / RV parks)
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

    # University / campus signals
    uni_tokens = [
        " university",
        "university of ",
        " college",
        " college ",
        "campus",
        "residence hall",
        "dorm",
        "hall",
    ]
    if any(tok in full for tok in uni_tokens) or "univ" in full:
        return "university"

    # Military base signals
    military_tokens = [
        " air force base",
        "afb",
        "fort ",
        "camp ",
        "naval base",
        "marine corps",
        "army base",
        "joint base",
        "usaf ",
    ]
    if any(tok in full for tok in military_tokens):
        return "military_base"

    # Mobile home / RV park
    mhp_tokens = [
        "trailer park",
        "mobile home park",
        "mhp",
        "rv park",
        "manufactured home",
    ]
    if any(tok in full for tok in mhp_tokens):
        return "mobile_home_park"

    # Disney / theme-park-ish
    disney_tokens = [
        "disney",
        "wdw",
        "walt disney",
        "magic kingdom",
        "epcot",
        "animal kingdom",
    ]
    if any(tok in full for tok in disney_tokens):
        return "disney"

    # Resort / destination-style properties (keep after disney so those win first)
    resort_tokens = ["resort", "spa", "casino", "golf", "villa", "timeshare"]
    if any(tok in full for tok in resort_tokens):
        return "resort"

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
    hotel_tokens = ["hotel", "motel", "inn", "suites"]
    if any(tok in full for tok in hotel_tokens):
        return "hotel"

    # Corridor / heavy commercial street types (very coarse)
    street = (line1 or "").lower()
    if " blvd" in street or street.endswith(" blvd"):
        if city_l in {"compton", "los angeles", "phoenix", "houston", "miami"}:
            return "business"

    # Very high-end multi-unit patterns (e.g., Fisher Island)
    if "fisher island" in full or "fisher island" in city_l:
        return "multi-unit residential"

    # Default assumption in US suburbs: single-family
    return "single_family"
