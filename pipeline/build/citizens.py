"""citizens.json: the City View's citizen mix per city, from Census 2021 local-level tables.

Rows (usaciv's keys, Nepal's categories):
* workforce — usually economically active 10+ by ISCO major occupation group (Indv55)
* age       — residents by age band (Indv04)
* education — adults 25+ by highest level (Indv18; people who never went to school, absent from Indv18, are added to
              the lowest band from Indv04's population 25+)
* nativity  — residents by place of birth (Indv22)
* commute   — not in Nepal's census: null
Figures use largest-remainder rounding so each row's icons add up exactly.
"""

from __future__ import annotations

import json

from ..core.paths import WEB_DATA
from ..core.store import load_interim, write_web
from .yields import pop_25plus

REQUIRES = ["np_census2021", "cities.json"]
PRODUCES = ["citizens.json"]

FIGURES = {"workforce": 20, "age": 10, "education": 10, "nativity": 10}
# usaciv figure key → (label, ISCO major groups)
WORKFORCE = [
    ("executive", "Managers", [1]),
    ("engineer", "Professionals", [2]),
    ("scholar", "Technicians & associate professionals", [3]),
    ("healer", "(not used: health workers are not a separate group)", []),
    ("service", "Service & sales workers, armed forces", [5, 0]),
    ("clerk", "Clerical support", [4]),
    ("farmer", "Farmers, foresters & fishers", [6]),
    ("builder", "Craft trades & labourers", [7, 9]),
    ("maker", "Machine operators & drivers", [8]),
]
AGE = [("child", "Children (0–14)", range(1, 4)), ("young", "Young (15–34)", range(4, 8)),
       ("midlife", "Middle age (35–59)", range(8, 13)), ("elder", "Elders (60+)", range(13, 21))]
EDU = [("less_than_hs", "Below SEE (incl. never schooled)", ["a_earlyedu", "b_primary", "c_lowrsecndry", "d_upprsecndry", "i_other", "j_nolevel"]),
       ("high_school", "SEE / SLC", ["e_slc"]), ("some_college", "Higher secondary (+2)", ["f_inter"]),
       ("bachelors", "Bachelor's", ["g_graduat"]), ("graduate", "Postgraduate", ["h_pgraduat"])]
NATIVITY = [("born_in_state", "This district", ["nb_samePalika", "nb_othrPalika"]),
            ("other_state", "Another district", ["nb_othrDist_M", "nb_othrDist_H", "nb_othrDist_T", "nb_othrDist_NS"]),
            ("native_abroad", "(not used)", []), ("foreign_born", "Another country", ["fBorn"])]
RULE = {"specialist_high": 1.5, "specialist_low": 0.67, "min_share": 0.01, "max_high": 4, "max_low": 2,
        "text": "A category is a speciality when its share is at least 1.5× Nepal's (up to 4) or at most 0.67× (up to 2); "
                "categories under 1% both here and nationally are skipped."}


def figures(counts: dict, n: int) -> dict:
    total = sum(counts.values())
    if not total:
        return {k: 0 for k in counts}
    raw = {k: v * n / total for k, v in counts.items()}
    out = {k: int(v) for k, v in raw.items()}
    for k in sorted(raw, key=lambda k: -(raw[k] - out[k]))[: n - sum(out.values())]:
        out[k] += 1
    return out


def row(counts: dict, n: int | None, extra=None) -> dict | None:
    total = sum(counts.values())
    if not total:
        return None
    r = {"total": total, "counts": counts, "shares": {k: round(v / total, 3) for k, v in counts.items()}}
    if n:
        r["figures"] = figures(counts, n)
    return {**r, **(extra or {})}


def rows_for(rec: dict) -> dict:
    occ = rec.get("Indv55_PopulationByOccupation") or {}
    work = {k: sum((occ.get(str(g)) or {}).get("rowtotal") or 0 for g in groups) for k, _, groups in WORKFORCE} if occ else {}
    ages = rec.get("Indv04_PopulationByFiveYear") or {}
    age = {k: sum((ages.get(str(g)) or {}).get("rowtotal") or 0 for g in rng) for k, _, rng in AGE} if ages else {}
    edu_t = rec.get("Indv18_PopulationByEduLevel") or {}
    edu = {}
    if edu_t:
        adult = [v for k, v in edu_t.items() if k.isdigit() and int(k) >= 14]
        edu = {k: sum(v.get(c) or 0 for v in adult for c in cols) for k, _, cols in EDU}
        attended = sum(v.get("rowtotal") or 0 for v in adult) - sum(v.get("k_notstd") or 0 for v in adult)
        p25 = pop_25plus(rec)
        if p25:
            edu["less_than_hs"] += max(0, p25 - attended - sum(v.get("k_notstd") or 0 for v in adult))
    born = rec.get("Indv22_PopulationByPlaceOfBirth") or {}
    nat = {k: sum(born.get(c) or 0 for c in cols) for k, _, cols in NATIVITY} if born else {}
    workforce = row(work, FIGURES["workforce"])
    age_row = row(age, FIGURES["age"])
    edu_row = row(edu, None, None)
    if edu_row:
        edu_row["bachelors_plus"] = round((edu["bachelors"] + edu["graduate"]) / edu_row["total"], 3)
    nat_row = row(nat, None)
    if nat_row:
        nat_row["foreign_born"] = nat_row["shares"]["foreign_born"]
        nat_row["born_in_state"] = nat_row["shares"]["born_in_state"]
    return {"workforce": workforce, "age": age_row, "commute": None, "education": edu_row, "nativity": nat_row}


def specialists(r: dict, nat: dict) -> list:
    hi, lo = [], []
    for name in ("workforce", "age", "education", "nativity"):
        a, b = r.get(name), nat.get(name)
        if not a or not b:
            continue
        for k, cnt in a["counts"].items():
            s = cnt / a["total"]
            ns = b["counts"][k] / b["total"]
            if (s < RULE["min_share"] and ns < RULE["min_share"]) or not ns:
                continue
            ratio = s / ns
            item = {"row": name, "key": k, "share": round(s, 3), "national": round(ns, 3), "ratio": round(ratio, 2)}
            if ratio >= RULE["specialist_high"]:
                hi.append(item)
            elif ratio <= RULE["specialist_low"]:
                lo.append(item)
    hi.sort(key=lambda x: -x["ratio"])
    lo.sort(key=lambda x: x["ratio"])
    return hi[: RULE["max_high"]] + lo[: RULE["max_low"]]


def build() -> None:
    census = load_interim("np_census2021")["areas"]
    cities = json.loads((WEB_DATA / "cities.json").read_text())
    national = rows_for(census["N"])
    out_cities = {}
    for c in cities:
        rec = census.get("L" + c["id"])
        if not rec:
            out_cities[c["id"]] = None
            continue
        r = rows_for(rec)
        r["specialists"] = specialists(r, national)
        r["reliable"] = True  # a full census count, not a sample
        out_cities[c["id"]] = r
    groups = {
        "workforce": [{"key": k, "label": lab, "icon": f"c-{k}", "lines": f"Indv55 ISCO groups {g}"} for k, lab, g in WORKFORCE],
        "age": [{"key": k, "label": lab, "icon": f"c-{k}", "lines": "Indv04"} for k, lab, _ in AGE],
        "commute": [],
        "education": [{"key": k, "label": lab, "icon": f"c-{k}", "lines": "Indv18 " + "+".join(cols)} for k, lab, cols in EDU],
        "nativity": [{"key": k, "label": lab, "icon": f"c-{k}", "lines": "Indv22 " + "+".join(cols)} for k, lab, cols in NATIVITY],
    }
    write_web("citizens.json", {
        "version": 1, "vintage": "Census 2021 (NSO)", "year": 2021, "sources": ["np_census2021"],
        "figures": {"workforce": FIGURES["workforce"], "age": FIGURES["age"], "commute": 10},
        "rows": {"workforce": "Usually economically active 10+ by occupation", "age": "Residents by age",
                 "commute": "Not in Nepal's census", "education": "Adults 25+ by highest level", "nativity": "Residents by place of birth"},
        "groups": groups, "rule": RULE, "national": {**national, "specialists": []}, "cities": out_cities,
    })
    print(f"    {sum(1 for v in out_cities.values() if v)} cities; Nepal workforce shares "
          + ", ".join(f"{k} {v:.0%}" for k, v in national["workforce"]["shares"].items() if v))
