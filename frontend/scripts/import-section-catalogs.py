"""Extract the supported numeric properties from the original steel reference tables."""

import argparse
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import ZipFile


OUTPUT = Path(__file__).resolve().parents[1] / "src/core/catalog/data"
XML = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
OPEN_FAMILIES = ("W", "M", "S", "HP", "C", "MC", "WT", "MT", "ST", "L")


def aisc_rows(workbook):
    with ZipFile(workbook) as archive:
        shared = ET.fromstring(archive.read("xl/sharedStrings.xml"))
        strings = ["".join(text.text or "" for text in si.findall(".//s:t", XML)) for si in shared]
        data = ET.fromstring(archive.read("xl/worksheets/sheet2.xml")).find("s:sheetData", XML)

    def cells(row):
        return {
            re.match(r"[A-Z]+", cell.attrib["r"]).group(): (
                strings[int(value)] if cell.get("t") == "s" else value
            )
            for cell in row
            if (value := cell.findtext("s:v", namespaces=XML)) is not None
        }

    header = cells(data[0])
    assert [header[c] for c in ("A", "C", "F", "AM", "AQ", "AU", "AX")] == [
        "Type", "AISC_Manual_Label", "A", "Ix", "Iy", "Iz", "J",
    ]
    for row in list(data)[1:]:
        source = cells(row)
        family = source.get("A")
        if family not in (*OPEN_FAMILIES, "HSS", "PIPE"):
            continue

        def number(column):
            return float(source[column])

        ix, iy = number("AM"), number("AQ")
        if family == "L":
            # Iz is the minor principal inertia. The sum of inertias is invariant.
            iz = number("AU")
            ix, iy = ix + iy - iz, iz
        if family == "L":
            dimensions = [number(c) for c in ("G", "O", "V")]
        elif family in OPEN_FAMILIES:
            dimensions = [number(c) for c in ("G", "L", "Q", "T")]
        elif source.get("K", "–") != "–":
            if family == "HSS":
                family = "HSS-Round"
            dimensions = [number("K"), number("W" if family == "PIPE" else "X")]
        else:
            depth, width, thickness = (number(c) for c in ("I", "N", "X"))
            family = "HSS-Square" if depth == width else "HSS-Rectangular"
            dimensions = [depth, width, thickness]
        yield [family, source["C"], number("F"), ix, iy, number("AX"), dimensions]


def atm_rows(pdf):
    import pymupdf

    # Part 3 property tables. Deduplicate geometry listed under multiple grades.
    pages = {27: "CHS", 28: "CHS", 29: "CHS", 30: "RHS", 31: "RHS",
             32: "RHS", 33: "RHS", 34: "SHS", 35: "SHS", 36: "SHS", 37: "SHS"}
    seen = set()
    with pymupdf.open(pdf) as document:
        for page, family in pages.items():
            sizes = None
            text = document[page].get_text(sort=True)
            assert "DIMENSIONS AND PROPERTIES" in text
            for line in text.splitlines():
                match = re.match(rf"^\s*([0-9. x]+?)\s+{family}\s+(\d.*)$", line)
                if not match:
                    continue
                dimensions = list(map(float, match[1].replace("x", " ").split()))
                if len(dimensions) > 1:
                    sizes = dimensions[:-1]
                if not sizes:
                    raise ValueError(f"Missing size on PDF page {page + 1}: {line}")
                thickness = dimensions[-1]
                name = "x".join([*(f"{n:g}" for n in sizes), f"{thickness:g}"]) + f" {family}"
                if name in seen:
                    continue
                seen.add(name)
                values = match[2].split()
                a, x, y, j = {
                    "CHS": (4, 5, 5, 9), "SHS": (4, 5, 5, 10), "RHS": (5, 6, 10, 14),
                }[family]
                area, ix, iy, torsion = (float(values[index]) for index in (a, x, y, j))
                yield [family, name, area, ix, iy, torsion, [*sizes, thickness]]


def write(name, rows, expected_count):
    rows = list(rows)
    keys = {(family, name) for family, name, *_ in rows}
    if len(rows) != expected_count or len(keys) != expected_count:
        raise ValueError(f"{name}: expected {expected_count} rows, found {len(rows)} ({len(keys)} unique)")
    if any(min(area, ix, iy, torsion, *dims) <= 0 for _, _, area, ix, iy, torsion, dims in rows):
        raise ValueError(f"{name}: nonpositive properties")
    OUTPUT.mkdir(parents=True, exist_ok=True)
    (OUTPUT / name).write_text("[\n" + ",\n".join(json.dumps(row, separators=(",", ":")) for row in rows) + "\n]\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--aisc", type=Path, help="AISC Shapes Database v16.0 workbook (v160-3)")
    parser.add_argument("--atm", type=Path, help="Austube Mills DCTHS, August 2013 PDF (requires PyMuPDF)")
    args = parser.parse_args()
    if not (args.aisc or args.atm):
        parser.error("provide --aisc or --atm")
    if args.aisc:
        write("aisc-v16.json", aisc_rows(args.aisc), 1660)
    if args.atm:
        write("atm-2013.json", atm_rows(args.atm), 251)
