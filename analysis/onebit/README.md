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
