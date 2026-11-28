"""Cities: Nepal's 293 urban local levels (6 metropolitan cities, 11 sub-metropolitan cities, 276 municipalities),
with yields, a social profile, growth since 2011, a banner cell and a footprint of hexes. Also nation.json.

A city's banner sits on the most built-up hex of its local level (ESA WorldCover built-up share), so it lands on the
town rather than on the middle of a large municipality's hills.
"""

from __future__ import annotations

import math

from ..core.hexgrid import HexGrid
from ..core.store import load_interim, write_web
from .gdp import area_gdp, load_gdp
from .np import PROVINCES, TYPE_LABEL, URBAN_TYPES, district_name, full_name, growth, match_2011, palika_type
from .yields import INDUSTRIES, YIELDS, economy

REQUIRES = ["_world", "np_census2021", "np_census2011", "np_gdp"]
PRODUCES = ["cities.json", "nation.json"]

CAPITAL = "Kathmandu"
GROWTH_YEARS = [2011, 2021]
FOOTPRINT_MAJORITY = 4  # of a cell's 7 palika samples
PEERS = 5
RANK_KEYS = ["population", "gdp", "gdp_per_capita", "growth"] + [y["key"] for y in YIELDS]

def ring_search(grid: HexGrid, start: int, max_rings: int):
    """Yield (ring, cell) for every cell within `max_rings` steps of `start`, nearest rings first."""
    seen = {start}
    frontier = [start]
    yield 0, start
    for ring in range(1, max_rings + 1):
        nxt = []
        for c in frontier:
            for n in grid.neighbours(c):
                if n not in seen:
                    seen.add(n)
                    nxt.append(n)
                    yield ring, n
        frontier = nxt


def nearest_land(grid: HexGrid, owner: list[int], cell: int, x: float, y: float, state: int, max_rings=8):
    """Nearest US land cell to (x, y), preferring `state`: the first ring with land, plus one more."""
    found_ring = None
    best = None
    for ring, c in ring_search(grid, cell, max_rings):
        if found_ring is not None and ring > found_ring + 1:
            break
        if owner[c] < 0:
            continue
        found_ring = ring if found_ring is None else found_ring
        cx, cy = grid.center(*grid.col_row(c))
        score = (owner[c] != state, math.hypot(cx - x, cy - y))
        if best is None or score < best[0]:
            best = (score, c)
    return best[1] if best else -1


def free_cell(grid: HexGrid, owner, taken: set, cell: int, x: float, y: float, state: int, max_rings=2):
    """Nearest untaken land cell within `max_rings`, preferring `state`; None if there is none."""
    best = None
    for ring, c in ring_search(grid, cell, max_rings):
        if owner[c] < 0 or c in taken:
            continue
        cx, cy = grid.center(*grid.col_row(c))
        score = (owner[c] != state, math.hypot(cx - x, cy - y))
        if best is None or score < best[0]:
            best = (score, c)
    return best[1] if best else None



def add_ranks(cities: list[dict]) -> None:
    """ranks: 1 = highest among all cities, null where the value is null (cities are sorted by population,
    so ties keep population order). peers: the PEERS cities closest in population (by ratio)."""
    def value(c, key):
        if key == "gdp_per_capita":
            return c["gdp"] / c["population"] if c.get("gdp") is not None and c.get("population") else None
        if key in ("population", "gdp", "growth"):
            return c.get(key)
        return c["yields"].get(key)

    for c in cities:
        c["ranks"] = {}
    for key in RANK_KEYS:
        have = [c for c in cities if value(c, key) is not None]
        have.sort(key=lambda c: -value(c, key))  # stable: ties stay in population order
        for r, c in enumerate(have, 1):
            c["ranks"][key] = r
        for c in cities:
            c["ranks"].setdefault(key, None)
    for i, c in enumerate(cities):
        lp = math.log(c["population"])
        near = sorted((abs(math.log(o["population"]) - lp), j) for j, o in enumerate(cities) if j != i)
        c["peers"] = [cities[j]["id"] for _, j in near[:PEERS]]




def palika_footprints(world: dict) -> dict[int, set[int]]:
    """Palika index → Nepal cells where at least FOOTPRINT_MAJORITY of the 7 samples fall in that palika."""
    out: dict[int, set[int]] = {}
    for cell, s in enumerate(world["county_samples"]):
        if not s or world["owner"][cell] < 0:
            continue
        votes: dict[int, int] = {}
        for k in s:
            if k >= 0:
                votes[k] = votes.get(k, 0) + 1
        for k, n in votes.items():
            if n >= FOOTPRINT_MAJORITY:
                out.setdefault(k, set()).add(cell)
    return out


def palika_cells(world: dict) -> dict[int, list[int]]:
    """Palika index → cells whose assigned palika (world county) it is."""
    out: dict[int, list[int]] = {}
    for cell, k in enumerate(world["county"]):
        if k >= 0:
            out.setdefault(k, []).append(cell)
    return out


def build() -> None:
    world = load_interim("_world")
    census = load_interim("np_census2021")
    c2011 = load_interim("np_census2011")
    gdp = load_gdp()
    grid = HexGrid(**world["grid"])
    owner = world["owner"]
    dev = world["pct"]["developed"]
    areas, names = census["areas"], census["names"]
    pal_codes = world["counties"]  # census keys without the leading "L", e.g. "28-8"
    pal_index = {code: k for k, code in enumerate(pal_codes)}
    prov_index = {code: k for k, code in enumerate(world["states"])}
    m2011 = match_2011(names, c2011["palikas"])

    foot = palika_footprints(world)
    assigned = palika_cells(world)
    samples = world["county_samples"]

    cities, taken = [], set()
    urban = []
    for key, n in names.items():
        if not key.startswith("L"):
            continue
        short, kind = palika_type(n["name"])
        if kind not in URBAN_TYPES:
            continue
        urban.append((areas[key]["Indv01_PopulationBySex"]["total"], key, short, kind, n))
    urban.sort(key=lambda t: -t[0])  # big cities choose their cell first

    for pop, key, short, kind, n in urban:
        code = key[1:]
        k = pal_index.get(code)
        prov_abbr = PROVINCES[n["prov"]][1]
        cells = sorted(foot.get(k, set()) | set(assigned.get(k, []))) if k is not None else []
        if not cells and k is not None:  # a palika smaller than any hex sample: the cells that sample it at all
            cells = sorted(c for c, s in enumerate(samples) if s and k in s)
        if not cells:
            print(f"    ! {short} ({n['district']}) has no hexes; skipped")
            continue
        free = [c for c in cells if c not in taken]
        pool = free or cells
        cell = max(pool, key=lambda c: (dev[c], sum(1 for x in samples[c] if x == k), -c))
        taken.add(cell)
        x, y = grid.center(*grid.col_row(cell))
        rec = areas[key]
        econ = economy(rec, area_gdp(gdp, rec, n["prov"]))
        p2011 = (m2011.get(key) or {}).get("population")
        g = growth(econ["population"], p2011)
        city = {
            "id": code,
            "name": short,
            "full": full_name(short, kind),
            "kind": kind,
            "kind_label": TYPE_LABEL[kind],
            "district": district_name(n["district"]),
            "states": [prov_abbr],
            "metro": kind in ("metro", "submetro"),
            "capital": short == CAPITAL and kind == "metro",
            "x": round(x, 1),
            "y": round(y, 1),
            "cell": cell,
            **econ,
            "growth": g,
            "growth_years": GROWTH_YEARS,
            "counties": [code],
            "footprint": sorted(set(foot.get(k, set())) | {cell}),
            "pop_series": {"2011": p2011, "2021": econ["population"]} if p2011 else None,
        }
        cities.append(city)
    cities.sort(key=lambda c: -c["population"])
    add_ranks(cities)
    write_web("cities.json", cities)
    print(f"    {len(cities)} cities; biggest: " + ", ".join(f"{c['name']} {c['population']:,}" for c in cities[:6]))

    nrec = areas["N"]
    nation_econ = economy(nrec, area_gdp(gdp, nrec, None))
    p11 = sum(r["population"] or 0 for r in c2011["palikas"])
    p21 = sum(areas[k]["Indv01_PopulationBySex"]["total"] for k in names if k.startswith("L"))
    write_web(
        "nation.json",
        {
            "name": "Nepal",
            "vintage": "Census 2021",
            "year": 2021,
            "gdp_vintage": gdp["vintage"] if gdp else None,
            "nation": {**nation_econ, "growth": growth(p21, p11), "growth_years": GROWTH_YEARS},
            "yields": [{k: v for k, v in y.items() if k != "industries"} | {"industries": y["industries"]} for y in YIELDS],
            "industries": INDUSTRIES,
            "gdp_industries": gdp["industries"] if gdp else {},
            "terms": {"state": "Province", "states": "Provinces", "county": "Local level", "counties": "Local levels",
                      "district": "District", "districts": "Districts", "city": "City", "cities": "Cities",
                      "currency": "NPR", "currency_symbol": "Rs"},
        },
    )
