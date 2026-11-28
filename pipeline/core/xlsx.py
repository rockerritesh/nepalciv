"""A minimal .xlsx reader (standard library only): sheet names and cell values as rows of Python values."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}
REL_NS = "{http://schemas.openxmlformats.org/package/2006/relationships}"


def _col_index(ref: str) -> int:
    letters = re.match(r"[A-Z]+", ref).group(0)
    n = 0
    for ch in letters:
        n = n * 26 + (ord(ch) - 64)
    return n - 1


class Workbook:
    def __init__(self, path: str | Path):
        self.zf = zipfile.ZipFile(path)
        self.shared = self._shared_strings()
        self.sheets = self._sheet_paths()

    def _shared_strings(self) -> list[str]:
        try:
            root = ET.fromstring(self.zf.read("xl/sharedStrings.xml"))
        except KeyError:
            return []
        return ["".join(t.text or "" for t in si.iter(f"{{{NS['m']}}}t")) for si in root.findall("m:si", NS)]

    def _sheet_paths(self) -> dict[str, str]:
        wb = ET.fromstring(self.zf.read("xl/workbook.xml"))
        rels = ET.fromstring(self.zf.read("xl/_rels/workbook.xml.rels"))
        target = {r.get("Id"): r.get("Target") for r in rels.iter(f"{REL_NS}Relationship")}
        out = {}
        for s in wb.find("m:sheets", NS):
            t = target[s.get(f"{{{NS['r']}}}id")].lstrip("/")
            out[s.get("name")] = t if t.startswith("xl/") else "xl/" + t
        return out

    def rows(self, sheet: str) -> list[list]:
        """All rows of a sheet as lists (missing cells are None; numbers are int/float; text is str)."""
        root = ET.fromstring(self.zf.read(self.sheets[sheet]))
        out: list[list] = []
        for row in root.iter(f"{{{NS['m']}}}row"):
            vals: list = []
            for c in row.findall("m:c", NS):
                k = _col_index(c.get("r"))
                t = c.get("t")
                v = c.find("m:v", NS)
                if t == "s" and v is not None:
                    val = self.shared[int(v.text)]
                elif t == "inlineStr":
                    val = "".join(x.text or "" for x in c.iter(f"{{{NS['m']}}}t"))
                elif v is None or v.text is None:
                    val = None
                elif t in ("str", "e"):
                    val = v.text
                elif t == "b":
                    val = v.text == "1"
                else:
                    f = float(v.text)
                    val = int(f) if f.is_integer() else f
                while len(vals) < k:
                    vals.append(None)
                vals.append(val)
            r = int(row.get("r")) - 1
            while len(out) < r:
                out.append([])
            out.append(vals)
        return out
