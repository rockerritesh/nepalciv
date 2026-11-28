"""Nepal National Population and Housing Census 2021 (NSO), long-form tables as CSV, by local level.

Each NSO CSV has one row per area and breakdown: the nation (prov=dist=gapa=0), 7 provinces (dist=0), 77 district
totals (gapa=0), 753 local levels (palikas) and, per district, an "institutional" row (gapa=99: barracks, prisons,
hostels) that belongs to no palika. Some tables add sex and/or age-group columns; the "total" breakdown is code 0
(occupation uses -1 for its total row).

Area keys in the interim: "N" nation, "P<prov>", "D<dist>", "L<dist>-<gapa>" (gapa is NSO's sequence number of the
palika inside its district, not an official code). Palikas carry their NSO names so the boundary builder can match them.
"""

from __future__ import annotations

import csv
import io

from ..core.source import Source, SourceInfo

BASE = "https://censusresults.nsonepal.gov.np/files/longform-dataset/"
TABLES = [
    "Indv01_PopulationBySex",
    "Indv04_PopulationByFiveYear",
    "Indv17_PopulationByLiteracyStatus",
    "Indv18_PopulationByEduLevel",
    "Indv22_PopulationByPlaceOfBirth",
    "Indv53_PopulationByEcoActivity",
    "Indv55_PopulationByOccupation",
    "Indv56_PopulationByIndustry",
    "Hhld01_OwnershipOfHouse",
    "Hhld06_SourceOfDrinkingWater",
    "Hhld07_TypeOfCookingFuel",
    "Hhld08_SourceOfLighting",
    "Hhld09_TypeOfToiletUsed",
    "Hhld10_HouseholdFacility",
    "Hhld17_AbsentHousehold",
    "Hhld19_AbsentPopnByCountry",
    "Hhld20_AbsentPopnByReasonOfAbsence",
]
# Columns that name a breakdown (their "total" code is 0, or -1 for occupation) or describe the area.
DIMS = {"sex", "agegrp", "ind1", "occ1"}
NAME_COLS = {"provname", "dname", "gapaname", "sexname", "agegrpname", "indname", "occname"}
# Tables whose per-category rows we keep (category column, label column); all other tables keep total rows only.
BY_CATEGORY = {
    "Indv55_PopulationByOccupation": ("occ1", "occname"),
    "Indv56_PopulationByIndustry": ("ind1", "indname"),
}
BY_AGE = {"Indv04_PopulationByFiveYear", "Indv18_PopulationByEduLevel", "Indv53_PopulationByEcoActivity"}


def _num(v: str):
    v = v.strip()
    if v == "":
        return None
    try:
        f = float(v)
    except ValueError:
        return None
    return int(f) if f.is_integer() else f


def area_key(prov: int, dist: int, gapa: int) -> str | None:
    if prov == 0:
        return "N"
    if dist == 0:
        return f"P{prov}"
    if gapa == 0:
        return f"D{dist}"
    if gapa == 99:
        return f"I{dist}"  # institutional population of the district
    return f"L{dist}-{gapa}"


def read_table(text: str) -> list[dict]:
    """Rows of an NSO CSV as dicts (skips the title lines some tables have above the 'prov,' header)."""
    lines = text.splitlines()
    start = next(k for k, line in enumerate(lines) if line.lstrip('"').startswith("prov"))
    return list(csv.DictReader(io.StringIO("\n".join(lines[start:]))))


class NpCensus2021(Source):
    info = SourceInfo(
        id="np_census2021",
        title="National Population and Housing Census 2021: long-form tables by local level",
        publisher="National Statistics Office (NSO), Government of Nepal",
        homepage="https://censusresults.nsonepal.gov.np/downloads/census-dataset",
        license="© National Statistics Office, Nepal. Published statistics, used here with attribution; no reuse licence is stated.",
        description="Population, households, age, literacy, education, place of birth, economic activity, occupation and "
        "industry of the usually economically active (10+), housing, drinking water, cooking fuel, lighting, toilets, "
        "household facilities and the absent population (people living abroad) for the nation, 7 provinces, 77 districts "
        "and 753 local levels. Census day: 25 November 2021 (Mangsir 9, 2078 BS).",
        used_for=["City, palika, district and province populations", "Yields (workers by industry)", "Citizens",
                  "People and prosperity lenses", "Absentee (migration) figures"],
    )

    def fetch(self, force=False):
        for t in TABLES:
            self.download(BASE + t + ".csv", t + ".csv", force=force)

    def process(self):
        areas: dict[str, dict] = {}
        names: dict[str, dict] = {}
        for t in TABLES:
            rows = read_table((self.raw_dir / f"{t}.csv").read_text(encoding="utf-8-sig"))
            cat = BY_CATEGORY.get(t)
            for r in rows:
                try:
                    key = area_key(int(r["prov"]), int(r["dist"]), int(r["gapa"]))
                except (KeyError, ValueError):
                    continue
                if key is None:
                    continue
                if key.startswith("L") and key not in names:
                    names[key] = {"name": r.get("gapaname", "").strip(), "district": r.get("dname", "").strip(),
                                  "prov": int(r["prov"]), "dist": int(r["dist"]), "gapa": int(r["gapa"])}
                if key.startswith("D") and key not in names:
                    names[key] = {"name": r.get("dname", "").strip(), "prov": int(r["prov"]), "dist": int(r["dist"])}
                dims = {d: int(r[d]) for d in DIMS if d in r and r[d].strip() not in ("",)}
                values = {k: _num(v) for k, v in r.items() if k not in DIMS and k not in NAME_COLS and k not in ("prov", "dist", "gapa")}
                rec = areas.setdefault(key, {})
                sex_total = dims.get("sex", 0) == 0
                if cat:
                    code_col, label_col = cat
                    code = dims.get(code_col)
                    if sex_total and code is not None:
                        rec.setdefault(t, {})[str(code)] = {"label": r[label_col].strip(), **values}
                    continue
                if t in BY_AGE:
                    if sex_total and "agegrp" in dims:
                        rec.setdefault(t, {})[str(dims["agegrp"])] = {"label": r.get("agegrpname", "").strip(), **values}
                    continue
                if sex_total and dims.get("agegrp", 0) == 0:
                    rec[t] = values
            print(f"    {t}: {len(rows)} rows")
        n_pal = sum(k.startswith("L") for k in areas)
        print(f"    {len(areas)} areas ({n_pal} palikas)")
        return {
            "vintage": "Census 2021 (NSO)",
            "_files": [t + ".csv" for t in TABLES],
            "names": names,
            "areas": areas,
        }
