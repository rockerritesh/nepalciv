"""wonders.json: Nepal's wonders, each picked by a published rule.

* eight_thousander: every mountain of 8,000 m or more with at least 500 m of prominence whose summit is in or on the
  border of Nepal (8 of the world's 14), ranked by height.
* world_heritage: the cultural World Heritage sites, by component: Lumbini and the seven monument zones of the
  Kathmandu Valley (UNESCO). The two natural sites (Chitwan, Sagarmatha) are protected areas below.
* protected_area: the 10 national parks, reserves and conservation areas with the most foreign visitors in the
  latest year of Nepal Tourism Statistics.
"""

from __future__ import annotations

import difflib
import json
import math
import re

from ..core.geo import MapProjection
from ..core.hexgrid import HexGrid
from ..core.paths import WEB_DATA
from ..core.store import load_interim, load_interim_payload, write_web
from .np import PROVINCES

REQUIRES = ["_world", "np_landmarks", "np_tourism", "cities.json"]
PRODUCES = ["wonders.json"]

N_PARKS = 10
MIN_PROMINENCE = 500
EVEREST_M = 8848.86  # Nepal–China joint survey, 2020 (Wikidata also lists older values)
SITE_RINGS = 3


def _key(name: str) -> str:
    n = name.lower()
    for w in ("national park", "wildlife reserve", "conservation area", "hunting reserve", "protected area", "area"):
        n = n.replace(w, " ")
    n = re.sub(r"[^a-z]", "", n)
    return n.replace("phata", "phanta").replace("krishnasar", "blackbuck").replace("apinappa", "apinampa").replace(
        "kanchanjunga", "kanchenjunga").replace("gaurishanker", "gaurishankar").replace("chitawan", "chitwan")


class Locator:
    def __init__(self, world):
        self.grid = HexGrid(**world["grid"])
        self.proj = MapProjection(**world["projection"])
        self.owner, self.county, self.codes = world["owner"], world["county"], world["counties"]
        self.cities = {c["id"] for c in json.loads((WEB_DATA / "cities.json").read_text())}

    def place(self, lon, lat):
        g, owner = self.grid, self.owner
        x, y = self.proj(lon, lat)
        cell = g.cell_at(x, y)
        if cell < 0:
            return None
        if owner[cell] < 0:  # a border summit on a hex Tibet owns: the nearest Nepal hex
            seen, frontier, best = {cell}, [cell], None
            for _ in range(SITE_RINGS):
                ring = list(dict.fromkeys(n for c in frontier for n in g.neighbours(c) if n not in seen))
                seen.update(ring)
                land = [n for n in ring if owner[n] >= 0]
                if land:
                    best = min(land, key=lambda n: math.dist(g.center(*g.col_row(n)), (x, y)))
                    break
                frontier = ring
            if best is None:
                return None
            cell = best
        ci = self.county[cell]
        code = self.codes[ci] if ci >= 0 else None
        return {"x": round(x, 1), "y": round(y, 1), "cell": cell, "county": code,
                "cbsa": code if code in self.cities else None, "state": PROVINCES[int(owner[cell]) + 1][1]}


def build() -> None:
    world = load_interim("_world")
    lm = load_interim("np_landmarks")
    tour_payload = load_interim_payload("np_tourism")
    tour = tour_payload["data"]
    loc = Locator(world)
    wonders = []

    # --- eight-thousanders ----------------------------------------------------------------------------------------
    peaks = [p for p in lm["peaks"] if (p["prominence"] or 0) >= MIN_PROMINENCE]
    for p in peaks:
        if p["qid"] == "Q513":
            p["elev"] = EVEREST_M
    peaks.sort(key=lambda p: -p["elev"])
    for r, p in enumerate(peaks, 1):
        at = loc.place(p["lon"], p["lat"])
        if not at:
            continue
        name = {"Mount Everest": "Sagarmatha (Mount Everest)", "Annapurna I": "Annapurna I"}.get(p["name"], p["name"])
        wonders.append({"id": f"peak-{p['qid']}", "name": name, "short": p["name"].replace("Mount ", ""),
                        "kind": "natural", "rule": "eight_thousander", "rank": r,
                        "metrics": {"elev_m": p["elev"], "prominence_m": p["prominence"]},
                        **at, "cells": None, "curated": False})

    # --- cultural World Heritage components ------------------------------------------------------------------------
    cultural = []
    for s in lm["heritage"]:
        if s["category"] != "Cultural":
            continue
        for c in s["components"] or [{"name": s["name"], "ref": s["id"], "lon": s["lon"], "lat": s["lat"]}]:
            cultural.append((c, s))
    cultural.sort(key=lambda t: t[0]["name"])
    for r, (c, s) in enumerate(cultural, 1):
        at = loc.place(c["lon"], c["lat"])
        if not at:
            continue
        short = c["name"].replace(", the Birthplace of the Lord Buddha", "")
        wonders.append({"id": f"whc-{c['ref']}", "name": c["name"], "short": short, "kind": "landmark",
                        "rule": "world_heritage", "rank": r,
                        "metrics": {"inscribed": s["inscribed"], "property": s["name"], "unesco_id": s["id"]},
                        **at, "cells": None, "curated": False})

    # --- most-visited protected areas -------------------------------------------------------------------------------
    year = str(tour["park_years"][-1])
    by_key = {_key(p["name"]): p for p in lm["protected"]}
    natural_whs = {_key(s["name"]): s for s in lm["heritage"] if s["category"] == "Natural"}
    # protected-area polygons of the boundary file (cells of the park where it has its own polygon)
    pa_cells: dict[str, list[int]] = {}
    for cell, k in enumerate(world["county"]):
        if k >= 0 and world["county_types"][k] == "Protected Area":
            pa_cells.setdefault(_key(world["county_names"][k]), []).append(cell)
    ranked = sorted(((v.get(year) or 0, name) for name, v in tour["parks"].items()), reverse=True)[:N_PARKS]
    for r, (visits, name) in enumerate(ranked, 1):
        k = _key(name)
        p = by_key.get(k) or by_key.get((difflib.get_close_matches(k, list(by_key), n=1, cutoff=0.6) or [None])[0])
        if not p:
            print(f"    ! no coordinates for {name}")
            continue
        at = loc.place(p["lon"], p["lat"])
        if not at:
            continue
        cells = pa_cells.get(k) or pa_cells.get((difflib.get_close_matches(k, list(pa_cells), n=1, cutoff=0.75) or [None])[0])
        whs = natural_whs.get(k)
        wonders.append({"id": f"pa-{p['qid']}", "name": p["name"], "short": p["name"].replace(" Conservation Area", "").replace(" National Park", ""),
                        "kind": "natural", "rule": "protected_area", "rank": r,
                        "metrics": {"visits": visits, "year": int(year), "area_km2": p["area_km2"], "unit_type": p["type"],
                                    "world_heritage": bool(whs)},
                        **at, "cells": sorted(cells) if cells and len(cells) > 1 else None, "curated": False})

    rules = [
        {"id": "eight_thousander", "kind": "natural", "kinds": ["natural"],
         "text": f"Every mountain of 8,000 m or more with at least {MIN_PROMINENCE} m of prominence whose summit is in Nepal "
                 "or on its border: 8 of the world's 14, ranked by height (Wikidata; Everest 8,848.86 m, 2020 survey)."},
        {"id": "world_heritage", "kind": "landmark", "kinds": ["landmark"],
         "text": "Nepal's cultural World Heritage sites, one wonder per component: Lumbini and the seven monument zones of "
                 "the Kathmandu Valley (UNESCO). Ranked alphabetically, not by importance."},
        {"id": "protected_area", "kind": "natural", "kinds": ["natural"], "year": int(year),
         "text": f"The {N_PARKS} national parks, reserves and conservation areas with the most foreign visitors in {year} "
                 "(Nepal Tourism Statistics). Chitwan and Sagarmatha are also natural World Heritage sites."},
    ]
    out = {"version": 1,
           "vintage": {"parks": f"Nepal Tourism Statistics, foreign visitors {year}", "peaks": "Wikidata", "heritage": "UNESCO"},
           "sources": ["np_landmarks", "np_tourism"], "rules": rules,
           "national": {"park_visits": sum((v.get(year) or 0) for v in tour["parks"].values()), "park_visits_year": int(year)},
           "wonders": wonders}
    write_web("wonders.json", out)
    print(f"    {len(wonders)} wonders: " + ", ".join(w["short"] for w in wonders))
