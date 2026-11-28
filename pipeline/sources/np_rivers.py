"""Nepal's major rivers from OpenStreetMap (Humanitarian OpenStreetMap Team country export)."""

from __future__ import annotations

import json
import re
import zipfile

from ..core.source import Source, SourceInfo

URL = "https://production-raw-data-api.s3.amazonaws.com/ISO3/NPL/waterways/hotosm_npl_waterways_osm_geojson.zip"
FILE = "hotosm_npl_waterways_osm_geojson.zip"

# Canonical river → (rank: 1 = biggest, name patterns matched against OSM name / name_en, case-insensitive).
RIVERS = [
    ("Karnali", 1, r"^(karnali|ghaghara)( river| nadi)?$"),
    ("Narayani", 1, r"^narayani( river| nadi)?$"),
    ("Sapta Koshi", 1, r"^(sapta ?koshi|koshi|kosi)( river| nadi)?$"),
    ("Mahakali", 1, r"^(mahakali|sharda|sarda)( river| nadi)?$"),
    ("Kali Gandaki", 2, r"^kali ?gandaki( river| nadi)?$"),
    ("Trishuli", 2, r"^tris(h)?uli( ganga)?( river| nadi)?$"),
    ("Sun Koshi", 2, r"^sun ?kos(h)?i( river| nadi)?$"),
    ("Arun", 2, r"^arun( river| nadi| khola)?$"),
    ("Tamor", 2, r"^tamor( river| nadi| khola)?$"),
    ("Bheri", 2, r"^(thuli )?bheri( river| nadi| khola)?$"),
    ("Seti", 3, r"^seti( river| nadi| khola)?$"),
    ("Seti Gandaki", 3, r"^seti gandaki( river| nadi)?$"),
    ("Marsyangdi", 2, r"^mars(h)?yangdi( river| nadi| khola)?$"),
    ("Budhi Gandaki", 2, r"^budhi ?gandaki( river| nadi)?$"),
    ("Bagmati", 2, r"^bagmati( river| nadi)?$"),
    ("Rapti", 2, r"^(east |west )?rapti( river| nadi)?$"),
    ("Dudh Koshi", 3, r"^dudh ?kos(h)?i( river| nadi)?$"),
    ("Tama Koshi", 3, r"^tama ?kos(h)?i( river| nadi)?$"),
    ("Bhote Koshi", 3, r"^bhote ?kos(h)?i( river| nadi)?$"),
    ("Humla Karnali", 3, r"^humla karnali( river| nadi)?$"),
    ("Mugu Karnali", 3, r"^mugu karnali( river| nadi)?$"),
    ("Kamala", 3, r"^kamala( river| nadi)?$"),
    ("Babai", 3, r"^babai( river| nadi)?$"),
    ("Kankai", 3, r"^kankai( mai)?( river| nadi)?$"),
    ("Mechi", 3, r"^mechi( river| nadi)?$"),
    ("Tinau", 3, r"^tinau( river| nadi)?$"),
    ("Indrawati", 3, r"^indrawati( river| nadi)?$"),
    ("Madi", 3, r"^madi( river| nadi| khola)?$"),
]
PATTERNS = [(name, rank, re.compile(p, re.I)) for name, rank, p in RIVERS]


def canonical(props: dict):
    for key in ("name_en", "name", "name_latin"):
        v = (props.get(key) or "").strip()
        if not v:
            continue
        for name, rank, pat in PATTERNS:
            if pat.match(v):
                return name, rank
    return None


class NpRivers(Source):
    info = SourceInfo(
        id="np_rivers",
        title="Rivers of Nepal (OpenStreetMap, HOT export)",
        publisher="OpenStreetMap contributors, exported by the Humanitarian OpenStreetMap Team (HOT)",
        homepage="https://data.humdata.org/dataset/hotosm_npl_waterways",
        license="ODbL 1.0 (© OpenStreetMap contributors)",
        description="Waterways of Nepal from OpenStreetMap. The map draws the main rivers of the Koshi, Gandaki and "
        "Karnali systems and the Mahakali, Bagmati, Rapti and their large tributaries, picked by name, as line work over "
        "the hexes.",
        used_for=["Rivers on the map"],
    )

    def fetch(self, force=False):
        self.download(URL, FILE, force=force, expect_binary=True)

    def process(self):
        zf = zipfile.ZipFile(self.raw_dir / FILE)
        name = next(n for n in zf.namelist() if n.endswith(".geojson"))
        rivers, seen = [], {}
        with zf.open(name) as f:
            for raw in f:
                line = raw.decode("utf-8").strip().rstrip(",")
                if not line.startswith('{ "type": "Feature"') and not line.startswith('{"type": "Feature"'):
                    continue
                if '"river"' not in line:
                    continue
                feat = json.loads(line)
                p = feat.get("properties") or {}
                if p.get("waterway") != "river":
                    continue
                hit = canonical(p)
                if not hit:
                    continue
                g = feat.get("geometry") or {}
                lines = [g["coordinates"]] if g.get("type") == "LineString" else g.get("coordinates", []) if g.get("type") == "MultiLineString" else []
                for ln in lines:
                    pts = [(round(x, 5), round(y, 5)) for x, y, *_ in ln]
                    if len(pts) >= 2:
                        rivers.append({"name": hit[0], "rank": hit[1], "line": pts})
                        seen[hit[0]] = seen.get(hit[0], 0) + 1
        print(f"    {len(rivers)} river ways: " + ", ".join(f"{k} {v}" for k, v in sorted(seen.items())))
        return {"vintage": "OpenStreetMap via HOT export", "_files": [FILE], "rivers": rivers}
