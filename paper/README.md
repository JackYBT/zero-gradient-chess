# Technical report

`paper.tex` is the single source. `build.sh` renders it two ways:

- `paper.pdf`: two-column PDF, built with tectonic (bibliography from `refs.bib`).
- `paper.html`: a self-contained HTML page (figures inlined as SVG), built with pandoc
  (`--citeproc`, `html.css`, `html-filter.lua`).

## Build

```sh
PYTHON=/path/to/python-with-matplotlib TECTONIC=/path/to/tectonic PANDOC=/path/to/pandoc ./build.sh
```

`figures/make_figures.py` reads only `data/progress.csv` and `data/pure-net-verdicts.json`. It redraws
both figures (PDF, PNG, SVG). To draw Figure 2 from the final held-out evaluation, give the time
(Pacific) when that evaluation started:

```sh
FINAL_SINCE="2026-12-01 12:00:00" ./build.sh
```

## Data snapshot

- `data/progress.csv` is a copy of the leaderboard progress file taken at 04:52 PT on 29 Nov 2026.
- `data/pure-net-verdicts.json` holds each entry's PURE NET audit verdict at the same time. Rows rated
  before their verdict landed are listed as `AWAITING_AUDIT` in the CSV, and the figure script counts
  them once the verdict passed.

At launch, replace both files with the final versions (`results/leaderboard/progress.csv`, and the
verdicts in `results/design-verdicts/`) and rebuild. Then check every number in the text against
the new data: the best entries, the entry counts in the Figure 1 caption, and the Astra range in §6.

## Placeholders to fill at launch

Each placeholder is a `\TBD{...}` in `paper.tex`. It renders as bold `[TBD: ...]` in both outputs.

| Placeholder | Where | What to put |
|---|---|---|
| `\TBD{final-400 summary}` | Abstract | Final 400-game held-out Elo [95% CI] per model, with scale label |
| `\TBD{neon}`, `\TBD{fable}`, `\TBD{astra}` | Table 1, "Final 400" column | Final 400-game held-out Elo [CI] of each final entry |
| `\TBD{final-400 protocol and date}` | §5, held-out confirmations | Date, openings set, CPUs and opponent ladder of the final evaluation |
| `\TBD{final Lichess-anchored ratings}` | §5, Lichess-anchored | Final Maia-anchored refit of the final entries, if run |
| `\TBD{final head-to-head, if run}` | §6, raw play | Final entries vs their own model's raw play, or delete the sentence |
| `\TBD{final cost}` | Table 4 | Final total spend including the held-out evaluation (provider-billed where available) |
| `\TBD{repository URL}` | Availability | Public repository URL |
| `\TBD{provenance headline: regeneration and fingerprint results}` | Abstract | One clause: regeneration matched for all final entries; exact-equal share vs public NNUE |
| `\TBD{regeneration result per entry: tensors compared, hashes matched}` | §3(a) | From `provenance/REGENERATE.md` |
| `\TBD{zero share per net}` | §3(b) | Fingerprint stats from `provenance/` |
| `\TBD{round-value share per net}` | §3(b) | Fingerprint stats |
| `\TBD{distinct-value count per net}` | §3(b) | Fingerprint stats |
| `\TBD{KS, max correlation, exact-equal share}` | §3(b) | Comparison with the public Stockfish NNUE net |
| `\TBD{fingerprint figure from provenance/fingerprint_hist.png}` | Figure 1 (framed box) | Copy the image to `figures/fingerprint_hist.png` (plus an `.svg` for the HTML) and replace the `\fbox{...}` with `\includegraphics[width=\columnwidth]{figures/fingerprint_hist}` |
| `\TBD{isolation test summary}` | §3(c) | From `provenance/isolation/` |
| `\TBD{commit counts and span per author}` | §3(d) | From `provenance/history/` |
| `\TBD{entries submitted after 05:08 PT on 29 Nov and whether they grew}` | §12, disclosed nudge | Astra and Fable entries after the nudge and their parameter counts |
| `\TBD{Lichess bot URL}` | Availability | Lichess bot profile URL |

Before launch, also:

- Update the snapshot times and the development numbers in the Abstract, §5 and Table 1 if newer
  entries beat the current bests.
- Update Table 4 from the ledgers: the Fable authoring and Cloud CPU rows grow while authoring runs.
- Rerun the leak scanner over `paper/`.
- `paper.tex` line 181 (the "How it was run" paragraph) names Parfit on purpose. It must say "the vision
  and workflow Parfit is building" and must never say or imply that Parfit ran this. The scanner exception covers only that line.
