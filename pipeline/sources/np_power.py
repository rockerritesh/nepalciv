"""Operating power plants licensed by Nepal's Department of Electricity Development (DoED)."""

from __future__ import annotations

import html.parser
import re

from ..core.source import Source, SourceInfo

PAGES = {
    "hydro": "https://doed.gov.np/pages/powerplantsmorethan1/",
    "solar": "https://doed.gov.np/pages/powerplantssolar/",
}


class _Table(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows, self.cur, self.cell = [], None, None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.cur = []
        elif tag in ("td", "th") and self.cur is not None:
            self.cell = []

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None:
            self.cur.append(" ".join("".join(self.cell).split()))
            self.cell = None
        elif tag == "tr" and self.cur is not None:
            self.rows.append(self.cur)
            self.cur = None

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data + " ")


def dms(s: str) -> float | None:
    """'27 o 49' 00"' → 27.8167 (degrees, minutes, seconds in any punctuation)."""
    nums = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", s or "")]
    if not nums:
        return None
    d, m, sec = (nums + [0, 0])[:3]
    return d + m / 60 + sec / 3600


def parse(text: str) -> list[dict]:
    t = _Table()
    t.feed(text)
    head = next((r for r in t.rows if any("Capacity" in c for c in r)), None)
    if not head:
        return []
    ci = next(i for i, h in enumerate(head) if "Capacity" in h)
    li = next(i for i, h in enumerate(head) if h.startswith("Lati"))
    out = []
    for r in t.rows:
        if not r or not r[0].strip().isdigit() or len(r) < len(head):
            continue
        extra = len(r) - len(head)  # latitude and longitude are often given as a range (two cells each)
        try:
            mw = float(re.sub(r"[^0-9.]", "", r[ci]))
        except ValueError:
            continue
        if extra >= 2:
            lat = [dms(r[li]), dms(r[li + 1])]
            lon = [dms(r[li + 2]), dms(r[li + 3])]
            rest = r[li + 4:]
        else:
            lat, lon = [dms(r[li])], [dms(r[li + 1])]
            rest = r[li + 2:]
        lat = [v for v in lat if v and 26 < v < 31]
        lon = [v for v in lon if v and 80 < v < 89]
        if not lat or not lon:
            continue
        out.append({"name": r[1], "mw": mw, "river": r[3] if "River" in head[3] else None, "promoter": r[head.index("Promoter")] if "Promoter" in head else None,
                    "lat": sum(lat) / len(lat), "lon": sum(lon) / len(lon), "where": rest[0] if rest else None,
                    "cod": rest[1] if len(rest) > 1 else None})
    return out


class NpPower(Source):
    info = SourceInfo(
        id="np_power",
        title="Operating power plants (DoED licence lists)",
        publisher="Department of Electricity Development, Ministry of Energy, Water Resources and Irrigation, Nepal",
        homepage="https://doed.gov.np/",
        license="© Department of Electricity Development, Nepal. Published lists, used here with attribution.",
        description="Hydropower plants of more than 1 MW and solar farms in commercial operation, with capacity, river, "
        "promoter, location (the middle of the latitude/longitude range given in the licence) and commercial operation "
        "date (Bikram Sambat).",
        used_for=["Hydropower and solar resources on the map", "Energy by province"],
    )

    def fetch(self, force=False):
        for kind, url in PAGES.items():
            self.download(url, f"{kind}.html", force=force)

    def process(self):
        plants = {}
        for kind in PAGES:
            plants[kind] = parse((self.raw_dir / f"{kind}.html").read_text(encoding="utf-8", errors="replace"))
            print(f"    {kind}: {len(plants[kind])} plants, {sum(p['mw'] for p in plants[kind]):,.1f} MW")
        return {"vintage": "DoED operating projects lists", "_files": [f"{k}.html" for k in PAGES], **plants}
