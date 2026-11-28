"""The map itself: hex grid, Nepal vs. foreign land, relief, land cover, provinces, palikas, rivers.

Also saves interim "_world" (grid + projection + per-cell province/palika/water/cover)
so the other builders can drop their data onto the same hexes.

Naming follows the US original's data contracts: a "state" is a province (7) and a "county" is a local level
(palika, 753). Districts (77) are an extra per-cell layer (`district`, `districts`).
"""

from __future__ import annotations

import math
from collections import Counter

from ..core.geo import UNIT_KM, MapProjection, Shape, ShapeIndex
from ..core.hexgrid import SQRT3, HexGrid
from ..core.store import load_interim, save_interim, write_web
from .np import PROVINCES, best_match, norm

REQUIRES = ["np_boundaries", "terrain_tiles", "worldcover", "np_rivers", "np_census2021"]
PRODUCES = ["_world", "world.json"]

HEX_RADIUS = 25.0  # map units (25 × 0.16 km = 4 km, centre to corner)
MARGIN = 200.0  # map units (32 km) of India and Tibet around Nepal
HEX_KM = HEX_RADIUS * UNIT_KM
HEX_AREA_KM2 = 1.5 * SQRT3 * HEX_KM**2

WATER, FOREIGN = -1, -2

# --- tables (written to world.json so the frontend and Almanac read one definition) ---------

LAND, OCEAN, COAST, LAKE = range(4)
WATER_TABLE = [
    {"id": LAND, "name": "Land", "rule": "Every hex is land: Nepal is landlocked and none of its lakes (Rara, the largest, is 10 km²) fills a 42 km² hex. Lakes appear as wonders instead."},
    {"id": OCEAN, "name": "Ocean", "color": "#1b4266", "rule": "Not used on this map."},
    {"id": COAST, "name": "Coast", "color": "#2d6d97", "rule": "Not used on this map."},
    {"id": LAKE, "name": "Lake", "color": "#3a80b0", "rule": "Not used on this map."},
]
WATER_NOTE = "Nepal is landlocked; rivers are drawn as lines over the hexes."

FLAT, HILLS, MOUNTAINS, PEAKS = range(4)
RELIEF_TABLE = [
    {"id": FLAT, "name": "Flat", "rule": "Elevation spread (standard deviation) inside the hex under 45 m: the Terai, the inner-Terai duns (Chitwan, Dang, Surkhet) and valley floors such as Kathmandu's and Pokhara's."},
    {"id": HILLS, "name": "Hills", "rule": "Spread ≥ 45 m: the Chure (Siwalik) range and the Middle Hills."},
    {"id": MOUNTAINS, "name": "Mountains", "rule": "Spread ≥ 330 m or mean elevation ≥ 2,500 m: the high hills and the Himalayan front."},
    {"id": PEAKS, "name": "Peaks", "rule": "Mean elevation ≥ 4,300 m, or ≥ 3,800 m with a summit sample above 5,800 m: the snow-capped Himalaya."},
]
RELIEF_NOTE = (
    "From Terrain Tiles samples about 540 m apart (about 140 per 4 km hex). A Hills or Mountains hex whose lower 60% "
    "of samples lies within 60 m is eased one class (valley floors with a ridge at one edge)."
)

URBAN_MIN_PCT = 25
# id, key, name, colour, WorldCover classes, rule. Ids are fixed by docs/DATA_CONTRACTS.md.
FOREST_LOW_M, FOREST_HIGH_M = 1000, 2200
COVER = [
    (1, "forest_deciduous", "Lowland forest", "#4f7a35", [10], f"Tree cover (10) is the largest group and the hex's mean elevation is under {FOREST_LOW_M:,} m: sal and riverine forest of the Terai and Chure."),
    (2, "forest_evergreen", "Conifer forest", "#2f5a3a", [10], f"Tree cover is the largest group and the mean elevation is {FOREST_HIGH_M:,} m or more: fir, pine, hemlock and birch of the high hills."),
    (3, "forest_mixed", "Hill forest", "#43703f", [10], f"Tree cover is the largest group, mean elevation {FOREST_LOW_M:,}–{FOREST_HIGH_M:,} m: chilaune–katus, oak and rhododendron forest of the Middle Hills."),
    (4, "scrub", "Shrubland", "#c9b07a", [20], "Shrubland (20) is the largest group."),
    (5, "grassland", "Grassland & alpine meadow", "#a9b35a", [30, 100], "Grassland (30) plus moss & lichen (100) is the largest group: high pastures (kharka) and alpine tundra."),
    (6, "pasture", "Pasture", "#8fb04e", [], "Not used: WorldCover has no pasture class, so grazing land counts as grassland."),
    (7, "cropland", "Cropland", "#c2b84e", [40], "Cropland (40) is the largest group: Terai paddy and wheat, and hill terraces."),
    (8, "wetland", "Wetland", "#4f8a6e", [90, 95], "Herbaceous wetland (90) is the largest group."),
    (9, "urban", "Urban", "#8a8378", [50], f"Built-up (50) is ≥ {URBAN_MIN_PCT}% of the hex's land, whatever else is there."),
    (10, "barren", "Rock & bare ground", "#bfae95", [60], "Bare or sparse vegetation (60) is the largest group: scree, moraine, riverbed sand and the dry trans-Himalaya."),
    (11, "ice", "Ice & snow", "#e8eef2", [70], "Snow and ice (70) is the largest group."),
]
COVER_NOTE = (
    "From ESA WorldCover 2021, sampled on a ~0.5 km lattice inside each hex. Permanent water (80) and no-data pixels "
    "are ignored; shares are of the remaining land points, rounded to whole percent. WorldCover does not tell forest "
    "types apart, so the forest type follows the hex's mean elevation. Hexes outside Nepal are not classified."
)
GROUPS = {"forest": (10,), "scrub": (20,), "grassland": (30, 100), "cropland": (40,), "wetland": (90, 95), "barren": (60,), "ice": (70,)}
GROUP_ID = {"scrub": 4, "grassland": 5, "cropland": 7, "wetland": 8, "barren": 10, "ice": 11}
URBAN_ID = 9
PCT = {"forest": (10,), "crop": (40,), "pasture": (), "grass": (30, 100), "shrub": (20,), "wetland": (90, 95), "developed": (50,)}
WATER_CODES = (0, 80)
COVER_STEP_KM = 0.5


def classify_relief(mean: float, std: float, top: float) -> int:
    if mean >= 4300 or (mean >= 3800 and top >= 5800):
        return PEAKS
    if std >= 330 or mean >= 2500:
        return MOUNTAINS
    if std >= 45:
        return HILLS
    return FLAT


def is_valley_floor(samples: list) -> bool:
    """True when the lower 60% of a hex's samples lies within 60 m: mostly valley floor (Kathmandu, Pokhara, the
    duns) even if a ridge at its edge makes the whole hex's spread look hilly."""
    if len(samples) < 6:
        return False
    v = sorted(samples)
    lo = v[: max(3, int(len(v) * 0.6))]
    return lo[-1] - lo[0] < 60


def forest_id(mean_elev: float) -> int:
    if mean_elev < FOREST_LOW_M:
        return 1
    return 2 if mean_elev >= FOREST_HIGH_M else 3


def dominant_cover(counts: Counter, land: int, mean_elev: float) -> int:
    """Cover id for a hex from its WorldCover class counts (land = points that are not water or no-data)."""
    if not land:
        return 0
    if round(100 * counts[50] / land) >= URBAN_MIN_PCT:
        return URBAN_ID
    best, best_n = None, 0
    for g, codes in GROUPS.items():  # dict order breaks ties
        n = sum(counts[c] for c in codes)
        if n > best_n:
            best, best_n = g, n
    if best is None:
        return 0
    return forest_id(mean_elev) if best == "forest" else GROUP_ID[best]


def simplify(points: list[tuple[float, float]], min_km: float) -> list[tuple[float, float]]:
    out = [points[0]]
    for p in points[1:-1]:
        if math.dist(p, out[-1]) >= min_km:
            out.append(p)
    out.append(points[-1])
    return out


def clip_segment(p, q, w, h):
    """Liang–Barsky: the part of segment p→q inside [0,w]×[0,h], or None."""
    (x0, y0), (x1, y1) = p, q
    dx, dy = x1 - x0, y1 - y0
    t0, t1 = 0.0, 1.0
    for pk, qk in ((-dx, x0), (dx, w - x0), (-dy, y0), (dy, h - y0)):
        if pk == 0:
            if qk < 0:
                return None
            continue
        t = qk / pk
        if pk < 0:
            t0 = max(t0, t)
        else:
            t1 = min(t1, t)
        if t0 > t1:
            return None
    return (x0 + t0 * dx, y0 + t0 * dy), (x0 + t1 * dx, y0 + t1 * dy)


def clip_polyline(pts, w, h) -> list[list[tuple[float, float]]]:
    """Split a polyline into the pieces that lie inside the map rectangle."""
    pieces, cur = [], []
    for p, q in zip(pts, pts[1:]):
        seg = clip_segment(p, q, w, h)
        if seg is None:
            if len(cur) >= 2:
                pieces.append(cur)
            cur = []
            continue
        a, b = seg
        if cur and math.dist(cur[-1], a) < 1e-9:
            cur.append(b)
        else:
            if len(cur) >= 2:
                pieces.append(cur)
            cur = [a, b]
        if b != q:  # left the map inside this segment
            pieces.append(cur)
            cur = []
    if len(cur) >= 2:
        pieces.append(cur)
    return pieces


def land_runs(pts, is_land, step: float = 2.0) -> list[list[tuple[float, float]]]:
    """Split a projected polyline (densified every `step` km) into the runs whose points satisfy is_land."""
    runs, cur = [], []
    for k, (p, q) in enumerate(zip(pts, pts[1:])):
        n = max(1, math.ceil(math.dist(p, q) / step))
        for j in range(0 if k == 0 else 1, n + 1):
            t = j / n
            pt = (p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1]))
            if is_land(pt):
                cur.append(pt)
            else:
                if len(cur) >= 2:
                    runs.append(cur)
                cur = []
    if len(cur) >= 2:
        runs.append(cur)
    return runs


def join_lines(lines: list[list[tuple[float, float]]], tol: float = 0.5) -> list[list[tuple[float, float]]]:
    """Greedily join polylines whose ends meet (within `tol` km), reversing pieces as needed."""
    lines = [list(l) for l in lines]
    joined = True
    while joined:
        joined = False
        for a in range(len(lines)):
            for b in range(len(lines)):
                if a == b or not lines[a] or not lines[b]:
                    continue
                la, lb = lines[a], lines[b]
                for la2, lb2 in ((la, lb), (la, lb[::-1]), (la[::-1], lb), (la[::-1], lb[::-1])):
                    if math.dist(la2[-1], lb2[0]) <= tol:
                        lines[a] = la2 + lb2[1:]
                        lines[b] = []
                        joined = True
                        break
        lines = [l for l in lines if l]
    return lines


def hex_lattice(radius: float, step: float) -> list[tuple[float, float]]:
    """Offsets of a square lattice (spacing `step`) that fall inside a pointy-top hex."""
    half_w = SQRT3 / 2 * radius
    n = int(radius // step) + 1
    out = []
    for iy in range(-n, n + 1):
        for ix in range(-n, n + 1):
            x, y = (ix + 0.5) * step, (iy + 0.5) * step
            if abs(x) <= half_w and abs(y) <= radius - abs(x) / SQRT3:
                out.append((x, y))
    return out


def majority(values: list, centre) -> object:
    """Most common value; ties go to `centre` if it is among the tied, else to the first seen."""
    counts = Counter(values)
    top = max(counts.values())
    tied = [v for v in counts if counts[v] == top]
    return centre if centre in tied else tied[0]


def _dkey(name: str) -> str:
    k = norm(name)
    for a, b in (("bardaghatsusta", ""), ("chitwan", "chitawan"), ("kabhre", "kavre"), ("tanahun", "tanahu"),
                 ("dhanusha", "dhanusa"), ("makawanpur", "makwanpur"), ("tehrathum", "terhathum")):
        k = k.replace(a, b)
    return k


def attach_census_codes(palikas: list[dict], names: dict) -> list[dict]:
    """Give each boundary local level its census key ('<dist>-<gapa>') as `code`, matching district then name.
    Protected areas and unmatched units keep 'x' + their P-code (no census figures)."""
    import difflib
    census_d = {}
    for key, n in names.items():
        if key.startswith("D"):
            census_d[_dkey(n["name"])] = n["dist"]
    by_dist: dict[int, dict] = {}
    for key, n in names.items():
        if key.startswith("L"):
            by_dist.setdefault(n["dist"], {})[norm(n["name"])] = key
    out, unmatched, used = [], [], set()
    for p in palikas:
        p = dict(p)
        p["code"] = "x" + p["pcode"]
        if p["type"] != "Protected Area":
            dk = _dkey(p["district_name"])
            dist = census_d.get(dk)
            if dist is None:
                close = difflib.get_close_matches(dk, list(census_d), n=1, cutoff=0.7)
                dist = census_d[close[0]] if close else None
            cands = {k: v for k, v in (by_dist.get(dist) or {}).items() if v not in used}
            key = best_match(p["name"], cands, cutoff=0.7) if cands else None
            if key:
                p["code"] = key[1:]
                used.add(key)
            else:
                unmatched.append(f"{p['name']} ({p['district_name']})")
        out.append(p)
    print(f"    census match: {len(used)} of {sum(1 for p in palikas if p['type'] != 'Protected Area')} local levels"
          + (f"; unmatched: {', '.join(unmatched[:12])}" if unmatched else ""))
    return out


def build() -> None:
    bounds = load_interim("np_boundaries")
    tiles = load_interim("terrain_tiles")
    wc = load_interim("worldcover")
    riv = load_interim("np_rivers")

    provinces = sorted(bounds["provinces"], key=lambda p: int(p["code"]))
    for p in provinces:
        p["name"], p["abbr"] = PROVINCES[int(p["code"])]
    districts = sorted(bounds["districts"], key=lambda d: d["code"])
    palikas = attach_census_codes(bounds["palikas"], load_interim("np_census2021")["names"])
    palikas.sort(key=lambda p: p["code"])
    prov_pos = {p["code"]: k for k, p in enumerate(provinces)}
    dist_pos = {d["code"]: k for k, d in enumerate(districts)}

    # Projection: fit Nepal with a margin.
    probe = MapProjection(0, 0, 0)
    xs, ys = [], []
    for p in provinces:
        for ring in p["rings"]:
            for lon, lat in ring:
                x, y = probe.raw(lon, lat)
                xs.append(x)
                ys.append(y)
    proj = MapProjection(min(xs), max(ys), MARGIN)
    width = max(xs) - min(xs) + 2 * MARGIN
    height = max(ys) - min(ys) + 2 * MARGIN
    grid = HexGrid.covering(width, height, HEX_RADIUS)
    print(f"    grid {grid.cols}×{grid.rows} = {grid.size} hexes of {HEX_KM:g} km ({HEX_AREA_KM2:.1f} km²)")

    def shape(rings):
        return Shape([[proj(lon, lat) for lon, lat in r] for r in rings])

    prov_idx = ShapeIndex([shape(p["rings"]) for p in provinces], cell_km=400)
    pal_idx = ShapeIndex([shape(p["rings"]) for p in palikas], cell_km=150)

    # --- elevation statistics per hex ------------------------------------------------------------
    stats = [[0, 0.0, 0.0] for _ in range(grid.size)]
    samples = [[] for _ in range(grid.size)]
    for lat, lon, alt in zip(tiles["lat"], tiles["lon"], tiles["alt"]):
        i = grid.cell_at(*proj(lon, lat))
        if i < 0:
            continue
        st = stats[i]
        st[0] += 1
        st[1] += alt
        st[2] += alt * alt
        samples[i].append(alt)

    def mean_std(st):
        n, s1, s2 = st
        if not n:
            return None, None
        m = s1 / n
        return m, math.sqrt(max(0.0, s2 / n - m * m))

    # --- ownership: majority of 7 sample points --------------------------------------------------
    offsets = [(0.0, 0.0)] + [
        (0.6 * HEX_RADIUS * math.cos(math.radians(60 * k - 30)), 0.6 * HEX_RADIUS * math.sin(math.radians(60 * k - 30)))
        for k in range(6)
    ]
    owner = [FOREIGN] * grid.size
    water = [LAND] * grid.size
    county = [-1] * grid.size
    county_samples: list[list[int]] = [[] for _ in range(grid.size)]
    for i in range(grid.size):
        cx, cy = grid.center(*grid.col_row(i))
        kinds = [prov_idx.locate(cx + dx, cy + dy) for dx, dy in offsets]
        inside = [k for k in kinds if k >= 0]
        if len(inside) * 2 > len(kinds):
            owner[i] = majority(inside, kinds[0])
            county_samples[i] = [pal_idx.locate(cx + dx, cy + dy) for dx, dy in offsets]
    # A hex whose samples all miss the palika polygons borrows its same-province neighbours' most common palika.
    borrowed = 0
    for i in range(grid.size):
        smp = county_samples[i]
        if smp and max(smp) < 0:
            nb = [k for j in grid.neighbours(i) if owner[j] == owner[i] for k in county_samples[j] if k >= 0]
            if nb:
                smp[0] = Counter(nb).most_common(1)[0][0]
                borrowed += 1
    # The hex's palika must lie in its owner province: the centre if it does, else the most common such sample.
    pal_prov = [prov_pos.get(p["province"], -1) for p in palikas]
    off_prov = 0
    for i, smp in enumerate(county_samples):
        valid = [k for k in smp if k >= 0]
        if not valid:
            continue
        same = [k for k in valid if pal_prov[k] == owner[i]]
        pool = same or valid
        county[i] = smp[0] if smp[0] in pool else Counter(pool).most_common(1)[0][0]
        off_prov += not same
    district = [dist_pos.get(palikas[c]["district"], -1) if c >= 0 else -1 for c in county]
    n_np = sum(o >= 0 for o in owner)
    print(f"    {n_np} Nepal hexes (≈{n_np * HEX_AREA_KM2:,.0f} km²); {borrowed} borrowed a neighbour's palika; "
          f"{off_prov} have no palika in their own province")

    # --- elevation and relief ----------------------------------------------------------------------
    elev = [0] * grid.size
    elev_max = [0] * grid.size
    relief = [FLAT] * grid.size
    valley_floor = no_elev = 0
    for i in range(grid.size):
        m, sd = mean_std(stats[i])
        if m is None:
            no_elev += 1
            continue
        top = max(samples[i])
        elev[i] = round(m)
        elev_max[i] = max(0, round(top))
        # Foreign hexes (India, Tibet) by roughness only: the Tibetan plateau's 4,500 m mean would otherwise make it all
        # "peaks"; the Himalayan crest along the border still shows.
        relief[i] = classify_relief(m, sd, top) if owner[i] >= 0 else (
            PEAKS if sd >= 450 and top >= 6000 else MOUNTAINS if sd >= 330 else HILLS if sd >= 120 else FLAT)
        if relief[i] in (HILLS, MOUNTAINS) and is_valley_floor(samples[i]):
            relief[i] -= 1
            valley_floor += 1
    hist = Counter(relief[i] for i in range(grid.size) if owner[i] >= 0)
    print(f"    {no_elev} hexes without elevation; {valley_floor} valley-floor hexes eased; Nepal relief "
          f"{ {RELIEF_TABLE[k]['name']: hist[k] for k in range(4)} }")

    # --- land cover from WorldCover ----------------------------------------------------------------
    rows, legend = wc["rows"], {ch: int(code) for ch, code in wc["legend"].items()}
    lon0, lat0, dlon, dlat = wc["lon0"], wc["lat0"], wc["dlon"], wc["dlat"]
    ncols, nrows = wc["cols"], len(rows)
    lattice = hex_lattice(HEX_RADIUS, COVER_STEP_KM / UNIT_KM)
    cover = [0] * grid.size
    pct = {k: [0] * grid.size for k in PCT}
    no_cover = 0
    for i in range(grid.size):
        if owner[i] < 0:
            continue
        cx, cy = grid.center(*grid.col_row(i))
        counts: Counter = Counter()
        for ox, oy in lattice:
            lon, lat = proj.inverse(cx + ox, cy + oy)
            c, r = int((lon - lon0) / dlon), int((lat0 - lat) / dlat)
            if 0 <= c < ncols and 0 <= r < nrows:
                counts[legend.get(rows[r][c], 0)] += 1
        land = sum(n for code, n in counts.items() if code not in WATER_CODES)
        cover[i] = dominant_cover(counts, land, elev[i])
        if not land:
            no_cover += 1
            continue
        for k, codes in PCT.items():
            pct[k][i] = round(100 * sum(counts[c] for c in codes) / land)
    hist = Counter(cover[i] for i in range(grid.size) if owner[i] >= 0)
    names = {cid: name for cid, _, name, *_ in COVER}
    print(f"    {len(lattice)} WorldCover points per hex; {no_cover} Nepal hexes without land cover; "
          f"{ {names.get(k, k): n for k, n in hist.most_common()} }")

    # --- rivers ----------------------------------------------------------------------------------
    by_river: dict[tuple, list] = {}
    for r in riv["rivers"]:
        line = [proj(lon, lat) for lon, lat in r["line"]]
        by_river.setdefault((r["name"], r["rank"]), []).extend(clip_polyline(line, width, height))
    rivers = []
    for (name, rank), parts in by_river.items():
        for piece in join_lines(parts):
            if sum(math.dist(a, b) for a, b in zip(piece, piece[1:])) < 6.0:
                continue
            pts = simplify(piece, 4.0)
            if len(pts) >= 2:
                rivers.append({"name": name, "rank": rank, "pts": [round(v, 1) for p in pts for v in p]})
    print(f"    {len(rivers)} river polylines")

    cover_table = [{"id": 0, "key": "none", "name": "None", "rule": "Foreign land, or no WorldCover land pixels."}] + [
        {"id": cid, "key": key, "name": name, "color": color, "worldcover": codes, "rule": rule}
        for cid, key, name, color, codes, rule in COVER
    ]
    tables = {
        "water": WATER_TABLE,
        "relief": RELIEF_TABLE,
        "cover": cover_table,
        "notes": {"water": WATER_NOTE, "relief": RELIEF_NOTE, "cover": COVER_NOTE},
    }
    states_out = [{"fips": p["code"], "abbr": p["abbr"], "name": p["name"]} for p in provinces]
    write_web(
        "world.json",
        {
            "version": 2,
            "grid": grid.to_dict(),
            "width": round(width, 1),
            "height": round(height, 1),
            "margin": MARGIN,
            "unit_km": UNIT_KM,
            "projection": proj.to_dict(),
            "owner": owner,
            "county": county,
            "district": district,
            "elev": elev,
            "elev_max": elev_max,
            "water": water,
            "relief": relief,
            "cover": cover,
            "pct": pct,
            "tables": tables,
            "states": states_out,
            "counties": [{"geoid": p["code"], "name": p["name"], "type": p["type"], "district": p["district"]} for p in palikas],
            "districts": [{"code": d["code"], "name": d["name"], "province": d["province"]} for d in districts],
            "rivers": rivers,
        },
    )
    save_interim(
        "_world",
        {
            "grid": grid.to_dict(),
            "projection": proj.to_dict(),
            "owner": owner,
            "county": county,
            "county_samples": county_samples,
            "district": district,
            "states": [p["code"] for p in provinces],
            "counties": [p["code"] for p in palikas],
            "county_area_km2": [p["area_km2"] for p in palikas],
            "county_names": [p["name"] for p in palikas],
            "county_types": [p["type"] for p in palikas],
            "districts": [d["code"] for d in districts],
            "water": water,
            "cover": cover,
            "pct": pct,
            "elev": elev,
        },
    )
