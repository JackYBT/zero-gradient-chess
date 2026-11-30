# Evidence for the 2026-11-30 update

This directory publishes sanitized excerpts behind the update's formerly unpublished **U** (process) and **A** (numerical) claims. It contains no new games and changes no released match results. Source manifests give the SHA-256 of each retained original, a generic source description and the exact field selection, calculation or redaction. Hashes identify the originals; they cannot authenticate their contents without access to them. Private originals are not included.

## Process claims

[process.json](process.json) contains the minimal selected records, their transformations and a source index. [process-manifest.json](process-manifest.json) records the export hashes. Inspect these named fields:

| Claim | Field and verification |
|---|---|
| 47 missing Fable design verdicts, rounds 6–17 | `feedback_missing`: 47 actual feedback response projections; original result keys and zero exact `design_audit` occurrences. Absence was measured before projection. |
| Original effort received reasons at 23:12, passed at 03:40 | `feedback_repair`: actual response 23:12:37, repaired submission 03:27:55, audit authority time 03:40 next day. |
| Second effort's 11-minute repair | `feedback_repair`: response 22:52:15, submission 23:03:18, audit pass 23:05. The 11 minutes measures receipt to submission. |
| Approximately 22-hour testing restriction | `capability_timeline`: 00:28 grant, 01:03 execution restriction, 02:15 prompt prohibition, replacement validation ending 23:15. Capabilities and receipt differed by author; not an identical outage for all tools. |
| End-of-run 1,295 jobs (808/370/117) | `author_job_counts`: immutable retained counter snapshot taken November 30; author totals include analysis and match jobs, including failures. |
| Match sizes | `match_request_sizes`: 678 Astra, 334 Neon and 115 Fable author match requests; means 29.6018, 40.6228, 133.6522 requested games. Five infrastructure probes are excluded using the hashed attribution record. These are not completed-game means. |
| Unknown Astra API cost | `astra_api_cost`: contemporaneous operational receipt, not a provider invoice or reconciled amount. |
| Finalist-selection chronology | `challenger_matches` and `selection_ratings`: selected timing, scores and public progress rows. No claim that an unselected entry would win a fresh held-out evaluation. |
| Astra voluntarily changed representation | `astra_voluntary_retreat` and `selection_ratings`: source paragraph plus 2,692.7 to 2,255.7 development transition. No isolated causal attribution. |
| Instruction differences and cross-author information | `instruction_versions` and `cross_author_information`: exact public instruction sentences and the paper's size-nudge disclosure. The stronger shared-file distribution mechanism is not reconstructed. |

From the repository root:

```sh
python evidence/verify_process.py
```

Expected: `PASS`, 47 feedback responses, 1,295 author jobs. It checks source references, totals and request-size arithmetic in the published projection. It cannot independently prove absence in undistributed raw messages or authenticate the underlying counter cache.

## Numerical claims

[analysis-guide.md](analysis-guide.md) explains the measurement definitions and complete derivation commands. [analysis.json](analysis.json) inventories files and expected hashes; [analysis-source-manifest.json](analysis-source-manifest.json) gives original tensor/corpus hashes and transformations. Additional source receipts are embedded in the overlap, tensor-check and Fable files.

| Claim | Evidence |
|---|---|
| Complete coefficient budgets | [concept-budget.json](concept-budget.json); explicit family grouping in [recompute_claims.py](recompute_claims.py) |
| Twelve shared concept families | [concept-overlap.json](concept-overlap.json); source annotations and semantic crosswalk, not proof of identical whole-block behavior |
| Sixteen duplicate rank-seven pawn circuits per network | [duplicate-pawn-circuits.json](duplicate-pawn-circuits.json); exact input indices, coefficients and biases |
| Equal-material correlations | [equal-material-summary.json](equal-material-summary.json) and [18,163 score rows](equal-material-scores.csv); P=100, N=B=300, R=500, Q=900, K=0 |
| Neon rounding replacement | [rounding-replacement.json](rounding-replacement.json) and [2,633 before/after rows](rounding-replacement-positions.csv); 193/433 and 1,051/2,200 changed, maxima 12 and 18 centipawns |
| Additional coefficient accounting | [tensor-checks.json](tensor-checks.json): zero counts, integer-valued connections, ray tying and Astra component diagnostics |
| Fable predecessor ablations | [fable-ablations.json](fable-ablations.json), [400 game outcomes](fable-ablation-games.csv), and [king safety](king-safety.patch), [pawns](pawn-structure.patch), [reach](slider-and-knight-reach.patch), [all hidden units](all-hidden.patch) source interventions |

```sh
python evidence/verify_evidence.py
```

Expected: `PASS` for budgets, 18,163 material/correlation rows, 2,633 rounding rows and 400 historical game outcomes. The verifier recomputes aggregate correlations, changes and Elo point estimates. Historical confidence intervals were extracted from the original match summaries and sign-reversed for candidate-minus-baseline; they were not refitted. The update reports the reciprocal intact-minus-ablated advantage.

The derivation scripts require the documented retained or generated analysis inputs. The public core runner does not recreate every historical file at the required names; do not substitute a different corpus while retaining a historical label. Source hashes permit a custodian to check the exact inputs. Public CSVs permit the aggregate checks without private logs.

## Limits and omitted assertions

No exact parameter-selection artifact supports the proposed 17.2k common-concept network, so the update removes that size estimate. No invoice establishes Astra fallback spend, no record proves simultaneous receipt of restored tools by every author, and no controlled experiment isolates the Elo effect of missing feedback or the rounding replacement. The larger trained control remains incompletely released. These gaps are disclosed rather than filled with inferred evidence.
