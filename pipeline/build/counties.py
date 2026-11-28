"""counties.json: one row per local level (palika), column-oriented (the US original's county table).

Figures are Census 2021 (NSO) except area (the local level's polygon) and the land-cover shares (mean of the hex shares
over the local level's samples). `cbsa` is the cities.json id when the local level is an urban one on the map.
"""

from __future__ import annotations

import json
import math
from collections import Counter

from ..core.hexgrid import HexGrid
from ..core.paths import WEB_DATA
from ..core.store import load_interim, write_web
from .gdp import area_gdp, load_gdp
from .np import PROVINCES, TYPE_LABEL, district_name, growth, match_2011, palika_type
from .yields import profile

REQUIRES = ["_world", "np_census2021", "np_census2011", "np_gdp", "cities.json"]
PRODUCES = ["counties.json"]

SRC = "np_census2021"


def F(key, label, fmt, unit, higher_is, description, source=SRC):
    return {"key": key, "label": label, "format": fmt, "unit": unit, "higher_is": higher_is, "source": source,
            "description": description}


FIELDS = [
    F("geoid", "Code", "text", "", "neutral", "NSO district number and the local level's sequence number in it."),
    F("name", "Local level", "text", "", "neutral", "Name as NSO spells it, without the type."),
    F("state", "Province", "text", "", "neutral", "Province abbreviation."),
    F("district", "District", "text", "", "neutral", "District."),
    F("kind", "Type", "text", "", "neutral", "Metropolitan city, sub-metropolitan city, municipality or rural municipality."),
    F("population", "Population", "int", "people", "neutral", "Residents on census day (Census 2021, Indv01)."),
    F("households", "Households", "int", "households", "neutral", "Households (Census 2021, Indv01)."),
    F("land_km2", "Area", "km2", "km²", "neutral", "Area of the local level's boundary polygon.", "np_boundaries"),
    F("density", "Density", "float", "people / km²", "neutral", "Population ÷ area."),
    F("growth", "Growth 2011–21", "pct", "population change", "neutral", "Change in residents since the 2011 census (re-tabulated on today's local levels)."),
    F("median_age", "Median age", "years", "years", "neutral", "Interpolated within five-year age groups (Indv04)."),
    F("sex_ratio", "Men per 100 women", "float", "men per 100 women", "neutral", "Resident males per 100 females (Indv01)."),
    F("abroad", "People abroad", "pct", "absentees per resident", "neutral", "Household members living abroad ÷ residents (Hhld17)."),
    F("absentees", "Absentees", "int", "people", "neutral", "Household members living abroad (Hhld17)."),
    F("abroad_gulf", "Abroad in the Gulf", "pct", "share of absentees", "neutral", "Share of absentees in the Middle East (Hhld19)."),
    F("born_elsewhere", "Born in another district", "pct", "share of residents", "neutral", "Residents born in another district of Nepal (Indv22)."),
    F("literacy", "Literacy", "pct", "share of people 5+", "good", "Can read and write (Indv17)."),
    F("bachelors", "Degrees", "pct", "share of adults 25+", "good", "Bachelor's degree or higher (Indv18)."),
    F("internet", "Internet", "pct", "share of households", "good", "Households with internet (Hhld10)."),
    F("computer", "Computer", "pct", "share of households", "good", "Households with a computer (Hhld10)."),
    F("motorcycle", "Motorcycle", "pct", "share of households", "good", "Households with a motorcycle (Hhld10)."),
    F("lpg", "Cooks with gas", "pct", "share of households", "good", "Main cooking fuel LPG (Hhld07)."),
    F("firewood", "Cooks with firewood", "pct", "share of households", "neutral", "Main cooking fuel firewood (Hhld07)."),
    F("electricity", "Electric light", "pct", "share of households", "good", "Main lighting grid electricity (Hhld08)."),
    F("piped_water", "Piped water", "pct", "share of households", "good", "Tap or piped drinking water (Hhld06)."),
    F("flush_toilet", "Flush toilet", "pct", "share of households", "good", "Flush toilet (Hhld09)."),
    F("renting", "Renting", "pct", "share of households", "neutral", "Living in a rented house (Hhld01)."),
    F("gdp_pc", "GDP per person ≈", "usd", "Rs per resident (estimate)", "good",
      "Estimate: provincial value added by industry split by the local level's share of the province's workers, ÷ residents.", "np_gdp"),
    F("forest", "Forest", "pct", "share of land", "neutral", "Tree cover share of the local level's hexes (WorldCover).", "worldcover"),
    F("crop", "Farmland", "pct", "share of land", "neutral", "Cropland share of the local level's hexes (WorldCover).", "worldcover"),
    F("developed", "Built-up", "pct", "share of land", "neutral", "Built-up share of the local level's hexes (WorldCover).", "worldcover"),
    F("cbsa", "City", "text", "", "neutral", "cities.json id when this local level is a city on the map."),
    F("cell", "Hex", "int", "", "neutral", "A representative hex: the one with the most of the local level's samples."),
]

ROUND = {"pct": 4, "float": 1, "years": 1, "km2": 1}


def build() -> None:
    world = load_interim("_world")
    census = load_interim("np_census2021")
    c2011 = load_interim("np_census2011")
    gdp = load_gdp()
    areas, names = census["areas"], census["names"]
    m2011 = match_2011(names, c2011["palikas"])
    cities = {c["id"] for c in json.loads((WEB_DATA / "cities.json").read_text())}
    samples, pct = world["county_samples"], world["pct"]
    area_km2 = world.get("county_area_km2") or [None] * len(world["counties"])

    hits: dict[int, Counter] = {}
    for cell, s in enumerate(samples):
        for k in s:
            if k >= 0:
                hits.setdefault(k, Counter())[cell] += 1

    rows = []
    for k, code in enumerate(world["counties"]):
        key = "L" + code
        n = names.get(key)
        rec = areas.get(key) or {}
        short, kind = palika_type(n["name"]) if n else (world["county_names"][k], None)
        pop = (rec.get("Indv01_PopulationBySex") or {}).get("total")
        prof = profile(rec) if rec else {}
        g = area_gdp(gdp, rec, n["prov"]) if (gdp and n) else {}
        cells = hits.get(k, Counter())
        nsamp = sum(cells.values())

        def land(key_):
            return round(sum(pct[key_][c] * h for c, h in cells.items()) / nsamp / 100, 4) if nsamp else None

        a = area_km2[k]
        vals = {
            "geoid": code, "name": short, "state": PROVINCES[n["prov"]][1] if n else None,
            "district": district_name(n["district"]) if n else None,
            "kind": TYPE_LABEL[kind] if kind else world["county_types"][k],
            "population": pop, "households": prof.get("households"), "land_km2": a,
            "density": pop / a if pop and a else None,
            "growth": growth(pop, (m2011.get(key) or {}).get("population")),
            "median_age": prof.get("median_age"), "sex_ratio": prof.get("sex_ratio"),
            "abroad": prof.get("absentee_rate"), "absentees": prof.get("absentees"), "abroad_gulf": prof.get("absent_gulf"),
            "born_elsewhere": prof.get("born_elsewhere"), "literacy": prof.get("literacy"), "bachelors": prof.get("degrees"),
            "internet": prof.get("internet"), "computer": prof.get("computer"), "motorcycle": prof.get("motorcycle"),
            "lpg": prof.get("lpg"), "firewood": prof.get("firewood"), "electricity": prof.get("electricity"),
            "piped_water": prof.get("piped_water"), "flush_toilet": prof.get("flush_toilet"), "renting": prof.get("renting"),
            "gdp_pc": round(g["total"] / pop) if g.get("total") and pop else None,
            "forest": land("forest"), "crop": land("crop"), "developed": land("developed"),
            "cbsa": code if code in cities else None,
            "cell": cells.most_common(1)[0][0] if cells else None,
        }
        row = []
        for f in FIELDS:
            v = vals[f["key"]]
            if isinstance(v, float) and f["format"] in ROUND:
                v = round(v, ROUND[f["format"]])
            row.append(v)
        rows.append(row)
    write_web("counties.json", {"vintage": "Census 2021", "fields": FIELDS, "columns": [f["key"] for f in FIELDS], "rows": rows})
    print(f"    {len(rows)} local levels")
