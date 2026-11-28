"""Gold = GDP. Nepal publishes GDP for the nation and its 7 provinces (NSO provincial accounts), by industry. Below
the province there is no official figure, so cities, districts and local levels get an estimate: each industry's
provincial gross value added split by the area's share of the province's workers in that industry (Census 2021,
Indv56), then scaled by the province's ratio of GDP to GVA (taxes less subsidies on products follow value added).

Not a builder (no build()). The `np_gdp` interim:
  {"year": "2023/24", "vintage": str, "unit": "NPR",
   "industries": {key: label},                              # keys match yields.INDUSTRY_CODES where they can
   "nation":    {"gdp": npr, "gva": {key: npr}},
   "provinces": {"1": {"gdp": npr, "gva": {key: npr}}, ...}}
GVA industry keys that are a merge of census industries are listed in MERGES (e.g. NSO publishes one
"electricity & gas" line and one "water & waste" line, but "trade" covers census code 7 alone).
"""

from __future__ import annotations

from ..core.store import load_interim, load_interim_payload
from .yields import INDUSTRY_CODES

IND = "Indv56_PopulationByIndustry"
# GVA key → census industry keys whose workers share it. Keys not listed map to the census industry of the same key.
# NSO's accounts follow ISIC sections but publish M+N and R+S+T+U as single lines.
MERGES = {
    "professional_admin": ["professional", "admin"],
    "other": ["arts", "other", "households", "extraterritorial"],
}


def _workers(rec: dict) -> dict[str, int]:
    t = rec.get(IND) or {}
    return {k: (t.get(str(code)) or {}).get("rowtotal") or 0 for k, (code, _) in INDUSTRY_CODES.items()}


def load_gdp() -> dict | None:
    """The np_gdp interim plus each province's workers by industry, or None when there is no GDP source."""
    try:
        payload = load_interim_payload("np_gdp")
    except FileNotFoundError:
        return None
    census = load_interim("np_census2021")["areas"]
    g = dict(payload["data"])
    g["vintage"] = payload.get("vintage") or f"NSO provincial accounts {g.get('year', '')}"
    g["_prov_workers"] = {p: _workers(census.get(f"P{p}", {})) for p in g["provinces"]}
    return g


def _members(key: str, gva_keys) -> list[str]:
    """Census industries that share a GVA line."""
    if key in MERGES:
        return MERGES[key]
    return [key] if key in INDUSTRY_CODES else []


def area_gdp(g: dict | None, rec: dict, prov: int | None, official: bool = False) -> dict:
    """{"total", "year", "by_industry", "estimated"} for an area; official for the nation and provinces."""
    if not g:
        return {}
    if prov is None or official:
        src = g["nation"] if prov is None else g["provinces"].get(str(prov))
        if not src:
            return {}
        return {"total": src["gdp"], "year": g["year"], "by_industry": dict(src["gva"]), "estimated": None}
    p = g["provinces"].get(str(prov))
    if not p:
        return {}
    w_area, w_prov = _workers(rec), g["_prov_workers"][str(prov)]
    # Each census industry belongs to at most one GVA line (MERGES first, then same-key lines).
    claimed = {m for k in p["gva"] if k in MERGES for m in MERGES[k]}
    by_ind = {}
    for k, v in p["gva"].items():
        members = MERGES.get(k) or ([k] if k in INDUSTRY_CODES and k not in claimed else [])
        num = sum(w_area[m] for m in members)
        den = sum(w_prov[m] for m in members)
        by_ind[k] = round(v * num / den) if den and v is not None else None
    gva_area = sum(v for v in by_ind.values() if v)
    gva_prov = sum(v for v in p["gva"].values() if v)
    total = round(gva_area * p["gdp"] / gva_prov) if gva_prov else None
    return {"total": total, "year": g["year"], "by_industry": by_ind, "estimated": sorted(by_ind)}
