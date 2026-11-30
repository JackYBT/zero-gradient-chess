# Post-release analysis evidence

These files contain fresh descriptive recomputations from retained tensors and position scores, and whitelisted historical match records. They do not replace the released engines or add new games.

- `concept-budget.json`: every reduced coefficient assigned to an explicit source family. Routing excluded; sharing conventions differ. `recompute_claims.py` supplies the exact grouping.
- `concept-overlap.json`: twelve-family semantic crosswalk, with selected source-map annotations and generator line references. It is reviewer categorization, not proof of identical block behavior.
- `duplicate-pawn-circuits.json`: sixteen within-network duplicate pairs for each network, exact input indices, coefficient values and biases. The two networks express the same rank-seven pawn condition with different scales; this is not an assertion that cross-network raw coefficients match.
- `equal-material-scores.csv` and `equal-material-summary.json`: original corpus row, FEN and three scores for 18,163 selected positions. Material is P=100, N=B=300, R=500, Q=900, K=0, white minus black. The 96.1% sign agreement uses the 8,593 rows where **both** compared absolute scores are at least 50 centipawns.
- `rounding-replacement-positions.csv` and `rounding-replacement.json`: 2,633 before/after position observations and the 22 exact coefficient locations. Replacing zero with -1 gives a raw -6-centipawn term, not the intended -3. No game-strength claim.
- `tensor-checks.json`: exact zero, integer-valued connection and occupancy-tying checks, with Astra component diagnostics distinguished from zeroing interventions.
- `fable-ablations.json`, `fable-ablation-games.csv`, and four `.patch` files: historical predecessor tests. Every match uses 100 games, eight engine threads, 10+0.1, development opening pairs 0–49. The patches zero selected output coefficients; they do not remove computation. Public aggregate intervals use **ablated candidate minus intact predecessor**. Original intervals were negated and endpoints reversed, not refitted. All 400 game outcomes and point estimates were independently recounted. These games do not measure ablations of the final released Fable network.

## Provenance and transformations

`analysis-source-manifest.json` records original SHA-256 digests under generic source labels and the transformation for tensor/position-derived outputs. The overlap, tensor-check and Fable evidence files carry their own source receipts. The digests identify retained originals without disclosing private filenames or paths. They do not make unavailable original logs downloadable.

Fable exports only whitelisted summary fields and game outcome/FEN fields. PGN player identity, site, event and internal job fields are not exported. Source diffs use generic before/after paths. Exported CSVs use LF line endings. No prose report assertion is used as a numerical input.

Run `python verify_evidence.py` to recount the included CSV evidence and aggregate arithmetic without original logs. It does not independently rerun the matches, confidence interval procedure, engines or source generation.

For full derivation, after generating the existing analysis outputs, run:

```
python recompute_claims.py --audit GENERATED_ANALYSIS --release REPO --output OUTPUT --rounding
python recompute_tensor_checks.py GENERATED_ANALYSIS REPO OUTPUT/tensor-checks.json
python export_concept_overlap.py GENERATED_ANALYSIS/tracemap OUTPUT/concept-overlap.json
```

`GENERATED_ANALYSIS` must contain the retained/generated SHRINK baseline/reduced tensors, dumps, structure, large FEN corpus and original static score rows, plus generated TRACEMAP maps and the reconstructed FEN suite. The existing public core runner does not necessarily create every historical input at these filenames. Input absence must fail; do not substitute a new corpus while retaining historical labels. Numerical code sets one numerical thread; no engine searches or training occur here. `--rounding` evaluates the unchanged released Python reference twice per position.

`extract_fable_ablations.py --input RESULT_JSON BASELINE_SOURCE CANDIDATE_SOURCE --output OUTPUT` supports repeated `--input` triplets for original historical logs held by the maintainers. Public CSVs permit aggregate recounting without those originals. Source hashes and diffs permit provenance review but are not a complete reproduction environment for the predecessor matches.

The approximately 17.2k common-concept pruning proposal is not included as a measured result: no exact retained parameter-selection artifact was found. Corpus correlations, semantic overlap and static interventions do not explain the complete-engine Elo gap causally.
