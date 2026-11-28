"""Landmarks for the wonders: UNESCO World Heritage sites in Nepal, the eight-thousanders and the protected areas
(Wikidata), and visitor counts from Nepal Tourism Statistics."""

from __future__ import annotations

import json
import urllib.parse

from ..core.source import Source, SourceInfo
from ..core.xlsx import Workbook

UNESCO_URL = ("https://data.unesco.org/api/explore/v2.1/catalog/datasets/whc001/records?where=iso_codes%20like%20%22np%22"
              "&limit=50&select=id_no,name_en,category,date_inscribed,geo_point_2d,components_list,area_hectares")
SPARQL = "https://query.wikidata.org/sparql?format=json&query="
PEAKS_Q = """SELECT ?item ?itemLabel (MAX(?e) AS ?elev) (SAMPLE(?c) AS ?coord) (SAMPLE(?p) AS ?prominence) WHERE {
  ?item wdt:P31/wdt:P279* wd:Q8502 ; wdt:P17 wd:Q837 ; wdt:P625 ?c ;
        p:P2044/psn:P2044/wikibase:quantityAmount ?e .
  OPTIONAL { ?item p:P2660/psn:P2660/wikibase:quantityAmount ?p . }
  FILTER(?e >= 8000)
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en". }
} GROUP BY ?item ?itemLabel ORDER BY DESC(?elev)"""
PROTECTED_Q = """SELECT ?item ?itemLabel (SAMPLE(?typeLabel) AS ?type) (SAMPLE(?c) AS ?coord) (SAMPLE(?a) AS ?area_km2) WHERE {
  ?item wdt:P31 ?t ; wdt:P17 wd:Q837 ; wdt:P625 ?c .
  ?t wdt:P279* wd:Q473972 .
  OPTIONAL { ?item p:P2046/psn:P2046/wikibase:quantityAmount ?a1 . BIND(?a1/1000000 AS ?a) }
  ?t rdfs:label ?typeLabel . FILTER(LANG(?typeLabel)="en")
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en". }
} GROUP BY ?item ?itemLabel ORDER BY ?type"""
# Wikidata's answer to PROTECTED_Q (CC0), kept so the build still works while the query service rate-limits.
PROTECTED_FALLBACK = [
    ("Q1478096", "Annapurna Conservation Area", "conservation area", 83.966667, 28.783333, 7629),
    ("Q1430446", "Bardiya National Park", "national park", 81.47, 28.47, 968),
    ("Q1413768", "Makalu Barun National Park", "national park", 87.11362679, 27.75693134, 2330),
    ("Q1189853", "Chitwan National Park", "national park", 84.333333, 27.5, 932),
    ("Q1419286", "Sagarmatha National Park", "national park", 86.693033, 27.891069, 1148),
    ("Q1425186", "Khaptad National Park", "national park", 80.99, 29.27, 255),
    ("Q2261049", "Shivapuri Nagarjun National Park", "national park", 85.39, 27.795, 158),
    ("Q1505993", "Shey Phoksundo National Park", "national park", 82.8456, 29.3581, 3555),
    ("Q1426076", "Rara National Park", "national park", 82.072222, 29.491667, 106),
    ("Q4855838", "Banke National Park", "national park", 81.9128, 28.1911, 550),
    ("Q1413754", "Langtang National Park", "national park", 85.5531, 28.1738, 1710),
    ("Q1350936", "Shuklaphanta National Park", "national park", 80.229, 28.8402, 305),
    ("Q1500633", "Parsa National Park", "national park", 84.333333, 27.466667, 499),
    ("Q1781934", "Koshi Tappu Wildlife Reserve", "wildlife reserve", 87.0, 26.65, 175),
    ("Q5270357", "Dhorpatan Hunting Reserve", "hunting reserve", 83.0237, 28.6231, 1325),
    ("Q4897001", "Blackbuck Conservation Area", "conservation area", 81.33, 28.25, None),
    ("Q4778193", "Api Nampa Conservation Area", "conservation area", 80.766, 29.875, None),
    ("Q5528146", "Gaurishankar Conservation Area", "conservation area", 86.36, 27.8, 2179),
    ("Q6750283", "Manaslu Conservation Area", "conservation area", 84.833333, 28.5, 1663),
    ("Q6361223", "Kanchenjunga Conservation Area", "conservation area", 87.9282, 27.7155, 2035),
]
TOURISM_URL = "https://giwmscdnone.gov.np/media/files/Nepal%20Tourism%20Statistics%202025_mkmdltz.xlsx"
TOURISM_FILE = "Nepal_Tourism_Statistics_2025.xlsx"


def _point(wkt: str):
    lon, lat = wkt.replace("Point(", "").rstrip(")").split()
    return float(lon), float(lat)


class NpLandmarks(Source):
    info = SourceInfo(
        id="np_landmarks",
        title="World Heritage sites (UNESCO) and peaks & protected areas (Wikidata)",
        publisher="UNESCO World Heritage Centre (open data portal); Wikidata contributors",
        homepage="https://data.unesco.org/",
        license="UNESCO data: CC BY-SA 3.0 IGO; Wikidata: CC0",
        description="Nepal's four World Heritage properties with their component sites (the seven monument zones of the "
        "Kathmandu Valley), the mountains of 8,000 m or more with their coordinates and prominence, and the national "
        "parks, reserves and conservation areas with their coordinates and area.",
        used_for=["Wonders: World Heritage sites, eight-thousanders, protected areas"],
    )

    def fetch(self, force=False):
        self.download(UNESCO_URL, "unesco_whc_nepal.json", force=force)
        self.download(SPARQL + urllib.parse.quote(PEAKS_Q), "wikidata_peaks.json", force=force,
                      headers={"Accept": "application/sparql-results+json"})
        try:
            self.download(SPARQL + urllib.parse.quote(PROTECTED_Q), "wikidata_protected.json", force=force,
                          headers={"Accept": "application/sparql-results+json"})
        except Exception as e:  # the query service rate-limits hard at times; process() falls back to PROTECTED_FALLBACK
            print(f"    Wikidata protected-area query failed ({e}); using the embedded copy")

    def process(self):
        unesco = json.loads((self.raw_dir / "unesco_whc_nepal.json").read_text())["results"]
        sites = []
        for x in unesco:
            comps = x.get("components_list")
            comps = json.loads(comps) if isinstance(comps, str) else comps or []
            sites.append({"id": str(x["id_no"]), "name": x["name_en"], "category": x["category"],
                          "inscribed": x.get("date_inscribed"), "area_ha": x.get("area_hectares"),
                          "lon": x["geo_point_2d"]["lon"], "lat": x["geo_point_2d"]["lat"],
                          "components": [{"name": c["name"], "ref": c["ref"], "lon": c["longitude"], "lat": c["latitude"]} for c in comps]})
        peaks = []
        for b in json.loads((self.raw_dir / "wikidata_peaks.json").read_text())["results"]["bindings"]:
            lon, lat = _point(b["coord"]["value"])
            prom = float(b["prominence"]["value"]) if "prominence" in b else None
            peaks.append({"qid": b["item"]["value"].rsplit("/", 1)[1], "name": b["itemLabel"]["value"],
                          "elev": float(b["elev"]["value"]), "prominence": prom, "lon": lon, "lat": lat})
        protected = []
        path = self.raw_dir / "wikidata_protected.json"
        bindings = json.loads(path.read_text())["results"]["bindings"] if path.exists() else []
        if not bindings:
            protected = [{"qid": q, "name": n, "type": t, "lon": lo, "lat": la, "area_km2": a} for q, n, t, lo, la, a in PROTECTED_FALLBACK]
        for b in bindings:
            lon, lat = _point(b["coord"]["value"])
            protected.append({"qid": b["item"]["value"].rsplit("/", 1)[1], "name": b["itemLabel"]["value"],
                              "type": b.get("type", {}).get("value"), "lon": lon, "lat": lat,
                              "area_km2": float(b["area_km2"]["value"]) if "area_km2" in b else None})
        print(f"    {len(sites)} World Heritage sites, {len(peaks)} peaks ≥ 8,000 m, {len(protected)} protected areas")
        files = ["unesco_whc_nepal.json", "wikidata_peaks.json"] + (["wikidata_protected.json"] if path.exists() else [])
        return {"vintage": "UNESCO open data; Wikidata", "_files": files,
                "heritage": sites, "peaks": peaks, "protected": protected}


class NpTourism(Source):
    info = SourceInfo(
        id="np_tourism",
        title="Nepal Tourism Statistics 2025",
        publisher="Ministry of Culture, Tourism and Civil Aviation, Government of Nepal",
        homepage="https://www.tourism.gov.np/",
        license="© Ministry of Culture, Tourism and Civil Aviation. Published statistics, used here with attribution.",
        description="Foreign visitors to each national park and conservation area (2016–2025), visitors to "
        "Pashupatinath and Lumbini, mountaineering expeditions by peak, domestic flights by airport and tourist arrivals.",
        used_for=["Wonders ranked by foreign visitors", "Airport passenger figures"],
    )

    def fetch(self, force=False):
        self.download(TOURISM_URL, TOURISM_FILE, force=force, expect_binary=True)

    def process(self):
        wb = Workbook(self.raw_dir / TOURISM_FILE)
        rows = wb.rows("FV_National Park")
        head = next(r for r in rows if r and r[0] and "Conservation" in str(r[0]))
        years = [y for y in head[1:] if isinstance(y, int)]
        parks = {}
        for r in rows[rows.index(head) + 1:]:
            if not r or not r[0] or str(r[0]).strip().lower() == "total":
                continue
            vals = r[1:1 + len(years)]
            parks[" ".join(str(r[0]).split())] = {str(y): (v if isinstance(v, (int, float)) else None) for y, v in zip(years, vals)}
        expeditions = {}
        for r in wb.rows("Expedition by Peaks")[:200]:
            if r and isinstance(r[0], str) and len(r) > 2 and any(isinstance(v, (int, float)) for v in r[1:]):
                expeditions[" ".join(r[0].split())] = [v for v in r[1:] if v is not None][:8]
        print(f"    {len(parks)} parks with visitor counts ({years[0]}–{years[-1]})")
        return {"vintage": f"Nepal Tourism Statistics 2025 (calendar {years[-1]})", "_files": [TOURISM_FILE],
                "park_years": years, "parks": parks, "expeditions": expeditions}
