"""Census 2021 religion, mother tongue and caste/ethnicity by local level (NSO workbooks), and the 2011 census
population of the same 753 local levels (old NSO workbook, via the Internet Archive) for growth."""

from __future__ import annotations

from ..core.source import Source, SourceInfo
from ..core.xlsx import Workbook

BASE = "https://censusresults.nsonepal.gov.np/files/caste/"
BOOKS = {"religion": "Religion_NPHC_2021", "mother_tongue": "Mother_Tongues_NPHC_2021", "caste": "Cast_Ethinicity_NPHC_2021"}
SHEET = "Prov_District_local level"


def _clean(s) -> str:
    return " ".join(str(s or "").split())


def hierarchy_rows(rows: list[list]):
    """Yield (level, name) headers and data rows from NSO's indented sheets: column 0 nation, 1 province,
    2 district, 3 palika; data rows have their label in column 4."""
    for r in rows:
        r = list(r) + [None] * (6 - len(r))
        head = [k for k in range(4) if _clean(r[k])]
        if head and not _clean(r[4]) and not any(isinstance(v, (int, float)) for v in r[5:]):
            yield "head", head[0], _clean(r[head[0]])
        elif _clean(r[4]):
            yield "data", _clean(r[4]), r[5:]


class NpCensusSocial(Source):
    info = SourceInfo(
        id="np_census_social",
        title="Census 2021: religion, mother tongue and caste/ethnicity by local level",
        publisher="National Statistics Office (NSO), Government of Nepal",
        homepage="https://censusresults.nsonepal.gov.np/",
        license="© National Statistics Office, Nepal. Published statistics, used here with attribution; no reuse licence is stated.",
        description="Population by religion (10 religions), by mother tongue (124 languages) and by caste/ethnic group "
        "(142 groups) for every local level. Counts are of everyone enumerated, by self-report on census day.",
        used_for=["Faith lens", "Mother-tongue lens", "Largest caste/ethnic group lens", "City View"],
    )

    def fetch(self, force=False):
        for name in BOOKS.values():
            self.download(BASE + name + ".xlsx", name + ".xlsx", force=force, expect_binary=True)

    def process(self):
        out = {}
        for key, name in BOOKS.items():
            wb = Workbook(self.raw_dir / f"{name}.xlsx")
            rows = wb.rows(SHEET)
            areas: dict[str, dict] = {}
            prov = dist = None
            cur = None
            if key == "religion":
                header = next(r for r in rows[:8] if len(r) > 8 and r[7] == "Hindu")
                cats = [_clean(v) for v in header[7:] if _clean(v)]
            for kind, a, b in hierarchy_rows(rows):
                if kind == "head":
                    level, label = a, b
                    if level == 1:
                        prov, dist, cur = label, None, None
                    elif level == 2:
                        dist, cur = label, None
                        cur = areas.setdefault(f"D|{dist}", {"province": prov, "district": dist, "name": dist})
                    elif level == 3:
                        cur = areas.setdefault(f"L|{dist}|{label}", {"province": prov, "district": dist, "name": label})
                    else:
                        cur = None
                    continue
                if cur is None:
                    continue
                label, vals = a, b
                if key == "religion":
                    if label == "Total":  # Total row: total population, then one count per religion
                        nums = [v if isinstance(v, (int, float)) else None for v in vals[1:2 + len(cats)]]
                        cur["total"] = nums[0]
                        cur["counts"] = {c: n for c, n in zip(cats, nums[1:]) if n}
                else:
                    total = vals[0] if isinstance(vals[0], (int, float)) else None
                    if label.lower().startswith("all ") or label.lower() == "total":
                        cur["total"] = total
                    elif total:
                        cur.setdefault("counts", {})[label] = total
            out[key] = areas
            n_pal = sum(k.startswith("L|") for k in areas)
            print(f"    {key}: {len(areas)} areas ({n_pal} local-level rows)")
        return {"vintage": "Census 2021 (NSO)", "_files": [n + ".xlsx" for n in BOOKS.values()], **out}


WAYBACK = ("https://web.archive.org/web/2022id_/https://censusnepal.cbs.gov.np/Ajax/DownloadDoc?documentPath="
           "C%3A%5Cinetpub%5Cwwwroot%5CCENSUS.LIVE%5CDOCS%5CDocuments%5C271c0c30-33a8-40ef-9cd2-dd0cdb2c7312.xlsx"
           "&documentName=Population%20Gaunpalika%20and%20Ward%20Level%202011.xlsx")
FILE_2011 = "population_gaunpalika_ward_2011.xlsx"


class NpCensus2011(Source):
    info = SourceInfo(
        id="np_census2011",
        title="Census 2011 population by local level (on the 2017 local-level map)",
        publisher="Central Bureau of Statistics (now NSO), Government of Nepal; copy from the Internet Archive (July 2022)",
        homepage="https://censusnepal.cbs.gov.np/",
        license="© Central Bureau of Statistics, Nepal. Published statistics, used here with attribution.",
        description="The 2011 census population re-tabulated by CBS for the 753 local levels created in 2017, ward by "
        "ward. It uses the 75 districts of the time (Nawalparasi and Rukum were each split in two in 2015). Excludes "
        "the institutional population, like the local-level totals of 2021.",
        used_for=["Population growth 2011–2021"],
    )

    def fetch(self, force=False):
        self.download(WAYBACK, FILE_2011, force=force, expect_binary=True)

    def process(self):
        wb = Workbook(self.raw_dir / FILE_2011)
        rows = wb.rows(next(iter(wb.sheets)))
        out, dist, pal = [], None, None
        for r in rows:
            r = list(r) + [None] * (6 - len(r))
            a = _clean(r[0])
            if a.startswith("District:-"):
                dist = a.split(":-", 1)[1].strip()
                pal = _clean(r[4]).split(":-", 1)[1].strip() if ":-" in _clean(r[4]) else None
            elif a == "Total" and dist and pal:
                out.append({"district": dist, "name": pal, "households": r[1], "population": r[2]})
                pal = None
        print(f"    {len(out)} local levels, population {sum(x['population'] or 0 for x in out):,}")
        return {"vintage": "Census 2011 (CBS), local levels of 2017", "_files": [FILE_2011], "palikas": out}
