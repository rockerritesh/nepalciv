"""Transport: national highways and the railway (OpenStreetMap), airports (OurAirports)."""

from __future__ import annotations

import csv
import io
import json
import urllib.parse
import zipfile

from ..core.source import Source, SourceInfo

OVERPASS = "https://overpass-api.de/api/interpreter?data="
NH_QUERY = """[out:json][timeout:180];area["ISO3166-1"="NP"][admin_level=2]->.np;
rel["route"="road"]["ref"~"^NH[0-9]+$"](area.np);out geom qt;"""
RAIL_URL = "https://production-raw-data-api.s3.amazonaws.com/ISO3/NPL/railways/hotosm_npl_railways_osm_geojson.zip"
AIRPORTS_URL = "https://davidmegginson.github.io/ourairports-data/airports.csv"


class NpTransport(Source):
    info = SourceInfo(
        id="np_transport",
        title="National highways, railway (OpenStreetMap) and airports (OurAirports)",
        publisher="OpenStreetMap contributors (Overpass API; HOT export); OurAirports",
        homepage="https://www.openstreetmap.org/",
        license="OpenStreetMap: ODbL 1.0 (© OpenStreetMap contributors); OurAirports: public domain",
        description="Nepal's national highways (NH01 Mahendra/East–West Highway … NH80), as OpenStreetMap route relations "
        "tagged with their NH number; the Janakpur–Jaynagar and other railway lines; and every Nepali airport in "
        "OurAirports (large, medium and small aerodromes; heliports are left out).",
        used_for=["Highways and railway on the map", "Airports"],
    )

    def fetch(self, force=False):
        self.download(OVERPASS + urllib.parse.quote(NH_QUERY), "osm_national_highways.json", force=force)
        self.download(RAIL_URL, "hotosm_npl_railways.zip", force=force, expect_binary=True)
        self.download(AIRPORTS_URL, "ourairports_airports.csv", force=force)

    def process(self):
        roads = []
        for el in json.loads((self.raw_dir / "osm_national_highways.json").read_text())["elements"]:
            tags = el.get("tags") or {}
            lines = []
            for m in el.get("members", []):
                if m.get("type") == "way" and m.get("geometry"):
                    lines.append([(round(p["lon"], 5), round(p["lat"], 5)) for p in m["geometry"]])
            if lines:
                roads.append({"ref": tags.get("ref"), "name": tags.get("name:en") or tags.get("name"), "lines": lines})
        zf = zipfile.ZipFile(self.raw_dir / "hotosm_npl_railways.zip")
        gj = json.loads(zf.read(next(n for n in zf.namelist() if n.endswith(".geojson"))))
        rail = []
        for f in gj["features"]:
            g, p = f.get("geometry") or {}, f.get("properties") or {}
            if g.get("type") not in ("LineString", "MultiLineString") or p.get("railway") not in ("rail", "construction", "narrow_gauge", None):
                continue
            ls = [g["coordinates"]] if g["type"] == "LineString" else g["coordinates"]
            for ln in ls:
                rail.append({"status": p.get("railway"), "name": p.get("name_en") or p.get("name"),
                             "line": [(round(x, 5), round(y, 5)) for x, y, *_ in ln]})
        airports = []
        text = (self.raw_dir / "ourairports_airports.csv").read_text(encoding="utf-8")
        for r in csv.DictReader(io.StringIO(text)):
            if r["iso_country"] != "NP" or r["type"] not in ("large_airport", "medium_airport", "small_airport"):
                continue
            airports.append({"id": r["iata_code"] or r["gps_code"] or r["ident"], "name": r["name"], "type": r["type"],
                             "city": r["municipality"], "scheduled": r["scheduled_service"] == "yes",
                             "iata": r["iata_code"] or None, "elevation_ft": int(r["elevation_ft"]) if r["elevation_ft"] else None,
                             "lon": float(r["longitude_deg"]), "lat": float(r["latitude_deg"])})
        print(f"    {len(roads)} national highways, {len(rail)} railway lines, {len(airports)} airports "
              f"({sum(a['scheduled'] for a in airports)} with scheduled service)")
        return {"vintage": "OpenStreetMap; OurAirports",
                "_files": ["osm_national_highways.json", "hotosm_npl_railways.zip", "ourairports_airports.csv"],
                "roads": roads, "rail": rail, "airports": airports}
