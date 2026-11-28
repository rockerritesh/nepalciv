"""resources.json: Nepal's power plants as tile resources (DoED operating lists): hydropower and solar farms."""

from __future__ import annotations

from ..core.store import load_interim, write_web
from .wonders import Locator

REQUIRES = ["_world", "np_power", "cities.json"]
PRODUCES = ["resources.json"]

HYDRO_MIN_MW = 10  # 89 of DoED's 198 plants > 1 MW, 86% of their capacity; smaller ones crowd the hill hexes
TYPES = [
    {"id": "hydro", "name": "Hydropower plant", "category": "energy", "emoji": "💧", "icon": "r-hydro", "color": "#3fa7d6",
     "unit": "MW", "source": "np_power",
     "description": f"Hydropower plants of {HYDRO_MIN_MW} MW or more in commercial operation (DoED list), at the middle of their "
     "licence area. Hydropower makes nearly all of Nepal's grid electricity; Upper Tamakoshi (456 MW) is the largest."},
    {"id": "solar", "name": "Solar farm", "category": "energy", "emoji": "☀️", "icon": "r-solar", "color": "#ffc93c",
     "unit": "MW", "source": "np_power", "description": "Grid-connected solar farms in commercial operation (DoED list)."},
]


def build() -> None:
    world = load_interim("_world")
    power = load_interim("np_power")
    loc = Locator(world)
    items, skipped = [], 0
    for t in ("hydro", "solar"):
        for p in power.get(t, []):
            if t == "hydro" and p["mw"] < HYDRO_MIN_MW:
                continue
            at = loc.place(p["lon"], p["lat"])
            if not at:
                skipped += 1
                continue
            detail = ", ".join(x for x in [p.get("river") and f"{p['river']} river" if t == "hydro" else None, p.get("promoter"),
                                            p.get("cod") and f"in operation since {p['cod']} BS"] if x)
            items.append({"type": t, "name": p["name"], "x": at["x"], "y": at["y"], "cell": at["cell"], "value": round(p["mw"], 1),
                          "detail": detail, "state": at["state"], "cbsa": at["cbsa"], "county": at["county"]})
    items.sort(key=lambda it: -it["value"])
    national = {t["id"]: {"count": sum(1 for i in items if i["type"] == t["id"]),
                          "value": round(sum(i["value"] for i in items if i["type"] == t["id"]), 1), "unit": "MW"} for t in TYPES}
    states: dict[str, dict] = {}
    for i in items:
        s = states.setdefault(i["state"], {}).setdefault(i["type"], {"count": 0, "value": 0.0, "unit": "MW"})
        s["count"] += 1
        s["value"] = round(s["value"] + i["value"], 1)
    write_web("resources.json", {"types": TYPES, "items": items,
                                 "summary": {"note": f"Totals of the mapped plants only (operating hydropower of {HYDRO_MIN_MW} MW or more and solar farms in DoED's lists).",
                                             "national": national, "states": states}})
    print(f"    {len(items)} plants ({skipped} outside the map): " + ", ".join(f"{k} {v['count']} / {v['value']:,} MW" for k, v in national.items()))
