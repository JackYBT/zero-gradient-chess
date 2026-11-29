#!/bin/sh
# Build paper.pdf and paper.html from paper.tex. Run from anywhere; all paths are relative to this file.
# Needs: python with matplotlib (figures), tectonic (PDF), pandoc (HTML). Point TECTONIC, PANDOC and
# PYTHON at the binaries if they are not on PATH.
set -eu
cd "$(dirname "$0")"
PYTHON="${PYTHON:-python3}"
TECTONIC="${TECTONIC:-tectonic}"
PANDOC="${PANDOC:-pandoc}"

"$PYTHON" figures/make_figures.py ${FINAL_SINCE:+--final-since "$FINAL_SINCE"}
"$TECTONIC" --keep-logs paper.tex
"$PANDOC" paper.tex -f latex -t html5 --standalone --embed-resources --citeproc --number-sections --shift-heading-level-by=1 \
  --bibliography=refs.bib --default-image-extension=svg --lua-filter=html-filter.lua --math-method=mathml \
  --metadata title="Hand-Written Neural Chess: Three LLMs Set Every Weight by Hand" \
  --css=html.css -o paper.html
"$PYTHON" inline_svg.py paper.html
rm -f paper.log paper.aux paper.bbl paper.blg paper.out
echo "built paper.pdf and paper.html"
