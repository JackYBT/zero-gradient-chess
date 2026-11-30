# ONEBIT

Rewrite integer connections as fixed signed power-of-two paths: every expanded edge has sign ±1 and a fixed shift. Keep original nonlinearities, narrowing behavior and float operations.

From the repository root, with `numpy`, `chess==1.11.2` and a C++17 compiler:

```sh
nice -n 10 python analysis/run.py onebit --quick
nice -n 10 python analysis/run.py onebit
```

Quick mode checks 64 static positions and eight depth-5 searches. Full mode requires **77,723 identical static scores and 1,000 identical depth-5 moves and node counts**, separately for Neon and Fable. Results are in ignored `integer-verification.json`; coefficient reconstruction/range proofs are in `integer-proof.json` and counts in `inventory.json`.

Expected accepted scope:

| Net | Integer connections | Retained float connections | Expanded signed edges |
|---|---:|---:|---:|
| Neon | 41,865 (98.081%) | 819 | 52,178 |
| Fable | 73,356 (100%) | 0 | 101,782 |

The initial inventory excludes Fable's four phase-gate coefficients: add four to its integer and expanded-edge counts. Original integer labels remain routing selectors. This is **not** one bit per original coefficient, a compressed executable, a speedup claim, or removal of activation products.

**Astra negative result:** direct expansion reconstructed coefficients exactly but changed float accumulation rounding on one of 77,723 positions: **19 → 20 cp**, row 874 (one-based). [MISMATCH.json](MISMATCH.json) retains the counterexample. Astra's original float network is the accepted fallback; the normal runner deliberately does not label it binarized.

To reproduce that separate failed candidate after a full ONEBIT run:

```sh
python -c "import sys, shutil; from pathlib import Path; sys.path.insert(0, 'analysis/onebit'); from verify import compile_astra_eval; p=Path('analysis/onebit'); shutil.copytree(p/'baseline/astra', p/'reduced/astra', dirs_exist_ok=True); compile_astra_eval()"
nice -n 10 python analysis/onebit/attempt.py
```

`attempt.py` prints an exactness failure as its expected scientific negative; inspect its generated mismatch record. The accepted integer checks fail with a nonzero exit on mismatch.

For the historical operation/storage analysis, first run full SHRINK and ONEBIT, then:

```sh
nice -n 10 python analysis/onebit/profile_ops.py
nice -n 10 python analysis/onebit/profile_boolean.py
nice -n 10 python analysis/onebit/account_final.py
nice -n 10 python analysis/onebit/pack_routes.py
```

These preserve scalar versus Boolean operation units and distinguish retained selectors from expanded edges. See the historical [REPORT.md](REPORT.md) and [chart](onebit-bars.png).

## Known issues

These qualifications apply to the historical operation-count claims in [REPORT.md](REPORT.md); they do not change the tested integer rewrite or its equality results.

- **Fable's setup benchmark runs the dense layer twice.** `set_fen()` calls `clear()`, which calls `dense()` on the empty board, and then calls `dense()` again after placing pieces. An instrumented call confirms two passes, each with 1,266 blocks × 8 lanes × 4 heads = **40,512 scalar product sites**. Thus the reported **81,032** includes both passes plus eight second-layer products. The separate **8-product** final-evaluation count excludes the already-computed first layer. Neither count measures work per search node: search uses incremental `col_fwd()` updates through `make()`/`flush()`. See the [original Fable implementation](../../authors/fable/fable-open-1006-736d69c3f0a6/engine.cpp) and [profiling procedure](profile_ops.py).
- **“Float connections” describes storage dtype, not necessarily noninteger values or runtime float multiplication.** Of Neon's **819 nonzero float-stored connections, 479 are exact integers**: 48 mobility readouts, 146 `W_out_lin`, 101 `W4a`, 59 `W4b`, and 125 `W4_out` values. All 146 nonzero `W_out_lin` values are integers. The profiler groups retained readout operations together, including the engine's integer-specialized `w3b_int_fast` path, under `retained_weight_products`; the report's description of that category as float products is therefore too broad. These values have not been newly converted or independently certified as exact rewrites. See the [published tensors](../../authors/neon/neon-open-0029-1d9517f37693/weights.npz), [inventory definition](inventory.py), [original readout paths](../../authors/neon/neon-open-0029-1d9517f37693/purenet_v21.hpp), and [profiling counters](profile_ops.py).
- **The 1,324 removed Neon product sites include 224 zero-coefficient products.** The king readout executes its three output columns for both perspectives, including **200** zero-weight products; the first two pawn-structure readouts add **24** more. These are **16.9%** of the counted removed sites. The reported **66.161%** conversion share uses source-level sites including these zeros, not useful nonzero arithmetic or measured machine instructions. See the [original readout loops and weights](../../authors/neon/neon-open-0029-1d9517f37693/purenet_v21.hpp) and [rewrite substitutions](integer_rewrite.py).
- **Astra's mismatch is a truncation-boundary flip, but not a one-ULP difference between outputs.** A fresh `c++ -O3 -march=native` probe of the [retained counterexample](MISMATCH.json), using the [direct expansion](attempt.py), reads the final float32 value immediately before the original `int(...)` conversion: baseline **19.999998092651367** (`0x419fffff`), candidate **20.000003814697266** (`0x41a00002`). The baseline is one ULP below 20 and the candidate is two ULPs above it: their difference is **three ULPs**, or **0.0000057220458984375**, producing **19 → 20 cp** after truncation. These float values describe the reproduced build; compiler and arithmetic choices can affect them. This small difference still fails the exact-equality requirement. It does not establish that every possible signed-edge implementation must fail. See the [original evaluation and final cast](../../authors/astra/astra-open-0025-a92ac82553b4/engine.cpp).
