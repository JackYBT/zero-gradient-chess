"""Replace base64 SVG <img> tags in paper.html with the SVG markup itself.

Inline SVG keeps the page self-contained, stays readable and avoids one huge base64 line.
"""
from __future__ import annotations

import base64
import re
import sys

IMG = re.compile(r'<img\b[^>]*?src="data:image/svg\+xml;base64,([A-Za-z0-9+/=]+)"[^>]*>')
PROLOG = re.compile(r"^\s*(<\?xml[^>]*\?>\s*)?(<!DOCTYPE[^>]*>\s*)?", re.S)


def inline(match: re.Match) -> str:
    svg = base64.b64decode(match.group(1)).decode("utf-8")
    svg = PROLOG.sub("", svg)
    return svg.replace("<svg ", '<svg role="img" style="width:100%;height:auto" ', 1)


def main(path: str) -> None:
    with open(path, encoding="utf-8") as handle:
        page = handle.read()
    page, count = IMG.subn(inline, page)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(page)
    print(f"inlined {count} SVG figures")


if __name__ == "__main__":
    main(sys.argv[1])
