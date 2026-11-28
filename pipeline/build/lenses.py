"""Lenses: per-hex colourings from Census 2021 local-level (palika) figures and the map's own land data.

Each palika value is spread over the hexes that sample it, weighted by the palika population each hex holds (a hex
mixing two palikas shows their population-weighted mean). Categorical lenses (largest religion, mother tongue,
caste/ethnic group) sum each palika's counts × the share of the palika in the hex and show the largest.
"""

from __future__ import annotations

import math
from collections import Counter

from ..core.geo import UNIT_KM
from ..core.hexgrid import HexGrid
from ..core.store import load_interim, write_web
from .np import growth, match_2011, norm
from .yields import profile

REQUIRES = ["_world", "np_census2021", "np_census2011", "np_census_social", "np_gdp", "cities.json"]
PRODUCES = ["lenses.json"]

GROUPS = [
    {"id": "people", "name": "People"},
    {"id": "migration", "name": "Migration"},
    {"id": "prosperity", "name": "Prosperity"},
    {"id": "knowledge", "name": "Knowledge"},
    {"id": "life", "name": "Daily life"},
    {"id": "faith", "name": "Faith & language"},
    {"id": "land", "name": "Land"},
]

SEQ = {
    "magma": ["#1b1035", "#4b2377", "#9a3b8a", "#e0645e", "#f9b24a", "#fff3a8"],
    "viridis": ["#0b0405", "#382a54", "#395d9c", "#3497a9", "#60ceac", "#def5e5"],
    "gold": ["#3a1c0b", "#7a4413", "#b8781f", "#e3b23c", "#f6e27f", "#fffbe0"],
    "teal": ["#0b2a2e", "#165a5c", "#2f8f83", "#7cc29a", "#d4ecb0", "#ffffe0"],
    "blue": ["#08132e", "#173d74", "#2f6fb0", "#5aa5d6", "#a6d4ec", "#eef8ff"],
    "fire": ["#03051a", "#4c1d4b", "#a11a5b", "#e83f3f", "#f69c73", "#faebdd"],
    "age": ["#00224e", "#35456c", "#666970", "#948e77", "#c8b866", "#fee838"],
    "green": ["#0f1f0c", "#23461b", "#3f7a35", "#79ad55", "#bcd98c", "#f1f8dc"],
    "diverge": ["#7a1b2e", "#c44e52", "#efa48b", "#f4efe6", "#8fc1d9", "#3a7fb8", "#123f73"],
}


def lens(lid, group, name, emoji, unit, fmt, scale, higher_is, ramp, desc, icon=None, note=None):
    out = {"id": lid, "group": group, "name": name, "icon": icon or f"l-{lid.replace('_', '-')}", "emoji": emoji,
           "unit": unit, "format": fmt, "scale": scale, "higher_is": higher_is, "ramp": SEQ.get(ramp, ramp),
           "source": "np_census2021", "description": desc}
    if note:
        out["note"] = note
    return out


# id → (value from the palika's profile/extra dict, metadata)
PALIKA_LENSES = [
    ("growth", lambda p: p["growth"], lens("growth", "people", "Growth 2011–21", "📈", "population change since 2011", "pct", "linear", "neutral", "diverge",
     "Change in the resident population of each local level between the 2011 and 2021 censuses (2011 figures re-tabulated by CBS on today's local levels; 7 renamed local levels could not be matched and are blank).", note="Residents only: people living abroad are not counted in either census.")),
    ("age", lambda p: p["median_age"], lens("age", "people", "Median age", "🎂", "years", "years", "linear", "neutral", "age",
     "Median age of residents, interpolated within NSO's five-year age groups (Census 2021, Indv04).")),
    ("sex_ratio", lambda p: p["sex_ratio"], lens("sex_ratio", "people", "Men per 100 women", "⚖️", "men per 100 women", "float", "linear", "neutral", "diverge",
     "Resident males per 100 resident females (Census 2021, Indv01). Low values mark places whose young men work abroad.", icon="l-people")),
    ("abroad", lambda p: p["absentee_rate"], lens("abroad", "migration", "People abroad", "✈️", "absentees per resident", "pct", "linear", "neutral", "fire",
     "Household members living abroad on census day, as a share of the residents counted at home (Census 2021, Hhld17: 2.19 million absentees nationally, 7.5%).", icon="l-foreign")),
    ("abroad_gulf", lambda p: p["absent_gulf"], lens("abroad_gulf", "migration", "Abroad in the Gulf", "🏗️", "share of absentees in the Middle East", "pct", "linear", "neutral", "gold",
     "Share of each place's absentees who live in the Middle East (Census 2021, Hhld19). India is the other big destination.", icon="l-foreign")),
    ("abroad_study", lambda p: p["absent_study"], lens("abroad_study", "migration", "Abroad to study", "🎒", "share of absentees abroad for study", "pct", "linear", "neutral", "blue",
     "Share of absentees who went abroad to study rather than to work (Census 2021, Hhld20).", icon="l-degrees")),
    ("born_elsewhere", lambda p: p["born_elsewhere"], lens("born_elsewhere", "migration", "Born in another district", "🧳", "share of residents", "pct", "linear", "neutral", "viridis",
     "Residents born in a different district of Nepal (Census 2021, Indv22): internal migrants.", icon="l-foreign-born")),
    ("gdp_pc", lambda p: p["gdp_pc"], lens("gdp_pc", "prosperity", "GDP per person ≈", "💰", "Rs per resident (estimate)", "usd", "log", "good", "gold",
     "Estimated gross domestic product per resident. Nepal publishes GDP only for provinces, so each province's value added in each industry is split by the local level's share of the province's workers in it (Census 2021), then divided by its residents.", icon="l-income", note="An estimate from where workers live, not a published local GDP.")),
    ("motorcycle", lambda p: p["motorcycle"], lens("motorcycle", "prosperity", "Motorcycle", "🏍️", "share of households", "pct", "linear", "good", "gold",
     "Households owning a motorcycle or scooter (Census 2021, Hhld10).", icon="l-commute")),
    ("fridge", lambda p: p["fridge"], lens("fridge", "prosperity", "Refrigerator", "🧊", "share of households", "pct", "linear", "good", "teal",
     "Households owning a refrigerator (Census 2021, Hhld10).", icon="l-home")),
    ("renting", lambda p: p["renting"], lens("renting", "prosperity", "Renting", "🔑", "share of households", "pct", "linear", "neutral", "teal",
     "Households living in a rented house (Census 2021, Hhld01).", icon="l-homeownership")),
    ("literacy", lambda p: p["literacy"], lens("literacy", "knowledge", "Literacy", "📖", "share of people aged 5+", "pct", "linear", "good", "blue",
     "People aged 5 and over who can read and write (Census 2021, Indv17).", icon="l-degree")),
    ("bachelors", lambda p: p["degrees"], lens("bachelors", "knowledge", "Degrees", "🎓", "share of adults 25+ with a bachelor's or higher", "pct", "linear", "good", "magma",
     "Share of people aged 25+ whose highest level is a bachelor's or postgraduate degree (Census 2021, Indv18).", icon="l-degrees")),
    ("broadband", lambda p: p["internet"], lens("broadband", "knowledge", "Internet", "📶", "share of households", "pct", "linear", "good", "viridis",
     "Households with an internet connection (Census 2021, Hhld10).")),
    ("computer", lambda p: p["computer"], lens("computer", "knowledge", "Computer", "💻", "share of households", "pct", "linear", "good", "blue",
     "Households with a computer or laptop (Census 2021, Hhld10).", icon="l-broadband")),
    ("lpg", lambda p: p["lpg"], lens("lpg", "life", "Cooks with gas", "🔥", "share of households", "pct", "linear", "good", "fire",
     "Households whose main cooking fuel is LPG (Census 2021, Hhld07). Most of the rest cook on firewood.", icon="l-amenities")),
    ("firewood", lambda p: p["firewood"], lens("firewood", "life", "Cooks with firewood", "🪵", "share of households", "pct", "linear", "neutral", "green",
     "Households whose main cooking fuel is firewood (Census 2021, Hhld07).", icon="l-forest")),
    ("electricity", lambda p: p["electricity"], lens("electricity", "life", "Electric light", "💡", "share of households", "pct", "linear", "good", "gold",
     "Households whose main source of lighting is grid electricity (Census 2021, Hhld08; solar is counted separately).", icon="l-plant")),
    ("piped_water", lambda p: p["piped_water"], lens("piped_water", "life", "Piped water", "🚰", "share of households", "pct", "linear", "good", "blue",
     "Households whose main drinking water is a tap or piped supply (Census 2021, Hhld06).", icon="l-amenities")),
    ("flush_toilet", lambda p: p["flush_toilet"], lens("flush_toilet", "life", "Flush toilet", "🚽", "share of households", "pct", "linear", "good", "teal",
     "Households using a flush toilet, to a sewer or a septic tank (Census 2021, Hhld09).", icon="l-uninsured")),
]

RELIGION_COLORS = {"Hindu": "#e07b39", "Bouddha": "#e8c547", "Islam": "#3f9c5a", "Kirat": "#9a5fc0",
                   "Christian": "#4a86d6", "Prakriti": "#7aa83c", "Bon": "#b0473f"}
RELIGION_NAMES = {"Bouddha": "Buddhist", "Islam": "Muslim"}
PALETTE = ["#e07b39", "#4a86d6", "#3f9c5a", "#e8c547", "#9a5fc0", "#d1495b", "#5bc0be", "#f4a6c0", "#8c6d46",
           "#a3c94a", "#1f4e8c", "#c9a43a", "#7fd1a8", "#6b4a8a", "#a8794a"]


def category_lens(lid, name, emoji, counts_by_pal, top_n, desc, note, colors=None, rename=None):
    """(metadata, {palika: counts}) for a 'largest group' lens with the top_n groups nationally + Other."""
    totals = Counter()
    for c in counts_by_pal.values():
        totals.update(c or {})
    top = [k for k, _ in totals.most_common(top_n)]
    rename = rename or {}
    cats = []
    for k, key in enumerate(top):
        color = (colors or {}).get(key) or PALETTE[k % len(PALETTE)]
        cats.append({"id": norm(key) or f"c{k}", "name": rename.get(key, key), "color": color})
    cats.append({"id": "other", "name": "Other", "color": "#8a8378"})
    meta = {"id": lid, "group": "faith", "name": name, "icon": "l-faith-tradition", "emoji": emoji, "unit": "largest group",
            "format": "category", "scale": "linear", "higher_is": "neutral", "categories": cats,
            "ramp": [c["color"] for c in cats], "domain": [0, len(cats) - 1], "source": "np_census_social",
            "description": desc, "note": note}
    index = {key: k for k, key in enumerate(top)}
    return meta, index


def percentile_domain(values, log):
    vals = sorted(v for v in values if v is not None and (v > 0 or not log))
    if not vals:
        return None
    lo, hi = vals[int(0.02 * (len(vals) - 1))], vals[int(0.98 * (len(vals) - 1))]
    lo, hi = _nice(lo, False), _nice(hi, True)
    return [lo, hi] if hi > lo else [lo, _nice(vals[-1], True)]


def _nice(v, up):
    if v == 0:
        return 0
    mag = 10 ** (math.floor(math.log10(abs(v))) - 1)
    return round((math.ceil if up else math.floor)(v / mag) * mag, 10)


DOMAIN_NOTE = " Colours span the 2nd–98th percentile of hexes; values beyond are drawn at the end colours."


def build() -> None:
    import json
    from ..core.paths import WEB_DATA

    world = load_interim("_world")
    census = load_interim("np_census2021")
    social = load_interim("np_census_social")
    c2011 = load_interim("np_census2011")
    grid = HexGrid(**world["grid"])
    samples = world["county_samples"]
    areas, names = census["areas"], census["names"]
    codes = world["counties"]
    hex_area_km2 = 1.5 * math.sqrt(3) * (grid.radius * UNIT_KM) ** 2
    m2011 = match_2011(names, c2011["palikas"])

    # GDP per person from the cities file where the palika is a city; for the others, estimate the same way.
    from .gdp import area_gdp, load_gdp
    gdp = load_gdp()

    pal = []
    for code in codes:
        key = "L" + code
        rec = areas.get(key)
        if not rec:
            pal.append(None)
            continue
        pop = rec["Indv01_PopulationBySex"]["total"]
        prof = profile(rec)
        g = area_gdp(gdp, rec, names[key]["prov"]) if gdp else {}
        prof["gdp_pc"] = round(g["total"] / pop) if g.get("total") and pop else None
        prof["growth"] = growth(pop, (m2011.get(key) or {}).get("population"))
        pal.append({"pop": pop, "prof": prof, "name": names[key]["name"], "district": names[key]["district"]})

    total_hits = Counter(k for s in samples for k in s if k >= 0)
    weights: list[list[tuple[int, float]]] = [[] for _ in range(grid.size)]
    density = [None] * grid.size
    for i, s in enumerate(samples):
        if not s:
            continue
        parts = [(k, pal[k]["pop"] * hits / total_hits[k]) for k, hits in Counter(x for x in s if x >= 0).items() if pal[k]]
        weights[i] = parts
        if parts:
            land = sum(1 for x in s if x >= 0) or 1
            density[i] = round(sum(p for _, p in parts) / (hex_area_km2 * land / len(s)), 2)
    missing = [codes[k] for k, p in enumerate(pal) if p and not total_hits[k]]
    if missing:
        print(f"    {len(missing)} local levels no hex samples: {missing[:10]}")

    lenses = [
        {"id": "density", "group": "people", "name": "Population", "icon": "l-people", "emoji": "👥",
         "unit": "people / km²", "format": "int", "scale": "log", "ramp": SEQ["magma"], "higher_is": "neutral",
         "source": "np_census2021",
         "description": "Residents per km². Each local level's population (Census 2021) is spread over its hexes in "
         "proportion to how much of it each hex covers.",
         "values": density}
    ]
    for lid, f, meta in PALIKA_LENSES:
        values = [None] * grid.size
        for i, parts in enumerate(weights):
            vals = [(f(pal[k]["prof"]), p) for k, p in parts]
            vals = [(v, p) for v, p in vals if v is not None]
            wsum = sum(p for _, p in vals)
            if wsum:
                v = sum(v * p for v, p in vals) / wsum
                values[i] = round(v, 4) if meta["format"] == "pct" else round(v, 1 if abs(v) < 1000 else 0)
        lenses.append({**meta, "values": values})

    # --- categorical lenses from religion, mother tongue and caste ----------------------------------------
    def counts_for(book):
        out = {}
        tab = social[book]
        for k, code in enumerate(codes):
            n = names.get("L" + code)
            if not n:
                continue
            rec = tab.get(f"L|{_dist_key(n['district'], tab)}|{n['name']}")
            out[k] = (rec or {}).get("counts")
        return out

    for book, lid, name, emoji, top_n, desc, note, colors, rename in [
        ("religion", "faith_tradition", "Largest religion", "🛕", 7,
         "The religion with the most followers in each hex (Census 2021: each local level's counts × its share of the hex).",
         "Religion as reported on census day; Nepal counts everyone, so the shares are of all residents.", RELIGION_COLORS, RELIGION_NAMES),
        ("mother_tongue", "mother_tongue", "Mother tongue", "🗣️", 14,
         "The most common mother tongue in each hex (Census 2021 counts 124 languages).",
         "Mother tongue, not the languages people speak: most Nepalis also speak Nepali.", None, {"Nepalbhasha(Newari)": "Newar (Nepal Bhasa)"}),
        ("caste", "caste", "Largest caste/ethnic group", "👪", 14,
         "The caste or ethnic group with the most people in each hex (Census 2021 counts 142 groups).",
         "Self-reported group; the largest group is often well under half of a place's people.", None, None),
    ]:
        by_pal = counts_for(book)
        meta, index = category_lens(lid, name, emoji, by_pal, top_n, desc, note, colors, rename)
        values = [None] * grid.size
        for i, s in enumerate(samples):
            if not s:
                continue
            tot = Counter()
            for k, hits in Counter(x for x in s if x >= 0).items():
                c = by_pal.get(k)
                if c and total_hits[k]:
                    share = hits / total_hits[k]
                    for cat, n in c.items():
                        tot[index.get(cat, len(index))] += n * share
            if tot:
                values[i] = tot.most_common(1)[0][0]
        lenses.append({**meta, "values": values})
        print(f"    {lid}: {len(index)} groups + other; {sum(1 for c in by_pal.values() if c)} local levels matched")

    # Hindu / Buddhist / Nepali-speaker shares
    for book, lid, name, emoji, cat, ramp, desc in [
        ("religion", "faith", "Hindu", "🕉️", "Hindu", "fire", "Share of residents who are Hindu (Census 2021)."),
        ("religion", "buddhist", "Buddhist", "☸️", "Bouddha", "gold", "Share of residents who are Buddhist (Census 2021)."),
        ("mother_tongue", "nepali", "Nepali mother tongue", "🇳🇵", "Nepali", "teal", "Share of residents whose mother tongue is Nepali (Census 2021)."),
    ]:
        by_pal = counts_for(book)
        values = [None] * grid.size
        for i, parts in enumerate(weights):
            vals = []
            for k, p in parts:
                c = by_pal.get(k)
                tot = pal[k]["pop"]
                if c is not None and tot:
                    vals.append(((c.get(cat) or 0) / tot, p))
            wsum = sum(p for _, p in vals)
            if wsum:
                values[i] = round(sum(v * p for v, p in vals) / wsum, 4)
        lenses.append({"id": lid, "group": "faith", "name": name, "icon": "l-faith", "emoji": emoji, "unit": "share of residents",
                       "format": "pct", "scale": "linear", "higher_is": "neutral", "ramp": SEQ[ramp], "source": "np_census_social",
                       "description": desc, "values": values})

    # --- land lenses from the map itself -------------------------------------------------------------------
    pct, cover, owner = world["pct"], world["cover"], world["owner"]
    for lid, keys, name, emoji, ramp, icon, desc in [
        ("forest", ["forest"], "Forest", "🌲", "green", "l-forest", "Share of the hex under tree cover (ESA WorldCover 2021)."),
        ("farmland", ["crop"], "Farmland", "🌾", "gold", "l-farmland", "Share of the hex under cropland (ESA WorldCover 2021), Terai fields and hill terraces."),
        ("developed", ["developed"], "Built-up", "🏙️", "fire", "l-developed", "Share of the hex that is built up (ESA WorldCover 2021)."),
    ]:
        values = [round(sum(pct[k][i] for k in keys) / 100, 2) if owner[i] >= 0 and cover[i] else None for i in range(grid.size)]
        lenses.append({"id": lid, "group": "land", "name": name, "icon": icon, "emoji": emoji, "unit": "share of land",
                       "format": "pct", "scale": "linear", "higher_is": "neutral", "ramp": SEQ[ramp], "source": "worldcover",
                       "description": desc, "values": values})
    elev = world["elev"]
    lenses.append({"id": "elevation", "group": "land", "name": "Elevation", "icon": "l-zone", "emoji": "🏔️", "unit": "metres",
                   "format": "int", "scale": "linear", "higher_is": "neutral",
                   "ramp": ["#1f4d2b", "#5c8a3a", "#c8b866", "#a8794a", "#7a6a5a", "#e8eef2"], "source": "terrain_tiles",
                   "description": "Mean elevation of the hex (Terrain Tiles). Nepal climbs from about 60 m in the Terai to 8,849 m at Sagarmatha (Everest) within some 150 km.",
                   "values": [elev[i] if owner[i] >= 0 else None for i in range(grid.size)], "domain": [0, 6000]})

    for l in lenses:
        if l["format"] == "category" or "domain" in l:
            continue
        dom = percentile_domain(l["values"], l["scale"] == "log")
        l["domain"] = dom or [0, 1]
        if l["id"] in ("growth",):
            m = max(abs(dom[0]), abs(dom[1])) if dom else 1
            l["domain"] = [-m, m]
        if l["id"] == "sex_ratio" and dom:
            m = max(abs(dom[0] - 100), abs(dom[1] - 100))
            l["domain"] = [round(100 - m), round(100 + m)]
        l["description"] = l["description"] + DOMAIN_NOTE
    write_web("lenses.json", {"vintage": "Census 2021", "groups": GROUPS, "lenses": lenses})
    print(f"    {len(lenses)} lenses")


def _dist_key(nso_district: str, tab: dict) -> str:
    """The district label as the social workbooks spell it (they use title case, sometimes with trailing spaces)."""
    want = norm(nso_district)
    for key in tab:
        if key.startswith("D|") and norm(key[2:]) == want:
            return key[2:]
    return nso_district
