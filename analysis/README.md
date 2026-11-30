# Inspecting the hand-written networks

These tools map weights back to generator statements, remove proven redundant structure, and test exact signed-edge rewrites. They use the published author sources and games; they do not train or tune weights.

| Tool | Question | Reproduce |
|---|---|---|
| [TRACEMAP](tracemap/README.md) | Which source lines wrote each weight? | `python analysis/run.py tracemap` |
| [SHRINK](shrink/README.md) | Which units are provably dead or exact duplicates? | `python analysis/run.py shrink` |
| [ONEBIT](onebit/README.md) | Can integer connections be expressed as signed, shifted unit edges? | `python analysis/run.py onebit` |

From the repository root, create and activate a virtual environment and install `numpy` and `chess==1.11.2`. A C++17 compiler named `c++` is required. Run commands under `nice -n 10` when sharing a computer. The runner sets BLAS and OpenMP limits to one thread; engines run serially at one thread.

`--quick` checks 64 static positions and eight depth-5 searches for SHRINK and ONEBIT. It is a smoke test, **not** a rerun of the full published audit. Full checks use 77,723 static positions and 1,000 depth-5 searches per accepted engine and can take much longer than ordinary CI. TRACEMAP always checks all tensor hashes; `--causal` additionally runs its 433-position ablations.

Preparation copies inputs into ignored working directories under each tool. Published author sources are never edited. Generated weights, dumps, binaries, and per-position outputs are intentionally not distributed. Run one command at a time within a checkout: the output directories are reused.

Each `REPORT.md` retains the original audit's findings and limitations. Reports describe historical measurements; generated JSON records the current run. Binary sizes, throughput, compressed bytes, and float details can vary with toolchain. Hash or score discrepancies fail the reproduction and must be investigated, not silently accepted.

**Limits:** exact deterministic evaluation and fixed-depth search equality do not guarantee the same clock-limited moves. ONEBIT is edge expansion, not one bit per original weight. Neon retains float connections; Astra's direct float expansion failed and its original network remains the accepted fallback.

The small `summary.csv` tables retain the values used for the published charts. Install the optional `matplotlib` dependency and run `python analysis/plot.py shrink` or `python analysis/plot.py onebit` to render those reference values as `reference-chart.png`. The historical PNGs are preserved; this renderer reproduces their data rather than their exact typography.
