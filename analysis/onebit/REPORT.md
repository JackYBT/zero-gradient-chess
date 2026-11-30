# ONEBIT — exact integer rewrites, with float and nonlinear work retained

Historical analysis completed 2026-11-29. No training or automated tuning.

## Result

**Neon: 98.081% of nonzero connection coefficients are in the accepted binary integer scope; 819 float connection coefficients remain at original precision. Fable: 100% of connection coefficients are in the accepted integer scope. Astra: retained at full precision after the recorded direct-expansion failure.**

Neon and Fable each pass **77,723 / 77,723 identical static scores** and **1,000 / 1,000 identical best moves AND node counts at depth 5**. The fixed signed-shift paths preserve every original integer coefficient exactly and retain the original narrowing semantics. These are expanded arithmetic representations, **not one bit per original coefficient and not a demonstrated storage or speed reduction**. Routing labels, shift positions, biases and code still take space.

**Every nonlinearity is kept unchanged:** clips, ReLUs, thresholds, GLU products, bilinear attack gates, Boolean attack/mobility masks, phase blending, final output scaling and final score rounding. Binarizing connection weights does not remove activation × activation products.

## L1, L2 and L3 — separate claims

| Level | Definition | Result |
|---|---|---|
| L1 pure binary connections | Present edges have weight +1 or −1; fixed power-of-two wiring allowed | Neon integer blocks and Fable integer connections use exact signed-shift paths, or retain their already-binary Boolean/LUT implementation. Neon is a hybrid because its float layers remain. Fable meets this **expanded connection-arithmetic** definition; fixed biases, clips, divisions and nonlinear products remain. |
| L2 binary plus one scale per neuron/layer | Binary connections, one shared scale | No extra real scale was introduced. The accepted L1 paths also fit L2 trivially with scale 1. No separate same-width L2 compression result is claimed. Arbitrary per-edge scales would not satisfy this definition. |
| L3 ternary | −1, 0, +1 entries | The same signed-edge graph can represent absent edges as zero. No distinct ternary conversion or additional savings are claimed. |
| Full precision retained | Original float arithmetic | Neon: all float connection arrays, mobility, W4 and readouts unchanged. Astra: entire original float32 net retained. |

The levels overlap; their percentages must not be added. “100% integer connections” also does not mean a one-bit executable, one-bit activations, removal of fixed normalization, or removal of nonlinear products.

## Connection counts

Denominator: nonzero **connection coefficients**, excluding biases, thresholds and original routing arrays. Existing Fable occupancy tying is retained; phase-gate coefficients are included (four nonzeros), making this denominator 73,356 rather than the initial inventory's 73,352. These counts must not be compared directly with the author's expanded 176,305-slot convention.

| Net | Integer coefficients served by binary paths | Float coefficients retained | Binary scope share | Expanded binary edges for integer scope |
|---|---:|---:|---:|---:|
| Neon | 41,865 | 819 | 98.081% | 52,178 |
| Fable | 73,356 | 0 | 100.000% | 101,782 |
| Astra | 0 newly converted | 13,072 original nonzero connections kept | 0% newly converted | No accepted new expansion |

Neon includes W_lin, W1_ray, W1_psq, W1_pstruct, W1_k, W_pstruct_out, W_k_out, W_safe and W3a/b. Its **15,456 / 15,456 ray weights are already ±1**. W1_psq has **2,880 / 3,024 nonzero weights already ±1 (95.238%)**; its other 144 weights need one shifted edge each. The 52,178-edge count includes these already-binary connections. Integer coefficients account for 41,865 / 42,684 connections; the remaining **1.919% are the 819 float coefficients**.

Fable has 101,782 expanded signed-shift edges for 73,356 shared nonzero connection coefficients. Astra's original unit-valued float entries remain as authored; its 0% figure describes new conversion scope, not absence of any originally unit-valued entries.

## Arithmetic and proof

Canonical signed digits use d=2−(n mod 4) for odd n, then n=(n−d)/2, with the original sign restored. This minimizes nonzero digits for an individual radix-2 signed-digit expansion; it is not a global minimum circuit with arbitrary shared subexpressions.

`fixed_routes.py` creates immutable tables of (±1, shift) edges and dispatches each original integer label to a fixed path. **The original integer values remain as routing labels in this prototype; they are not multiplied by activations in converted paths.** `binary_product` accumulates signed shifted magnitudes in int64, then the existing destination assignment performs the original narrowing. `binary_value` handles active raw-input coefficients. No digit extraction or generic multiplication is performed in the forward helper. Existing binary ray lookup and Boolean convolution paths stay intact. Original float readout products, including the author's integer-specialized float readout path, remain intact.

`integer-proof.json` verifies coefficient reconstruction and conservative legal-input bounds. Neon: linear input sums −2,126,336…2,126,336 (int32), ray −5…1 and pawn-map −15…2 (int8), pawn-structure −3,136…384 and king −1,152…1,449 (int16). Pawn/king output absolute bounds are 925,824 / 72,704, within int32. Fable's first-layer absolute bound is 627, maximum int16 lane product 1,040, and absolute output sum 978,496. Thus replacing the vector lane products by exact wide products preserves their result. Intermediate signed-shift sums fit int64. Float addition order is unchanged in both accepted nets.

## Multiplications: two distinct numbers

Counts below are **source-level scalar operation equivalents**, including zero-weight vector lanes. They are not disassembled CPU MUL/FMA instruction counts. We measured all 77,723 positions and checked every instrumented score against the original engine. Search position construction and incremental updates are distinct from the final eval call, so both scopes are reported. Cache behavior follows the recorded corpus order.

(a) **Weight × activation products:** the integer subset becomes signed shifts/additions; retained float readout products remain.

(b) **Activation × activation products:** gates, blending and output scaling stay unchanged. They are not removed by binary weights.

| Net / scope | (a) Before | (a) After | (b) Scalar nonlinear products, before → after |
|---|---:|---:|---:|
| Neon — final eval only | 2,001.168 | 677.168 | 49.984 → 49.984 |
| Neon — position construction + eval | 2,001.168 | 677.168 | 49.984 → 49.984 |
| Fable — final eval only | 8.000 | 0.000 | 2.000 → 2.000 |
| Fable — position construction + eval | 81,032.000 | 0.000 | 2.000 → 2.000 |
| Astra — final eval only, source-derived | 8.000 | 8.000 | 0.000 → 0.000 |

Neon's (b) scalar mean is **49.984** (range 45–57): data-dependent GLU products plus three final blend/scale products. In addition, its bilinear L2 has **6,216 stored nonconstant logical product edges**, averaging **81.317 active source-edge terms per position** (range 30–151). These remain implemented with the original bitboard/LUT machinery, not scalar multiply instructions. Double-attack intersections and mobility/safety masks add **13.879 Boolean product sites per position** (range 2–30), also unchanged. These Boolean counts have different units from scalar products and are **not summed into a CPU multiplication total**. Affine-threshold bitwise implementation details and fixed routing-mask operations are excluded from these graph-product counts.

Fable retains **two scalar activation products**, mg×phase and eg×(24−phase). Its eight clipped second-layer readout products become signed-shift paths. Astra's eight final weight-product expressions and zero scalar activation-product expressions are source-derived from the unchanged final eval; **no further Astra run was made**.

### Shares of weighted work

- Neon: **66.161%** of counted weight-product sites become binary shift/add paths; **33.839%** remain weight products associated with retained float coefficients. This is **1,324 removed products vs 677.168 retained products per eval**, not a 98% product reduction.
- Fable: **100%** of counted weight-product sites become signed-shift paths, in both scopes. The two activation products remain.
- Input weighted additions were already additions. For full position construction plus eval, Neon has **1,096.871** such integer additions and Fable **17,307.955**, on average. Including those in a broader weighted-contribution/MAC-equivalent denominator gives binary shares **78.142% / 100%**; retained shares are **21.858% / 0%**. This broader denominator is separate from actual product-site counts.
- Signed-shift term executions per constructed position plus eval average **3,158.709 / 51,905.623** for Neon/Fable. Expansion trades arithmetic form and routing work; no speedup is claimed.
- Fixed unit conversions and normalization (for example Neon's phase normalization and Fable's division by 24), bit operations, address arithmetic and search bookkeeping remain. They are not learned weight products or activation × activation products. **No net is advertised as having “no multiplications.”**

## Storage bits before and after

The original typed tensors are retained as selectors, floats, biases and routing data; the dictionary is extra. A dictionary edge is stored as an int8 sign plus uint8 shift (16 container bits, two possible sign values). Each route record budgets a signed 64-bit selector and two uint32 offsets (128 bits). Shared dictionary edges are **1,359 for Neon / 1,015 for Fable**; applying them at each original connection yields the larger expanded edge counts above.

The numeric-payload columns exclude schema/code. Before sparse uses original dtype values plus uint32 coordinates for nonzero matrix connections, keeping the other original arrays; Fable’s already-sparse input value vectors reuse their existing addresses and do not receive redundant coordinates. It is a transparent storage budget. Before dense is the original materialized representation, preserving Fable's existing sparse/tied input representation. Fable and Astra generate weights at startup, so this is not a claim that they ship standalone dense files.

| Net | Before typed payload, bits | Before sparse budget, bits | After retained selectors + dictionary, bits | After portable file incl. schema, bits |
|---|---:|---:|---:|---:|
| Neon | 36,978,320 | 2,547,568 | 37,057,024 | 37,072,888 |
| Fable | 3,731,552 | 3,707,904 | 3,784,144 | 3,790,104 |
| Astra unchanged | 422,944 | 837,408 (optional sparse budget) | 422,944 | No new file; original retained |

The new portable files round-trip exactly: `artifacts/neon-binary-routing.bin` (**4,634,111 bytes**) and `artifacts/fable-binary-routing.bin` (**473,763 bytes**). zlib level 9 gives **51,124 / 118,771 bytes**, respectively. These are an interchange format; tested engines use equivalent generated tables, not a new native loader. Neon's native 57,801-byte NPZ remains unchanged. This is **not a model-storage shrink claim**.

Executables grew: Neon **242,936→244,296 bytes**, Fable **150,072→166,728 bytes**. Original fixed buffer capacities remain.

## Astra negative result retained

The direct dyadic edge expansion failed at row 874: `rnbqkb1r/p2n1ppp/4p3/3pP3/1p1P4/P7/1P2NPPP/R1BQKBNR w KQkq - 0 1`. Original **19 cp**, candidate **20 cp**; **1 mismatch / 77,723**. Coefficients reconstructed exactly but splitting their additions changed float32 accumulator rounding. Astra is not exactly binarized by **that tested direct expansion**. This does not prove every conceivable exact binary circuit impossible. No further Astra work or search was run after the decision to retain the original network. `MISMATCH.json` and the original evidence remain intact; `REPORT-initial-stop.md` preserves the earlier report.

## Verification ledger

| Check | Neon | Fable | Astra |
|---|---|---|---|
| Static scores, 77,723 positions | PASS, 0 mismatches | PASS, 0 mismatches | Direct expansion FAIL, 1 mismatch; full precision retained |
| Depth 5, 1,000 best moves AND node counts | PASS | PASS | NOT RUN for failed candidate |
| Integer range and CSD reconstruction | PASS | PASS | No new integer rewrite |
| Instrumented operation counts vs original static scores | PASS, 77,723 | PASS, 77,723 | Source-derived final-head count only |
| Extra Boolean product instrumentation | PASS, 77,723 | Not applicable | Not run |
| Portable routing-container round trip | PASS | PASS | Original retained |
| Nonlinearities and float layers preserved | Source review PASS | Source review PASS | Original fallback unchanged |

Corpus and search settings are the same as SHRINK: all four local books and retained development-game positions deduplicated to 77,723 legal FENs; all 1,000 nonterminal heldout-book FENs for search; Threads=1, Hash=16, TT/history reset per search. Scores are the exact integer values returned by the engines. Corpus files and hashes are retained. Deterministic fixed-depth equality is not a guarantee of identical clock-limited play if speed changes.

Reproduction: see [README.md](README.md). Retained measurements describe the original audit; runtime and binary sizes vary by platform.
