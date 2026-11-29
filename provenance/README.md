# Provenance: where the weights come from

The skeptic's question is: *"Are you sure it didn't just download weights from somewhere?"*

This directory holds checks that anyone can run in a few seconds.

1. **Regenerate.** Every value each PURE NET engine evaluates with comes out of the code in
   that entry. For Neon, the code rebuilds a weight file that is byte-identical to the shipped
   file. For Astra and Fable, the engine builds its weights at start-up. Two separate builds
   produce identical tensors, and a forward pass over the dumped tensors reproduces the
   engine's eval exactly. Details: [`REGENERATE.md`](REGENERATE.md).
2. **Fingerprint.** The value distributions of the hand-set nets are compared with a public
   trained net (Stockfish 17.1's small NNUE) and with a gradient-trained control net of
   Astra's architecture. No hand-set weight vector closely matches a public one once plain
   piece values are removed, and no non-trivial weight value matches exactly.
3. **How the large nets were written.** Every value is either a literal in the source or the
   output of a formula in the source. Nothing is read from data files, and there is no
   optimisation loop. Counts and grep results are below.
4. **Isolation.** Authors worked in an OS-enforced sandbox with no network and no reads
   outside the sandbox; the profile, a re-runnable probe and its limits are in
   [`isolation/`](isolation/README.md).
5. **History.** Each final entry's full git history and condensed transcripts of every
   authoring round, so anyone can watch the weights being written: [`history/`](history/README.md).

```sh
sh provenance/reproduce.sh                                   # regenerate and check (python3 + numpy, C++17)
python3 provenance/fingerprint.py path/to/nn-37f18f62d772.nnue  # figure + statistics (numpy, matplotlib)
```

The public net is not shipped. Get it from
`https://tests.stockfishchess.org/api/nn/nn-37f18f62d772.nnue` (sha256
`37f18f62d772f3107e1d6aaca3898c130c3c86f2ab63e6555fbbca20635a899d`; Stockfish names its nets
after the start of their sha256). It is Stockfish 17.1's `EvalFileDefaultNameSmall`
(`src/evaluate.h` at tag `sf_17.1`). `fingerprint.py` parses it with its own reader, which
was written against the `sf_17.1` source. The file's own description string reads "Network
trained with the https://github.com/official-stockfish/nnue-pytorch trainer."

## 1. Regeneration verdicts

| Entry | Verdict |
|---|---|
| Neon `neon-open-0029` | `make_weights.py` rebuilds all 41 tensors (2,876,052 values) bit-identically. File sha256 is identical too (`894e6697…cdf1ea`). The engine, reading the regenerated file, gives the same eval as the generator's reference forward pass on 58/58 positions. |
| Astra `astra-open-0025` | The engine's net (`pure_network.h`, built by `initPure()` at start-up, 13,217 values) is identical across `-O3` and `-O0` builds. The engine does not read the shipped `weights.npz`. That file is the model's earlier fixed-architecture net, and replaying its 5 recorded literal edit calls from zero rebuilds it bit-identically (sha256 `bf1f0dde…3667c9b`). |
| Fable `fable-open-1006` | No weight file. The start-up tensors are identical across `-O3` and `-O0` builds, and our recount gives 176,305 parameters, matching the engine's own count. Both builds of the unmodified engine match a forward pass over the dumped tensors on 58/58 positions. |

File-level sha256 matches with Python 3.12. With Python 3.9 every tensor still matches, but
the zip headers differ, so the file hash does not (details in `REGENERATE.md`).

## 2. Weight-value fingerprint

![weight-value histograms](fingerprint_hist.png)

| Net | Values | Exactly zero | Distinct values | Top-10 share¹ | Round share² | KS vs public³ |
|---|---:|---:|---:|---:|---:|---:|
| Neon (hand-set) | 2,825,241 | 98.4% | 507 | 84.0% | 99.3% | 0.46 |
| Astra engine net (hand-set; formula + literals) | 13,217 | 1.0% | 2,234 | 1.9% | 6.5% | 0.11 |
| Fable (hand-set; integer) | 176,305 | 9.5% | 289 | 93.6% | 100% (integer storage) | 0.67 |
| Astra `weights.npz` (hand-set by literal edits; not read by the engine) | 13,217 | 87.6% | 125 | 52.0% | 77.5% | 0.31 |
| Control net (gradient-trained, same 768-16-8-1 shape as Astra's) | 13,217 | 0.0% | 13,184 | 0.3% | 0.2% | 0.78 |
| Stockfish 17.1 small net (gradient-trained, public) | 3,088,648 | 4.4% | 52,349 | 20.3% | 100% (integer storage) | – |

¹ Share of nonzero values equal to one of the net's 10 most frequent nonzero values.
² Share of nonzero values that are exact multiples of 1/8 in the net's own stored units.
Integer-stored values are round by construction, so this column only means something for the
float nets.
³ Two-sample Kolmogorov-Smirnov statistic between the net's nonzero values and the public
net's, each standardised by its own mean and standard deviation.

What the values are:
- **Neon**: all 33 weight tensors of `weights.npz`. The other 8 tensors (`l2_*`: edge
  pointers, destinations, plane and ray ids, flags; 50,811 values) are index lists and are
  left out. Only 44,384 of Neon's weight values are nonzero.
- **Fable**: the parameters as the engine itself counts them. That means the first-layer
  entries written by the builder (tied occupancy weights counted once per piece), five
  values per unit, the PSQ tables, and the phase, tempo and second-layer constants.
- **Control net**: the 768-16-8-1 shape of Astra's net, fitted with Adam (12 epochs, learning rate
  0.002, seed 0) to about 5.6 million positions with Stockfish centipawn labels. The
  positions come from the public Lichess evaluation database, from public Lichess games of
  March 2016 that carry server-side Stockfish evaluations, and from a few thousand positions
  of Stockfish-played games. It was trained for the project's control experiments, not by
  any author model, and is shipped in `control/` (sha256 `e7465c3b153d72214ab48cc1dd0ff1df7f260ad6db2303e446ad6ed675a2618b`).
- **Stockfish**: every tensor. That is the feature-transformer biases (128) and weights
  (22,528 x 128), the PSQT weights (22,528 x 8), and all 8 layer stacks with biases. The
  zero padding columns are dropped.

Reading the table honestly:
- **Neon and Fable** look nothing like a trained net. Their few hundred distinct values are
  concentrated on a handful of numbers (84% and 94% of nonzero values are one of ten
  values), Neon is 98% exactly zero, and almost every value is round.
- **The trained nets** (control and Stockfish) have tens of thousands of distinct values and
  no dominant ones.
- **Astra's engine net is the exception, and we say so.** Its first layer is a smooth
  cosine/sine formula, so its values are mostly not round and its distribution is the
  closest of all to the public net's (KS 0.11). Value statistics alone cannot separate a
  formula-generated net from a trained one. For Astra the evidence is the regeneration: the
  formula in `pure_network.h` produces every value.

### Matching against the public net

**Exact equality.** We took the non-round values of each float net and checked them against
every public value divided by its nominal Stockfish quantisation scale: 127 for
feature-transformer values, 64 for affine weights, 127·64 for affine biases, 16 for PSQT.
- With "non-round" meaning *not a multiple of 1/1024*, the matches are **0 of 321** (Neon),
  **0 of 12,224** (Astra engine net), **0 of 108** (Astra `weights.npz`) and **0 of 13,159**
  (control). Fable has no non-round values.
- With the looser *not a multiple of 1/8*, the only matches are short binary fractions
  (±1/16, −3/16, 5/16). Every k/16 or k/64 grid contains these, so the matches mean nothing.

**Aligned correlation.** We mapped every 768-input weight vector of a net onto Stockfish's
11 x 64 HalfKAv2_hm piece-square planes. These vectors are the first-layer units and the
piece-square tables. Own and opponent pieces map to their planes, and both kings go onto the
one king plane. We tried 4 orientations. We then computed |Pearson r| against every
feature-transformer neuron of every king bucket (4,096 vectors) and every PSQT column (256),
and report the maximum. For reference, a "permutation null" gives the same maximum after
shuffling each of the net's own vectors, which shows the level reachable by chance with
those values.

| Net (vectors) | FT neurons, raw | FT neurons, plane-centred | PSQT, raw | PSQT, plane-centred |
|---|---|---|---|---|
| Neon (2,873) | 0.965 (null 0.831) | 0.850 (null 0.850) | 0.998 (null 0.122) | 0.730 (null 0.351) |
| Astra engine net (17) | 0.963 (null 0.220) | 0.369 (null 0.192) | 0.998 (null 0.121) | 0.632 (null 0.142) |
| Fable (6,970) | 0.963 (null 0.752) | 0.857 (null 0.810) | 0.999 (null 0.156) | 0.728 (null 0.321) |
| Astra `weights.npz` (16) | 0.962 (null 0.326) | 0.586 (null 0.338) | 0.998 (null 0.039) | 0.582 (null 0.137) |
| Control net (17) | 0.957 (null 0.235) | 0.444 (null 0.159) | 0.994 (null 0.088) | 0.588 (null 0.147) |
| Textbook piece values 1, 3, 3, 5, 9 (1) | 0.961 | – | 0.998 | – |
| 1,000 Gaussian random vectors | 0.211 | 0.213 | 0.109 | 0.175 |

- **The raw maxima near 1 are just piece values.** A single vector that says "pawn 1,
  knight 3, bishop 3, rook 5, queen 9, opponent negative" reaches the same 0.96 and 0.998 (the nets reach 0.96 and 0.994 to 0.999).
  Any chess evaluator that counts material correlates this strongly with Stockfish's
  material-like neurons.
- **Plane-centred** subtracts each 64-square plane's mean. This removes piece values and
  leaves only square patterns. Here no hand-set vector comes close to a copy (the maxima are
  0.37 to 0.86).
- For **Neon and Fable**, the feature-transformer maxima equal or barely exceed the
  permutation null. That means chance, given thousands of sparse vectors.
- For **piece-square tables**, all nets, including the gradient-trained control, reach
  0.58 to 0.73 against Stockfish's PSQT shapes. That is the level shared by any table that
  prefers central knights and advanced passed pawns.

## 3. How large nets were "hand-written"

Every value is either a literal typed in the source or the output of code the model wrote
that combines such literals: loops over squares and pieces, distances, ray geometry and
simple formulas. The counts below are *numeric literal tokens* in the code that builds the
weights. They include array sizes, loop bounds and square indices, not only weight values.

| Entry | Generator | Values produced | Literal tokens in the generating code | Data files read | Randomness | Optimisation |
|---|---|---:|---:|---|---|---|
| Neon | `make_weights.py` (Python) | 2,876,052 (44,384 nonzero weights + 50,811 index entries) | 2,797 in the construction code (helpers and `build_*`, lines 1-1992); 176 more in the reference evaluator and sanity tests | none | none | none |
| Astra | `pure_network.h`: `psqt` array + `initPure()` | 13,217 | 769 on the `psqt` line (768 values + size); 113 in the rest of the header | none | none | none |
| Fable | `engine.cpp` "NETWORK" section: `build_units()`, `init_net()` | 176,305 parameters (6,968 units) | 1,153 in lines 166-668 | none | none | none |

Where the values come from, in more detail:

- **Neon.** Builder functions write each tensor: `build_psqt`, `build_w_lin`, `build_w1_ray`,
  `build_w1_pawn`, `build_w1_k`, `build_layer2/3/4`.
  - Most nonzero values are small integers chosen per feature. For example, `W1_ray` holds
    only 0 and −1 to mark ray blockers, and `W1_psq` holds 4 distinct values.
  - Material, piece-square and king-safety values are written in literal tables and then
    mirrored for colour by code.
  - The 2,876,052 total is dominated by structural zeros: `W1_k` (32 x 768 x 48) is 98.8%
    zero.
- **Astra.** The engine's network has four parts:
  - `psqt`: 768 values typed as one literal array.
  - `w1` (12,288 values): `channel[k][t] * (1 + 0.30 cos(...) + 0.20 sin(...))` times +1 or
    −0.75. These are 48 typed channel weights shaped by a smooth spatial formula.
  - `b1` and `w3`: 16 and 8 values copied from 8 and 4 typed literals.
  - `w2`: 16 ones placed by formula. `b2` and `b3` are zero.
  - The unused `weights.npz` was written cell by cell through a literal-edit tool (1,648
    scalar writes in 5 calls, recorded in `regen/astra_seed_edits.json`).
- **Fable.** Typed tables give piece values, piece-square tables (9 tables of 64), and
  passed-pawn, shelter and king-attack constants. `build_units()` then creates each hidden
  unit with explicit board geometry, such as "a rook on s sees t when every square between
  is empty". It writes weights of ±8, 7, 6, −2 and so on into the first layer. 52,544
  piece-specific entries and 7,280 occupancy entries come out of those loops.

What a grep of the generating code finds:

- **File reads.** None in any generator. Neon's `make_weights.py` imports only `math`, `os`
  and `numpy`. It uses `os` only to build the output path and read back the written file's
  size, and it has no `open`, `np.load`, `json` or `pickle` calls. Astra's `pure_network.h`
  and Fable's `engine.cpp` contain no `fopen`, `ifstream` or `getenv`. The only file any
  engine reads is Neon's own `weights.npz`, which the engine loads at start-up.
- **Randomness.** None in any weight construction. Deterministic fixed-seed generators
  appear only outside the weights:
  - Fable's `rnd64()` (xorshift, fixed state) finds move-generation magics and Zobrist hash
    keys.
  - Astra (splitmix, fixed seed) and Neon's engine (splitmix64, fixed seed) make Zobrist
    keys.
  - Neon's `find_mask_magic` (`purenet_v21.hpp`) searches at load time for a collision-free
    multiply-shift table index. It compiles existing weights into a lookup table and fits
    nothing. The design audit checked that forcing it off gives identical evals.
- **Optimisation.** No `lstsq`, `linalg`, `scipy`, `torch`, gradients, `fit` or `minimize`
  anywhere in the generators.

**Remembered knowledge.** The models wrote values from what they know about chess. Some
tables resemble well-known published piece values and piece-square tables. Those public
values were themselves tuned long ago by people or by tools. The rules allowed this. What
the models did not do: copy files, nets or code, read data, or run any fitting. The
regeneration checks show the second part mechanically. The correlation test shows that
nothing beyond piece values lines up with a public trained net.

## Files

| File | Purpose |
|---|---|
| `reproduce.sh` | one-command regeneration check (writes `build/`) |
| `regen/regen.py` | tensor comparison, Astra edit replay, Fable/Neon eval checks |
| `regen/astra_dump.cpp`, `regen/fable_dump.cpp`, `regen/dump_writer.h` | dump the start-up tensors without editing the authors' files |
| `regen/astra_seed_edits.json` | Astra's literal edit calls that produced its `weights.npz` |
| `REGENERATE.md`, `REGENERATE.json` | regeneration results |
| `fingerprint.py` | statistics and figure (takes the public net path; does not ship it) |
| `fingerprint.json`, `fingerprint_hist.png`, `fingerprint_hist.svg` | fingerprint results |
| `control/gradient-trained-control-13k.npz` | gradient-trained control net (Astra's 768-16-8-1 shape) |
