"""Subset the OFL faces the hub chrome, the demo plate and Cotter & Key use into small woff2 files.

Sources are the Fontsource npm packages pinned in package.json (devDependencies, OFL-1.1). The script writes
fonts/*.woff2, copies each package's licence to fonts/licenses/, and records every file's source, axes, glyph set,
size and sha256 in fonts/SOURCES.json, which the fonts test reads.

Run from packages/design after `npm ci`, with the pinned subsetter (it isn't a dependency of the kit's Python package):

    uv run --no-project --python 3.12 --with fonttools==4.69.1 --with brotli==1.2.1 python tools/subset_fonts.py
"""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path

import fontTools
from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

PKG = Path(__file__).resolve().parent.parent
NM = PKG / "node_modules"
OUT = PKG / "fonts"
LICENSES = OUT / "licenses"

ASCII = "".join(chr(c) for c in range(0x20, 0x7F))
EXTRAS = "\u00a0·—–‘’“”…→←↑↓↗×≤≥•°§±½№✓"
TEXT = ASCII + EXTRAS
FEATURES = ["kern", "liga", "calt", "tnum", "lnum", "case"]

# (output, family, role, npm package, file in the package, axes pinned or limited, weights in @font-face)
JOBS = [
    (
        "instrument-sans-var.woff2",
        "Instrument Sans",
        "Hub type: pages, hub bar, links",
        "@fontsource-variable/instrument-sans",
        "files/instrument-sans-latin-standard-normal.woff2",
        {"wdth": 100, "wght": (400, 700)},
        "400 700",
    ),
    (
        "martian-mono-var.woff2",
        "Martian Mono",
        "The plate, readouts, IDs and amounts (shared by every client)",
        "@fontsource-variable/martian-mono",
        "files/martian-mono-latin-standard-normal.woff2",
        {"wdth": 87.5, "wght": (300, 600)},
        "300 600",
    ),
    (
        "big-shoulders-display-var.woff2",
        "Big Shoulders Display",
        "Cotter & Key display: headings, part names, tags",
        "@fontsource-variable/big-shoulders-display",
        "files/big-shoulders-display-latin-wght-normal.woff2",
        {"wght": (500, 900)},
        "500 900",
    ),
    (
        "barlow-400.woff2",
        "Barlow",
        "Cotter & Key text, regular",
        "@fontsource/barlow",
        "files/barlow-latin-400-normal.woff2",
        None,
        "400",
    ),
    (
        "barlow-600.woff2",
        "Barlow",
        "Cotter & Key text, semibold",
        "@fontsource/barlow",
        "files/barlow-latin-600-normal.woff2",
        None,
        "600",
    ),
]


def subset_to(font: TTFont, text: str) -> None:
    opts = subset.Options()
    opts.layout_features = FEATURES
    opts.hinting = False
    opts.desubroutinize = True
    opts.name_IDs = ["*"]
    opts.notdef_outline = True
    sub = subset.Subsetter(opts)
    sub.populate(text=text)
    sub.subset(font)


def names(src: Path) -> dict[str, str]:
    """The source font's own copyright, family and licence records (name IDs 0, 1, 13, 14, 16)."""
    table = TTFont(src, lazy=True)["name"]
    get = lambda i: (table.getDebugName(i) or "").strip()  # noqa: E731
    return {
        "copyright": get(0),
        "family": get(16) or get(1),
        "license": get(13),
        "license_url": get(14),
    }


def build(src: Path, axes: dict | None) -> bytes:
    font = TTFont(src, lazy=False)
    subset_to(font, TEXT)
    if axes:
        font = instancer.instantiateVariableFont(font, axes, inplace=False, updateFontNames=False)
    buf = io.BytesIO()
    font.flavor = "woff2"
    # Keep the source's own head.modified: the default stamps the current time, so every run would differ.
    font.recalcTimestamp = False
    font.save(buf)
    return buf.getvalue()


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    LICENSES.mkdir(parents=True, exist_ok=True)
    records = []
    for out, family, role, package, rel, axes, weights in JOBS:
        pkg_dir = NM / package
        version = json.loads((pkg_dir / "package.json").read_text())["version"]
        info = names(pkg_dir / rel)
        if "trial" in " ".join(info.values()).lower():
            raise SystemExit(f"{rel}: the name table mentions a trial version")
        data = build(pkg_dir / rel, axes)
        (OUT / out).write_bytes(data)
        # The package's LICENSE header doesn't always carry the face's copyright line, so the font's own record leads.
        licence = f"{package.split('/')[-1]}-OFL.txt"
        (LICENSES / licence).write_text(
            f"Copyright notice in the font: {info['copyright']}\n\n"
            + (pkg_dir / "LICENSE").read_text()
        )
        records.append(
            {
                "file": out,
                "family": family,
                "weights": weights,
                "role": role,
                "copyright": info["copyright"],
                "license": "OFL-1.1",
                "license_file": f"licenses/{licence}",
                "source": {"npm": package, "version": version, "file": rel},
                "axes": {
                    k: list(v) if isinstance(v, tuple) else v for k, v in (axes or {}).items()
                },
                "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            }
        )
        print(f"{out:34s} {len(data):7d} bytes")
    manifest = {
        "about": "Written by tools/subset_fonts.py. Every face is self-hosted, subset and under the SIL Open Font License 1.1.",
        "subsetter": {"fonttools": fontTools.version, "features": FEATURES, "hinting": False},
        "glyphs": "Printable ASCII (U+0020 to U+007E) plus: " + EXTRAS.replace("\u00a0", "U+00A0 "),
        "fonts": records,
    }
    (OUT / "SOURCES.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
    print(f"{'total':34s} {sum(r['bytes'] for r in records):7d} bytes")


if __name__ == "__main__":
    main()
