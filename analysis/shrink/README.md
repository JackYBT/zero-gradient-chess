# SHRINK

Apply input-independent proofs of dead units and exact duplicate rows. Float accumulation order is retained; units merely unobserved on a sample are not pruned as lossless.

From the repository root, with `numpy`, `chess==1.11.2` and a C++17 compiler:

```sh
nice -n 10 python analysis/run.py shrink --quick
nice -n 10 python analysis/run.py shrink
```

The quick command checks 64 static positions and eight depth-5 searches per engine. The full command checks **77,723 static positions and 1,000 depth-5 searches per engine**, requiring identical integer scores, moves and node counts. `verification.json` records the actual sample sizes.

Expected reduced nonzero coefficient counts: **40,098 Neon; 79,099 Fable; 13,084 Astra**. Wiring adds **91,538; 79,099; 13,084** index values, respectively. Fable's authored first-layer units fall from **6,968 to 6,936**; the padded active loop falls from 10,128 to 6,936. Astra has no certified removable units. Its sparse encoding uses more scalar entries than its dense tensor.

The runner creates ignored `structure.json`, `verification.json`, source-integrity evidence and lossless archives. The original audit's smallest measured archives were **21,549 / 18,176 / 14,516 bytes**; compression/library versions can affect bytes. The Neon minimum is zero-only sparse, and Astra's minimum is dense compressed, rather than the most aggressively reduced sparse form.

Optional diagnostics after a full run:

```sh
nice -n 10 python analysis/shrink/benchmark.py
nice -n 10 python analysis/shrink/lossy_diagnostics.py
```

These measure timing and lossy candidates without promoting them as exact. The historical [REPORT.md](REPORT.md) and [chart](shrink-bars.png) separate graph counts, actual bytes and fixed buffer capacities. The core runner does not repeat the historical timing passes or separately reconstructed 433-position check.
