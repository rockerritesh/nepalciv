"""Elevation from the AWS Terrain Tiles (Terrarium PNG encoding), mosaicked over the Nepal map window."""

from __future__ import annotations

import math

from ..core.png import decode
from ..core.source import Source, SourceInfo

ZOOM = 9  # 256-px tiles of 0.70°: pixels about 270 m across at 28° N
STRIDE = 2  # keep every 2nd pixel (~540 m), about 140 samples per 4 km hex
LON, LAT = (79.3, 88.9), (25.6, 31.2)  # Nepal (80.06-88.20 E, 26.35-30.45 N) plus the map margin
URL = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"


def tile_xy(lon: float, lat: float, z: int) -> tuple[float, float]:
    n = 2**z
    return (lon + 180) / 360 * n, (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n


def pixel_lonlat(px: float, py: float, z: int) -> tuple[float, float]:
    """Global pixel coordinates (256 px tiles) → lon/lat (Web Mercator)."""
    n = 256 * 2**z
    return px / n * 360 - 180, math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * py / n))))


def tile_range() -> tuple[range, range]:
    x0, y0 = tile_xy(LON[0], LAT[1], ZOOM)
    x1, y1 = tile_xy(LON[1], LAT[0], ZOOM)
    return range(int(x0), int(x1) + 1), range(int(y0), int(y1) + 1)


class TerrainTiles(Source):
    info = SourceInfo(
        id="terrain_tiles",
        title="Terrain Tiles (Terrarium), zoom 9",
        publisher="Mapzen / Amazon Web Services Open Data (Joerden et al.), from SRTM, GMTED2010, ETOPO1 and others",
        homepage="https://registry.opendata.aws/terrain-tiles/",
        license="Open data; attribution: SRTM (NASA), GMTED2010 (USGS), ETOPO1 (NOAA) and the other sources listed at "
        "github.com/tilezen/joerd/blob/master/docs/attribution.md",
        description="Global elevation mosaic served as 256-pixel PNG tiles. At zoom 9 a pixel is about 270 m across over "
        f"Nepal; every {STRIDE}nd pixel is kept (~540 m spacing, about 140 samples per 4 km hex). Each hex's relief (flat, "
        "hills, mountains, peaks) comes from the mean and spread of its samples, and its snow line from the highest one. "
        "Peaks are smoothed: Everest's highest pixel reads about 8,540 m, not 8,849 m.",
        used_for=["Relief (hills, mountains, peaks)", "Hill-shading", "Snow line"],
    )

    def _name(self, x: int, y: int) -> str:
        return f"z{ZOOM}/{x}_{y}.png"

    def fetch(self, force=False):
        xs, ys = tile_range()
        for x in xs:
            for y in ys:
                self.download(URL.format(z=ZOOM, x=x, y=y), self._name(x, y), force=force, expect_binary=True)

    def process(self):
        xs, ys = tile_range()
        files, lat, lon, alt = [], [], [], []
        for x in xs:
            for y in ys:
                name = self._name(x, y)
                files.append(name)
                w, h, rows = decode((self.raw_dir / name).read_bytes())
                for py in range(STRIDE // 2, h, STRIDE):
                    row = rows[py]
                    for px in range(STRIDE // 2, w, STRIDE):
                        lo, la = pixel_lonlat(x * 256 + px + 0.5, y * 256 + py + 0.5, ZOOM)
                        if not (LON[0] <= lo <= LON[1] and LAT[0] <= la <= LAT[1]):
                            continue
                        r, g, b = row[px][:3]
                        lat.append(round(la, 4))
                        lon.append(round(lo, 4))
                        alt.append(round(r * 256 + g + b / 256 - 32768))
        print(f"    {len(files)} tiles, {len(alt)} samples, highest {max(alt)} m")
        return {
            "vintage": f"Terrain Tiles (Terrarium) zoom {ZOOM}, every {STRIDE}nd pixel (~540 m)",
            "_files": files,
            "lat": lat,
            "lon": lon,
            "alt": alt,
        }
