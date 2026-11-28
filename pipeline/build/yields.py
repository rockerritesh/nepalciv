"""The game-concept → real-data mapping, in one place (Nepal).

Each yield is defined once here and exported to the browser, so the UI and the Almanac always describe exactly what
was computed. Gold is GDP (NSO provincial accounts; below the province it is an estimate, see gdp.py); the other
yields count the usually economically active population (10+) by industry where they live (Census 2021, Indv56).

Money keeps the US original's unit keyword "usd" in the data files (the front end formats it), but every amount here
is in Nepali rupees (NPR).
"""

from __future__ import annotations

# Census 2021 Indv56 industry codes (ISIC Rev. 4 sections A-U) → key, label.
INDUSTRY_CODES = {
    "agriculture": (1, "Agriculture, forestry & fishing"),
    "mining": (2, "Mining & quarrying"),
    "manufacturing": (3, "Manufacturing"),
    "electricity": (4, "Electricity & gas"),
    "water": (5, "Water supply & waste management"),
    "construction": (6, "Construction"),
    "trade": (7, "Wholesale & retail trade, vehicle repair"),
    "transportation": (8, "Transport & storage"),
    "accommodation": (9, "Hotels & restaurants"),
    "information": (10, "Information & communication"),
    "finance": (11, "Finance & insurance"),
    "real_estate": (12, "Real estate"),
    "professional": (13, "Professional, scientific & technical"),
    "admin": (14, "Administrative & support services"),
    "public_admin": (15, "Public administration & defence"),
    "education": (16, "Education"),
    "health": (17, "Health & social work"),
    "arts": (18, "Arts, entertainment & recreation"),
    "other": (19, "Other services"),
    "households": (20, "Households as employers"),
    "extraterritorial": (21, "International organisations"),
}
INDUSTRIES = {k: label for k, (_, label) in INDUSTRY_CODES.items()}

YIELDS = [
    {
        "key": "food",
        "icon": "y-food",
        "emoji": "🌾",
        "label": "Food",
        "color": "#7fbf3f",
        "unit": "workers",
        "industries": ["agriculture"],
        "description": "Workers in agriculture, forestry & fishing, counted where they live (Census 2021, usually "
        "economically active population aged 10+ by industry).",
    },
    {
        "key": "production",
        "icon": "y-production",
        "emoji": "⚙️",
        "label": "Production",
        "color": "#d9823b",
        "unit": "workers",
        "industries": ["manufacturing", "construction", "mining", "electricity", "water"],
        "description": "Workers in manufacturing, construction, mining, electricity & gas, and water & waste, counted "
        "where they live (Census 2021).",
    },
    {
        "key": "gold",
        "icon": "y-gold",
        "emoji": "💰",
        "label": "Gold",
        "color": "#f2c94c",
        "unit": "usd",
        "industries": [],
        "description": "Gross domestic product per year in Nepali rupees at current prices (NSO provincial accounts). "
        "Nepal publishes GDP only for the nation and the 7 provinces, so for cities and local levels it is an estimate "
        "(≈): each province's GDP in each industry, split by the area's share of the province's workers in that "
        "industry (Census 2021).",
    },
    {
        "key": "science",
        "icon": "y-science",
        "emoji": "🔬",
        "label": "Science",
        "color": "#4fa3e0",
        "unit": "workers",
        "industries": ["professional", "information"],
        "description": "Workers in professional, scientific & technical services and in information & communication, "
        "counted where they live (Census 2021).",
    },
    {
        "key": "culture",
        "icon": "y-culture",
        "emoji": "🎭",
        "label": "Culture",
        "color": "#b07ce0",
        "unit": "workers",
        "industries": ["arts", "accommodation"],
        "description": "Workers in arts, entertainment & recreation and in hotels & restaurants (Nepal's tourism "
        "trades), counted where they live (Census 2021).",
    },
]

IND = "Indv56_PopulationByIndustry"


def _get(rec: dict, table: str, col: str):
    t = rec.get(table)
    return t.get(col) if isinstance(t, dict) else None


def _share(num, den, digits=4):
    return round(num / den, digits) if num is not None and den else None


def industries(rec: dict) -> dict[str, int | None]:
    """Workers per industry (Census 2021 Indv56, both sexes, all ages); None when the table is missing."""
    t = rec.get(IND) or {}
    return {k: (t[str(code)]["rowtotal"] if str(code) in t else None) for k, (code, _) in INDUSTRY_CODES.items()}


def median_age(rec: dict) -> float | None:
    """Median age, interpolated inside the 5-year group that holds the middle person (Indv04)."""
    t = rec.get("Indv04_PopulationByFiveYear") or {}
    groups = sorted((int(k), v["rowtotal"]) for k, v in t.items() if k != "0" and v.get("rowtotal") is not None)
    total = sum(n for _, n in groups)
    if not total:
        return None
    half, run = total / 2, 0
    for k, n in groups:
        lo = (k - 1) * 5
        if run + n >= half and n:
            return round(lo + 5 * (half - run) / n, 1)
        run += n
    return None


def pop_25plus(rec: dict) -> int | None:
    """Residents aged 25+ (Indv04 five-year groups 25-29 and up)."""
    t = rec.get("Indv04_PopulationByFiveYear") or {}
    vals = [v.get("rowtotal") or 0 for k, v in t.items() if k.isdigit() and int(k) >= 6]
    return sum(vals) if vals else None


def degree_share(rec: dict) -> float | None:
    """Share of people aged 25+ with a bachelor's degree or higher (Indv18 'graduate' + 'post-graduate').

    Indv18 covers only people who ever attended school, so the denominator is all residents aged 25+ (Indv04)."""
    t = rec.get("Indv18_PopulationByEduLevel") or {}
    num = sum((v.get("g_graduat") or 0) + (v.get("h_pgraduat") or 0) for k, v in t.items() if k.isdigit() and int(k) >= 14)
    return _share(num if t else None, pop_25plus(rec))


def labour(rec: dict) -> tuple[int | None, float | None]:
    """(employed, unemployment rate) from Indv53 (all ages 10+)."""
    t = (rec.get("Indv53_PopulationByEcoActivity") or {}).get("0")
    if not t:
        return None, None
    emp = (t.get("emp_male") or 0) + (t.get("emp_feml") or 0)
    un = (t.get("unemp_male") or 0) + (t.get("unemp_feml") or 0)
    return emp, _share(un, emp + un)


def profile(rec: dict) -> dict:
    """Nepal's social profile of an area (the US original's income/rent/home-value slots)."""
    pop = _get(rec, "Indv01_PopulationBySex", "total")
    hh = _get(rec, "Indv01_PopulationBySex", "nHhld")
    male, female = _get(rec, "Indv01_PopulationBySex", "male"), _get(rec, "Indv01_PopulationBySex", "female")
    lit = rec.get("Indv17_PopulationByLiteracyStatus") or {}
    lit_den = (lit.get("rowtotal") or 0) - (lit.get("d_notstd") or 0)
    hh10 = rec.get("Hhld10_HouseholdFacility") or {}
    fuel = rec.get("Hhld07_TypeOfCookingFuel") or {}
    light = rec.get("Hhld08_SourceOfLighting") or {}
    water = rec.get("Hhld06_SourceOfDrinkingWater") or {}
    toilet = rec.get("Hhld09_TypeOfToiletUsed") or {}
    own = rec.get("Hhld01_OwnershipOfHouse") or {}
    born = rec.get("Indv22_PopulationByPlaceOfBirth") or {}
    absent = rec.get("Hhld17_AbsentHousehold") or {}
    dest = rec.get("Hhld19_AbsentPopnByCountry") or {}
    reason = rec.get("Hhld20_AbsentPopnByReasonOfAbsence") or {}
    other_dist = sum(born.get(k) or 0 for k in ("nb_othrDist_M", "nb_othrDist_H", "nb_othrDist_T", "nb_othrDist_NS")) if born else None
    return {
        "households": hh,
        "household_size": _share(pop, hh, 2),
        "sex_ratio": round(100 * male / female, 1) if male and female else None,
        "median_age": median_age(rec),
        "literacy": _share(lit.get("a_readwrite"), lit_den),
        "degrees": degree_share(rec),
        "internet": _share(hh10.get("g_Internet"), hh10.get("rowtotal")),
        "computer": _share(hh10.get("f_Computer"), hh10.get("rowtotal")),
        "motorcycle": _share(hh10.get("i_Motorcycle"), hh10.get("rowtotal")),
        "car": _share(hh10.get("h_CarJeep"), hh10.get("rowtotal")),
        "fridge": _share(hh10.get("l_Refrigerator"), hh10.get("rowtotal")),
        "lpg": _share(fuel.get("b_LPGas"), fuel.get("rowtotal")),
        "firewood": _share(fuel.get("a_firewood"), fuel.get("rowtotal")),
        "electricity": _share(light.get("a_Electricity"), light.get("rowtotal")),
        "piped_water": _share((water.get("a_TapPiped1") or 0) + (water.get("b_TapPiped2") or 0) if water else None, water.get("rowtotal")),
        "flush_toilet": _share((toilet.get("a_FlushToilet1") or 0) + (toilet.get("b_FlushToilet2") or 0) if toilet else None, toilet.get("rowtotal")),
        "no_toilet": _share(toilet.get("e_NoToilet"), toilet.get("rowtotal")),
        "home_owned": _share(own.get("a_Own"), own.get("rowtotal")),
        "renting": _share(own.get("b_Rented"), own.get("rowtotal")),
        "born_elsewhere": _share(other_dist, born.get("rowtotal")),
        "foreign_born": _share(born.get("fBorn"), born.get("rowtotal")),
        "absentees": absent.get("total"),
        "absentee_rate": _share(absent.get("total"), pop),
        "absent_households": _share(absent.get("absntHhld"), absent.get("TotHhld")),
        "absent_gulf": _share(dest.get("d_midleast"), dest.get("rowtotal")),
        "absent_india": _share(dest.get("a_india"), dest.get("rowtotal")),
        "absent_study": _share(reason.get("c_study"), reason.get("rowtotal")),
    }


def economy(rec: dict, gdp: dict | None = None) -> dict:
    """Yields + economic and social profile for one census area, plus optional GDP.

    `gdp` is {"total": npr|None, "year": str, "by_industry": {key: npr|None}, "estimated": bool}.
    """
    jobs = industries(rec)
    gdp = gdp or {}
    yields = {}
    for y in YIELDS:
        if y["key"] == "gold":
            yields["gold"] = gdp.get("total")
        else:
            vals = [jobs[k] for k in y["industries"]]
            yields[y["key"]] = None if any(v is None for v in vals) else sum(vals)
    employed, unemployment = labour(rec)
    workers = (rec.get(IND) or {}).get("0", {}).get("rowtotal")
    return {
        "population": _get(rec, "Indv01_PopulationBySex", "total"),
        "yields": yields,
        "jobs": jobs,
        "employed": workers if workers is not None else employed,
        "unemployment": unemployment,
        # The US original's housing slots have no Nepal census twin: kept as null so shared UI code stays happy.
        "median_income": None,
        "median_rent": None,
        "home_value": None,
        "rent_burden": None,
        **profile(rec),
        "gdp": gdp.get("total"),
        "gdp_year": gdp.get("year"),
        "gdp_by_industry": gdp.get("by_industry"),
        "gdp_undisclosed": None,
        "gdp_estimated": gdp.get("estimated"),
    }
