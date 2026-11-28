"""Provincial gross value added by industry and GDP (NSO provincial accounts), current prices."""

from __future__ import annotations

from ..core.source import Source, SourceInfo
from ..core.xlsx import Workbook

URL = "https://giwmscdnone.gov.np/media/files/RNA_2025_Tablel_1uxkwge.xlsx"
FILE = "RNA_2025_Table1.xlsx"
PROVINCE_COLS = {"Koshi": "1", "Madhes": "2", "Bagamati": "3", "Gandaki": "4", "Lumbini": "5", "Karnali": "6", "Sudur Pashchim": "7"}
# ISIC section → key (yields.INDUSTRY_CODES keys; M+N and R-U are merged in the published table or here).
SECTIONS = {
    "A": "agriculture", "B": "mining", "C": "manufacturing", "D": "electricity", "E": "water", "F": "construction",
    "G": "trade", "H": "transportation", "I": "accommodation", "J": "information", "K": "finance", "L": "real_estate",
    "M": "professional_admin", "N": "professional_admin", "O": "public_admin", "P": "education", "Q": "health",
    "R, S, T, U": "other",
}
LABELS = {
    "agriculture": "Agriculture, forestry & fishing", "mining": "Mining & quarrying", "manufacturing": "Manufacturing",
    "electricity": "Electricity & gas", "water": "Water supply & waste", "construction": "Construction",
    "trade": "Wholesale & retail trade", "transportation": "Transport & storage", "accommodation": "Hotels & restaurants",
    "information": "Information & communication", "finance": "Finance & insurance", "real_estate": "Real estate",
    "professional_admin": "Professional, scientific, technical & support services", "public_admin": "Public administration & defence",
    "education": "Education", "health": "Health & social work", "other": "Arts, other services & households",
}


class NpGdp(Source):
    info = SourceInfo(
        id="np_gdp",
        title="Provincial gross value added by industrial division (current prices)",
        publisher="National Statistics Office (NSO), Government of Nepal",
        homepage="https://nsonepal.gov.np/",
        license="© National Statistics Office, Nepal. Published statistics, used here with attribution.",
        description="Gross value added at basic prices by ISIC section for each of the 7 provinces, taxes less subsidies on "
        "products, and GDP, in million rupees at current prices (fiscal years 2018/19–2024/25; the latest year is "
        "preliminary). The map uses the latest year. Below the province, GDP is an estimate (see the Gold yield).",
        used_for=["Gold yield (GDP) of the nation and provinces", "Estimated GDP of cities and local levels"],
    )

    def fetch(self, force=False):
        self.download(URL, FILE, force=force, expect_binary=True)

    def process(self):
        rows = Workbook(self.raw_dir / FILE).rows("Tables")
        head = next(k for k, r in enumerate(rows) if len(r) > 2 and r[2] == "Koshi")
        cols = {name: k for k, name in enumerate(rows[head]) if name in PROVINCE_COLS}
        years_bs, years_ad = rows[head + 1], rows[head + 2]
        span = cols["Madhes"] - cols["Koshi"]
        last = span - 1  # the latest year is the last column of each province's block
        year = str(years_ad[cols["Koshi"] + last]).strip()
        year_bs = str(years_bs[cols["Koshi"] + last]).strip()
        provinces = {code: {"gva": {}, "gdp": None, "gva_total": None, "taxes": None} for code in PROVINCE_COLS.values()}
        for r in rows[head + 3:]:
            label = str(r[1] or "").strip() if len(r) > 1 else ""
            sec = str(r[0] or "").strip() if r else ""
            if str(r[0] or "").startswith("Table 2"):
                break
            for name, code in PROVINCE_COLS.items():
                v = r[cols[name] + last] if len(r) > cols[name] + last else None
                if not isinstance(v, (int, float)):
                    continue
                v = round(v * 1e6)  # million rupees → rupees
                p = provinces[code]
                if sec in SECTIONS:
                    key = SECTIONS[sec]
                    p["gva"][key] = p["gva"].get(key, 0) + v
                elif label.startswith("Gross Domestic Product  (GDP) at basic") or label.startswith("Gross Domestic Product (GDP) at basic"):
                    p["gva_total"] = v
                elif label.startswith("Taxes less subsidies"):
                    p["taxes"] = v
                elif label.startswith("Gross Domestic Product (GDP)") or label.startswith("Gross Domestic Product  (GDP)"):
                    p["gdp"] = v
        nation = {"gdp": sum(p["gdp"] for p in provinces.values()), "gva": {}}
        for p in provinces.values():
            for k, v in p["gva"].items():
                nation["gva"][k] = nation["gva"].get(k, 0) + v
        for code, p in provinces.items():
            print(f"    province {code}: GDP Rs {p['gdp'] / 1e9:,.1f} bn, GVA {sum(p['gva'].values()) / 1e9:,.1f} bn")
        print(f"    Nepal {year}: GDP Rs {nation['gdp'] / 1e12:.2f} trillion")
        return {
            "vintage": f"NSO provincial accounts, FY {year} ({year_bs} BS, preliminary)",
            "_files": [FILE],
            "year": year,
            "unit": "NPR",
            "industries": LABELS,
            "nation": nation,
            "provinces": {c: {"gdp": p["gdp"], "gva": p["gva"], "taxes": p["taxes"]} for c, p in provinces.items()},
        }
