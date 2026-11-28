"""Shared Nepal helpers for the builders: provinces, local-level names and types, name matching, 2011 growth.

Not a builder (no build()).
"""

from __future__ import annotations

import difflib
import re

# Province number → (name, abbreviation, NSO spellings seen in the census files).
PROVINCES = {
    1: ("Koshi", "KO"),
    2: ("Madhesh", "MD"),
    3: ("Bagmati", "BA"),
    4: ("Gandaki", "GA"),
    5: ("Lumbini", "LU"),
    6: ("Karnali", "KA"),
    7: ("Sudurpashchim", "SP"),
}

# Local-level types, from the suffix of NSO's names (with NSO's spelling "Metropolitian").
TYPES = [
    ("Sub-Metropolitian City", "submetro", "Sub-Metropolitan City"),
    ("Metropolitian City", "metro", "Metropolitan City"),
    ("Municipality", "municipality", "Municipality"),
    ("Gaunpalika", "rural", "Rural Municipality"),
]
TYPE_LABEL = {key: label for _, key, label in TYPES}
URBAN_TYPES = ("metro", "submetro", "municipality")

# Display names for the 77 districts (NSO's upper-case names → usual English spelling).
DISTRICT_FIX = {
    "NAWALPARASI (BARDAGHAT SUSTA EAST)": "Nawalparasi East",
    "NAWALPARASI (BARDAGHAT SUSTA WEST)": "Nawalparasi West",
    "RUKUM (EAST)": "Rukum East",
    "RUKUM (WEST)": "Rukum West",
    "CHITAWAN": "Chitwan",
    "DHANUSA": "Dhanusha",
    "KAVREPALANCHOK": "Kavrepalanchok",
    "TANAHU": "Tanahun",
}


def district_name(nso: str) -> str:
    n = " ".join(nso.split())
    return DISTRICT_FIX.get(n.upper(), n.title())


def palika_type(nso_name: str) -> tuple[str, str]:
    """(short name, type key) from an NSO local-level name, e.g. 'Kathmandu Metropolitian City' → ('Kathmandu', 'metro')."""
    n = " ".join(nso_name.split())
    for suffix, key, _ in TYPES:
        if n.lower().endswith(suffix.lower()):
            return n[: -len(suffix)].strip(), key
    return n, "rural"


def full_name(short: str, kind: str) -> str:
    return f"{short} {TYPE_LABEL[kind]}"


def norm(s: str) -> str:
    """Name key for matching: lower case, type words and non-letters removed."""
    s = s.lower()
    for w in ("sub-metropolitian city", "sub-metropolitan city", "metropolitian city", "metropolitan city",
              "rural municipality", "municipality", "gaunpalika", "gaupalika", "nagarpalika", "mahanagarpalika",
              "upamahanagarpalika", "upa-mahanagarpalika"):
        s = s.replace(w, " ")
    return re.sub(r"[^a-z]", "", s)


def best_match(name: str, candidates: dict[str, object], cutoff: float = 0.78):
    """The candidate (keyed by norm()) closest to `name`, or None. Exact keys win; else difflib similarity."""
    k = norm(name)
    if k in candidates:
        return candidates[k]
    close = difflib.get_close_matches(k, list(candidates), n=1, cutoff=cutoff)
    return candidates[close[0]] if close else None


def match_2011(names2021: dict[str, dict], pal2011: list[dict]) -> dict[str, dict]:
    """Census key ('L<dist>-<gapa>') → 2011 record, matching local-level names within the district.

    2011 uses the 75 districts of the time: Nawalparasi and Rukum (split in 2015) match both of their halves."""
    by_dist: dict[str, dict[str, dict]] = {}
    for r in pal2011:
        by_dist.setdefault(r["district"].split()[0].lower(), {})[norm(r["name"])] = r
    out: dict[str, dict] = {}
    left: dict[str, list[str]] = {}
    for key, n in names2021.items():
        if not key.startswith("L"):
            continue
        d = n["district"].split()[0].lower()
        m = best_match(n["name"], by_dist.get(d) or {})
        if m is not None and all(m is not v for v in out.values()):
            out[key] = m
        else:
            left.setdefault(d, []).append(key)
    # Second pass for renamed local levels (e.g. Pokhara Lekhnath → Pokhara): a shared name word of 4+ letters,
    # else the last unmatched pair of the district.
    used = {id(v) for v in out.values()}
    for d, keys in left.items():
        free = [r for r in (by_dist.get(d) or {}).values() if id(r) not in used]
        for key in list(keys):
            words = {w for w in re.findall(r"[a-z]{4,}", norm_words(names2021[key]["name"]))}
            hits = [r for r in free if words & set(re.findall(r"[a-z]{4,}", norm_words(r["name"])))]
            if len(hits) == 1:
                out[key] = hits[0]
                free.remove(hits[0])
                keys.remove(key)
        if len(keys) == 1 and len(free) == 1:
            out[keys[0]] = free[0]
    return out


def norm_words(s: str) -> str:
    """Lower-case name with type words removed, words kept apart."""
    s = s.lower()
    for w in ("sub-metropolitian city", "sub-metropolitan city", "metropolitian city", "metropolitan city",
              "rural municipality", "municipality", "gaunpalika", "gaupalika"):
        s = s.replace(w, " ")
    return re.sub(r"[^a-z]+", " ", s)


def growth(p2021, p2011, cap: float = 2.0):
    """Population change 2011→2021 as a fraction, or None (missing, or beyond the sanity cap)."""
    if not p2021 or not p2011:
        return None
    g = p2021 / p2011 - 1
    return round(g, 4) if abs(g) <= cap else None
