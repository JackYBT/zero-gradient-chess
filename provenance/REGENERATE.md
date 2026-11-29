# Regenerating the weights

Question this answers: *are the shipped weights really produced by the code the models wrote,
or could they have come from somewhere else?*

Run from the repository root:

```sh
sh provenance/reproduce.sh
```

Requirements: `python3` with `numpy`, and a C++17 compiler (`c++`, override with `CXX=...`).
The script copies each entry to a temporary directory, runs the author's own generator or
start-up code there, and compares the result with what is shipped. Nothing under `authors/`
is touched. Results go to `provenance/build/`; the run recorded below is in
[`REGENERATE.json`](REGENERATE.json). It took about 12 seconds.

**How tensors are compared.** For every tensor: name, dtype, shape and the sha256 of its raw
array bytes. The sha256 of the whole `.npz` file is reported too, but a zip container can
differ while every tensor is identical, because zip headers depend on the writer. That is
exactly what we saw (see "File-level hashes").

Recorded run: Python 3.12.13, numpy 2.5.5, Apple clang 21.0.0, arm64.

## Results

| Entry | What is checked | Result |
|---|---|---|
| Neon `neon-open-0029` | `make_weights.py` run in a copy, compared with the shipped `weights.npz` | **41 of 41 tensors identical (2,876,052 values). File sha256 identical.** |
| Neon | the author's engine, built from source and reading the *regenerated* file, against the generator's own reference forward pass `eval_fen_ref` | **identical evals on 58 of 58 positions** |
| Astra `astra-open-0025` | the network the engine builds at start-up (`pure_network.h`, `initPure()`), dumped by two builds (`-O3`, `-O0`) | **7 of 7 tensors identical between builds (13,217 values)**, and equal to the hashes recorded here |
| Astra | the shipped `weights.npz`, rebuilt by replaying the model's 5 literal edit calls onto the all-zero network | **8 of 8 tensors identical. File sha256 identical, and so are all 6 recorded checkpoint hashes (zero network plus each edit).** |
| Fable `fable-open-1006` | the tensors `engine.cpp` writes at start-up (`build_units()`, `init_net()`), dumped by two builds (`-O3`, `-O0`) | **14 of 14 tensors identical between builds**, and equal to the hashes recorded here. Our recount gives 176,305 parameters, the same as the engine's own count; there are 6,968 units in 10,128 slots |
| Fable | the unmodified engine built by the author's `build.sh`, plus a separate `-O0` build, against a forward pass written in Python from the dumped tensors alone | **identical evals on 58 of 58 positions, for both builds, for both the incremental and the from-scratch eval** |

The 58 positions are 8 fixed FENs and the first 50 positions of the public development book
`harness/books/dev.epd` (listed in `regen/regen.py`).

## Per entry

### Neon

`make_weights.py` imports only `math`, `os` and `numpy`. It writes `weights.npz` next to
itself (it uses `os` only for that path) and then runs its own colour-symmetry checks on 24
positions (all passed, see `build/neon-make_weights.log`). The engine loads `weights.npz` at
start-up (`engine.cpp` `find_weights_path`, `purenet_v21.hpp` `load`). Built from the
author's source and run in the copy, where only the regenerated file exists, it returns the
same eval as the generator's pure-tensor reference evaluator on every one of the 58 positions.
This shows that the regenerated tensors are the ones the engine plays with.

### Astra

The engine does **not** read `weights.npz`. With the default build (no `CLASSICAL_BRANCH`)
`engine.cpp` includes `pure_network.h`, and `initBase()` calls `initPure()`. That function
fills `w1`, `b1`, `w2` and `w3` from literal constants and a cosine/sine formula. `psqt` is a
literal 768-value array, and `b2` and `b3` are never assigned, so they stay zero. No source
file in the entry opens a file. `regen/astra_dump.cpp` includes the author's unmodified
`pure_network.h`, calls `initPure()` and writes the seven arrays out.

Astra's `evaluate()` does not read `w2`. It uses an algebraically equivalent specialisation
that hard-codes `w2`'s sparsity pattern: every unit `j` sums hidden units `4*(j/2)+j%2` and
`4*(j/2)+2+j%2`, which is exactly where `initPure()` writes ones.

The shipped `weights.npz` is the model's **own earlier network** from a fixed-architecture
authoring session that came before this track (format `hwchess-net-v0`, 768-16-8-1). The
harness placed it in the sandbox before the first author turn as "your own prior network".
It is identical in all 44 Astra entries that contain it. In that session the model could
change weights only through a tool that writes literal numbers into named tensor cells. The
tool had no code, no file access and no optimiser. `regen/astra_seed_edits.json` holds the 5
accepted edit calls verbatim: 1,648 scalar writes, each with the model's stated rationale. A
sixth call was rejected because its indices and values did not line up, and nothing from it
was applied. Replaying the accepted calls onto zeros reproduces the recorded file hash after
every edit, and the shipped file at the end. 676 of the 768 `psqt` values in the engine's
`pure_network.h` equal that earlier table. The header itself says: "The linear residual is
inherited from this program's own authored weights."

### Fable

There is no weight file. `engine.cpp` writes every tensor at start-up in `build_units()` and
`init_net()`. `regen/fable_dump.cpp` `#include`s the unmodified `engine.cpp`, renames its
`main` with a preprocessor macro, calls the same start-up functions (`init_tables`,
`init_zobrist`, `init_net`) and copies the arrays out. It dumps the per-unit bias, the
middlegame, endgame and king-group output weights, the effective first-layer matrix
(10,128 x 768, as the forward pass applies it), the builder's raw entries, the PSQ tables
and the small second-layer and gate constants. A forward pass written in Python from those
arrays alone reproduces the engine's `eval` output exactly. So the dump is the complete set
of values the evaluation uses.

## File-level hashes

All tensors are identical whichever Python version runs the generators. The bytes of the
`.npz` container are not. With Python 3.12 (numpy 2.0.2 or 2.5.5) the regenerated files are
byte-identical to the shipped ones. With Python 3.9.6 and numpy 2.0.2, every tensor is still
identical, but the zip headers record a different "version needed to extract" (20 rather
than 45). That changes the file sha256 of Neon's file and of the replayed Astra checkpoints.
`reproduce.sh` then reports `FILE-BYTES-DIFFER` for the checkpoint replay, and still passes
on the per-tensor checks.

## What this does and does not show

It shows that every number the three engines evaluate with is produced by the code in the
entry, or, for Astra's unused `weights.npz`, by a recorded sequence of literal edits. It
does not by itself show where the *ideas* in that code came from. For that, see the
histograms and correlation tests in [`README.md`](README.md), and the statement on
remembered knowledge there.
