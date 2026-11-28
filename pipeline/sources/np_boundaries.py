"""Administrative boundaries of Nepal (OCHA COD-AB on HDX): provinces, districts and local levels (palikas)."""

from __future__ import annotations

import json
import math
import zipfile

from ..core.source import Source, SourceInfo

URL = ("https://data.humdata.org/dataset/07db728a-4f0f-4e98-8eb0-8fa9df61f01c/resource/"
       "dea34e50-37d5-4e36-98ae-2b7b1b4c43de/download/npl_admin_boundaries.geojson.zip")
FILE = "npl_admin_boundaries.geojson.zip"
SIMPLIFY_DEG = 0.0012  # drop vertices closer than ~120 m to the last kept one (hexes are 4 km)
TYPES = {"301": "Municipality", "401": "Rural Municipality", "201": "Sub-Metropolitan City", "101": "Metropolitan City"}


def _rings(geom: dict) -> list[list[tuple[float, float]]]:
    t, c = geom["type"], geom["coordinates"]
    polys = [c] if t == "Polygon" else c if t == "MultiPolygon" else []
    out = []
    for poly in polys:
        for ring in poly:
            pts = [(round(x, 5), round(y, 5)) for x, y, *_ in ring]
            keep = [pts[0]]
            for p in pts[1:-1]:
                if math.dist(p, keep[-1]) >= SIMPLIFY_DEG:
                    keep.append(p)
            keep.append(pts[-1])
            if len(keep) >= 4:
                out.append(keep)
    return out


def ring_area_km2(ring) -> float:
    """Planar area of a lon/lat ring in km² (equirectangular at the ring's mean latitude; fine at palika scale)."""
    lat0 = math.radians(sum(p[1] for p in ring) / len(ring))
    kx, ky = 111.32 * math.cos(lat0), 110.57
    s = 0.0
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        s += (x1 * kx) * (y2 * ky) - (x2 * kx) * (y1 * ky)
    return abs(s) / 2


class NpBoundaries(Source):
    info = SourceInfo(
        id="np_boundaries",
        title="Nepal subnational administrative boundaries (COD-AB)",
        publisher="UN OCHA, from the Survey Department of Nepal (via the Humanitarian Data Exchange)",
        homepage="https://data.humdata.org/dataset/cod-ab-npl",
        license="CC BY-IGO",
        description="Outlines of the 7 provinces, 77 districts and 753 local levels (plus 22 protected-area units that "
        "belong to no local level), valid from 14 March 2024. Simplified to ~120 m for the 4 km hex grid. Each hex's "
        "province and local level come from these outlines.",
        used_for=["Province, district and local-level of each hex", "Local-level area"],
    )

    def fetch(self, force=False):
        self.download(URL, FILE, force=force, expect_binary=True)

    def _layer(self, zf, level):
        name = next(n for n in zf.namelist() if n.endswith(f"admin{level}.geojson"))
        return json.loads(zf.read(name))["features"]

    def process(self):
        zf = zipfile.ZipFile(self.raw_dir / FILE)
        provinces = []
        for f in self._layer(zf, 1):
            p = f["properties"]
            provinces.append({"code": str(int(p["adm1_pcode"][2:])), "name": p["adm1_name"], "pcode": p["adm1_pcode"],
                              "rings": _rings(f["geometry"])})
        districts = []
        for f in self._layer(zf, 2):
            p = f["properties"]
            districts.append({"code": p["adm2_pcode"], "name": p["adm2_name"], "province": str(int(p["adm1_pcode"][2:])),
                              "rings": _rings(f["geometry"])})
        palikas = []
        for f in self._layer(zf, 3):
            p = f["properties"]
            kind = TYPES.get(p["adm3_pcode"][-3:])
            if kind is None:
                kind = "Protected Area" if p["adm3_pcode"][-3:-2] == "5" else "Other"
            rings = _rings(f["geometry"])
            palikas.append({"pcode": p["adm3_pcode"], "name": p["adm3_name"], "type": kind,
                            "district": p["adm2_pcode"], "district_name": p["adm2_name"],
                            "province": str(int(p["adm1_pcode"][2:])), "area_km2": round(p.get("area_sqkm") or sum(ring_area_km2(r) for r in rings), 2),
                            "lon": p.get("center_lon"), "lat": p.get("center_lat"), "rings": rings})
        n_pts = sum(len(r) for p in palikas for r in p["rings"])
        print(f"    {len(provinces)} provinces, {len(districts)} districts, {len(palikas)} local-level units "
              f"({sum(p['type'] == 'Protected Area' for p in palikas)} protected areas), {n_pts:,} palika vertices")
        return {"vintage": "COD-AB Nepal, valid on 2024-03-14", "_files": [FILE],
                "provinces": provinces, "districts": districts, "palikas": palikas}
