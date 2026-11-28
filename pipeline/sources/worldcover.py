"""ESA WorldCover 2021 land cover, read from a coarse overview level of the official cloud-optimised GeoTIFFs.

Each 3°×3° WorldCover tile (10 m pixels, 36,000 px across) carries overviews down to ~640 m. A standard-library-only
pipeline can't read a whole 10 m tile, but a COG's overview is a handful of DEFLATE-compressed 1024-px blocks that HTTP
range requests can fetch directly: the 1/32 overview (1,125 px, ~320 m pixels) is 4 blocks per tile.
"""

from __future__ import annotations

import struct
import zlib

from ..core.source import Source, SourceInfo

BASE = "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_{tile}_Map.tif"
TILES = ["N24E084", "N24E087", "N27E078", "N27E081", "N27E084", "N27E087", "N30E078", "N30E081"]
HEADER_BYTES = 65536
LEVEL_PX = 1125  # the overview whose width is 1,125 px: 3° / 1125 ≈ 0.00267° ≈ 290 m E–W, 296 m N–S
LON, LAT = (79.9, 88.3), (26.2, 30.6)  # window kept (Nepal plus a little)
CODES = [0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 95, 100]
CHAR = {c: chr(48 + k) for k, c in enumerate(CODES)}  # "0"..";" one character per class


def parse_ifds(b: bytes) -> list[dict]:
    """Classic little/big-endian TIFF IFDs: width, height, tile size, compression, tile offsets and byte counts."""
    bo = "<" if b[:2] == b"II" else ">"
    if struct.unpack(bo + "H", b[2:4])[0] != 42:
        raise ValueError("not a classic TIFF")
    sizes = {1: 1, 2: 1, 3: 2, 4: 4, 16: 8}
    fmt = {1: "B", 3: "H", 4: "I", 16: "Q"}

    def values(typ, cnt, raw):
        n = sizes[typ] * cnt
        data = raw[:n] if n <= 4 else b[struct.unpack(bo + "I", raw)[0]:][:n]
        if len(data) < n:
            raise ValueError("TIFF tag data beyond the header bytes read")
        return list(struct.unpack(bo + fmt[typ] * cnt, data))

    out, off = [], struct.unpack(bo + "I", b[4:8])[0]
    while off:
        n = struct.unpack(bo + "H", b[off:off + 2])[0]
        tags = {}
        for i in range(n):
            e = b[off + 2 + 12 * i: off + 14 + 12 * i]
            tag, typ, cnt = struct.unpack(bo + "HHI", e[:8])
            if tag in (256, 257, 259, 317, 322, 323, 324, 325) and typ in sizes:
                tags[tag] = values(typ, cnt, e[8:12])
        out.append({"w": tags[256][0], "h": tags[257][0], "tw": tags[322][0], "th": tags[323][0],
                    "compression": tags[259][0], "predictor": tags.get(317, [1])[0],
                    "offsets": tags[324], "counts": tags[325]})
        off = struct.unpack(bo + "I", b[off + 2 + 12 * n: off + 6 + 12 * n])[0]
    return out


class WorldCover(Source):
    info = SourceInfo(
        id="worldcover",
        title="ESA WorldCover 2021 (v200), 1/32 overview",
        publisher="European Space Agency (ESA) WorldCover consortium",
        homepage="https://esa-worldcover.org/",
        license="CC BY 4.0. © ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium",
        description="Global 10 m land cover from Sentinel-1 and Sentinel-2 (2021), 11 classes: tree cover, shrubland, "
        "grassland, cropland, built-up, bare/sparse vegetation, snow and ice, permanent water, herbaceous wetland, "
        "mangroves, moss and lichen. Read here from the GeoTIFFs' built-in 1/32 overview (~300 m pixels); each 4 km "
        "hex is sampled about 170 times.",
        used_for=["Hex land cover (biomes)", "Forest, cropland and built-up shares"],
    )

    def fetch(self, force=False):
        for tile in TILES:
            url = BASE.format(tile=tile)
            head = self.download(url, f"{tile}/header.bin", force=force, headers={"Range": f"bytes=0-{HEADER_BYTES - 1}"},
                                 expect_binary=True)
            ifd = self._level(head.read_bytes())
            for k, (o, n) in enumerate(zip(ifd["offsets"], ifd["counts"])):
                if n:
                    self.download(url, f"{tile}/L{LEVEL_PX}_{k}.bin", force=force, headers={"Range": f"bytes={o}-{o + n - 1}"},
                                  expect_binary=True)

    def _level(self, header: bytes) -> dict:
        ifds = parse_ifds(header)
        ifd = next(i for i in ifds if i["w"] == LEVEL_PX)
        if ifd["compression"] != 8 or ifd["predictor"] != 1:
            raise ValueError(f"unexpected compression {ifd['compression']} / predictor {ifd['predictor']}")
        return ifd

    def process(self):
        step = 3 / LEVEL_PX
        cols = round((LON[1] - LON[0]) / step)
        rows = round((LAT[1] - LAT[0]) / step)
        grid = [bytearray(b"0" * cols) for _ in range(rows)]
        files = []
        for tile in TILES:
            lat_s, lon_w = int(tile[1:3]), int(tile[4:7])
            ifd = self._level((self.raw_dir / tile / "header.bin").read_bytes())
            tw, th = ifd["tw"], ifd["th"]
            across = -(-ifd["w"] // tw)
            files.append(f"{tile}/header.bin")
            for k, n in enumerate(ifd["counts"]):
                if not n:
                    continue
                rel = f"{tile}/L{LEVEL_PX}_{k}.bin"
                files.append(rel)
                block = zlib.decompress((self.raw_dir / rel).read_bytes())
                bx, by = (k % across) * tw, (k // across) * th
                for y in range(th):
                    py = by + y
                    if py >= ifd["h"]:
                        break
                    lat = lat_s + 3 - (py + 0.5) * step
                    r = int((LAT[1] - lat) / step)
                    if not 0 <= r < rows:
                        continue
                    line = block[y * tw:(y + 1) * tw]
                    out = grid[r]
                    for x in range(tw):
                        px = bx + x
                        if px >= ifd["w"]:
                            break
                        c = int((lon_w + (px + 0.5) * step - LON[0]) / step)
                        if 0 <= c < cols:
                            out[c] = ord(CHAR.get(line[x], "0"))
        counts = {}
        for row in grid:
            for v in row:
                counts[v] = counts.get(v, 0) + 1
        legend = {ch: code for code, ch in CHAR.items()}
        print(f"    {cols}×{rows} grid, classes " + ", ".join(f"{legend[chr(k)]}: {v:,}" for k, v in sorted(counts.items())))
        return {
            "vintage": "ESA WorldCover 2021 v200, 1/32 overview (~300 m)",
            "_files": files,
            "lon0": LON[0], "lat0": LAT[1], "dlon": step, "dlat": step, "cols": cols,
            "rows": [row.decode("ascii") for row in grid],
            "legend": legend,
        }
