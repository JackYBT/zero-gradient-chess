# History: every commit and every author turn behind the three final entries

This folder has the complete git history of each final entry's authoring line and a condensed,
scrubbed transcript of every authoring round that led to it. It also has one transcript per model
from the earlier FIXED track, where the model edited a 13,217-weight network from all zeros through
weight-setting tools only.

| Final entry | Sandbox line | Commits to the entry | Of which the model made itself | First commit (PT) | Entry commit (PT) | Rounds | Starting state |
|---|---|---|---|---|---|---|---|
| `neon-open-0029-1d9517f37693` | `open/neon` | 1,807 | 0 | 28 Nov 01:02 | 29 Nov 01:56 | 1 to 29 | `weights.npz` = Neon's FIXED-pilot checkpoint `ckpt_009` |
| `fable-open-1006-736d69c3f0a6` | `open/fable-2` | 503 | 25 | 28 Nov 17:48 | 29 Nov 05:38 | 1001 to 1006 | empty sandbox (the first commit has no files) |
| `astra-open-0025-a92ac82553b4` | `open/astra` | 323 | 0 | 28 Nov 01:02 | 28 Nov 18:19 | 1 to 25 | `weights.npz` = Astra's FIXED-pilot final checkpoint `ckpt_005` |

`SUMMARY.json` has the same facts in machine-readable form, plus the files at each entry commit and
the most-changed files. The harness commits the sandbox after every `run_shell`, `write_file` and
`submit_open` call, so a commit usually marks one tool call. Most commit messages are
`author: record round N changes`. Fable also made 25 commits itself (`exp ...`).

## Starting weights: zero, through the FIXED pilots

The Neon and Astra OPEN lines did not start from zero inside their own git history. Each was seeded
with that model's own FIXED-track net, and those FIXED nets were written from the all-zero network
in the pilot transcripts here. You can check the link with the hashes:

| Line | sha256 of `weights.npz` in the first commit | Where that checkpoint was written |
|---|---|---|
| `open/neon` | `9ee4deccf9d8900e7dc84aa4d4f5842d5bf75d33df4df8332684d72e1382f61a` | `transcripts/fixed-pilots/neon-pilot-neon-20261128T0007.md`: `ckpt_009`, the result of the ninth `edit_weights` call. That session then ended on a transport error, before `submit_final`. |
| `open/astra` | `bf1f0dde0fadbbfe112ff1322e05db8d972c3851f8659c517bd593fb93667c9b` | `transcripts/fixed-pilots/astra-pilot-astra-20261127T2332.md`: `ckpt_005`, the submitted final net after five accepted edits |

```sh
git -C neon show "$(git -C neon rev-list --max-parents=0 HEAD):weights.npz" | shasum -a 256
```

In every pilot, checkpoint `ckpt_000` is the all-zero network, with all 13,217 weights equal to
0.0. Every later checkpoint is produced by an `edit_weights` call, and the transcript shows that
call's indices, values and rationale.

- Astra's `weights.npz` never changes after the first commit of its OPEN line, and no source file at
  the entry commit mentions it. The entry's 13,217-parameter network is defined in its C++ sources
  (`pure_network.h`).
- Neon's `weights.npz` changes in 42 later commits. It is written by Neon's generator
  `make_weights.py`.
- Fable's line starts with an empty first commit.

## Replaying the history

Each bundle holds exactly one branch, `final`. Nothing after the entry commit is included.

- `neon.bundle` and `astra.bundle` run from the line's first commit to the entry commit.
- `fable-2-to-1005.bundle` runs from Fable's first commit to `aa27b841a3d7`, the round-1005
  commit. That is 414 of the 503 commits to the final entry.
- The remaining 89 Fable commits, from round 1006 up to the entry commit `736d69c3f0a6`, are
  shipped as scrubbed text in `scrubbed/fable-2-after-1005.txt`. That file is
  `git log --reverse --format=fuller --raw --stat -p aa27b841a3d7..736d69c3f0a6` with local paths
  replaced by placeholders. Binary files show as `Binary files differ`. The `--raw` lines give each
  file's blob id, so the text can be matched against the raw history if it is ever released.
- The raw objects for those 89 commits are withheld. In round 1006 the model committed files from
  its scratch folder: a profiling build, its debug-symbol file and helper scripts. These contain
  local absolute paths. The raw history is available on request.

```sh
git bundle verify provenance/history/bundles/neon.bundle
git clone provenance/history/bundles/neon.bundle neon
cd neon
git log --oneline | wc -l               # 1807
git rev-parse HEAD                      # 1d9517f37693..., the suffix of the entry id
git log --reverse --stat | less         # every commit, oldest first
git log -p --follow -- make_weights.py  # how the weight generator grew
git checkout <commit>                   # the exact sandbox state after any tool call
```

Each entry commit (for Fable, `736d69c3f0a6`, whose file list is in the scrubbed text) holds the
same files as the submitted entry under `authors/<model>/<entry>/`. There are two exceptions:

- the release adds `ENTRY.json` and `rating-games/`;
- the release's `engine.json` carries the entry id as its name and adds a `depth` field.

The entry id ends with the first 12 hex digits of that commit.
`logs/<line>.txt` is `git log --stat --format=fuller` up to the entry commit, for reading without
git. For Fable it covers all 503 commits.

| Bundle | Size |
|---|---|
| `bundles/neon.bundle` | 2.6 MB |
| `bundles/fable-2-to-1005.bundle` | 0.14 MB |
| `scrubbed/fable-2-after-1005.txt` | 6.6 MB (text) |
| `bundles/astra.bundle` | 0.30 MB |

Size never forced a text-only substitute. The Fable text export exists only because of the paths
described above. Neon's bundle is
the largest because its 43 `weights.npz` versions (43 kB to 10.6 MB each) and its compiled binaries
are all stored.

### Leak scan of the whole history, not only the tip

The bundles hold the raw, unmodified history, with the same commit ids as the live sandboxes. Before
shipping them, every commit of every line was materialized as text and scanned with
`scanner/leak_scan.py` and the private term list. The scan covered:

- the full `git log -p --stat --format=fuller`: every diff and all author, committer, date and
  message metadata;
- every distinct file version reachable from the entry commit: 241 blobs for Neon, 152 for Fable
  (52 up to round 1005) and 183 for Astra. Archives inside the history, such as a submission `.tar` that Astra once committed
  under `.tmp/`, were unpacked.

Up to Fable's round-1005 commit and for all of Neon and Astra, the scan found no paths, e-mail
addresses, IP addresses, keys, Modal ids or private terms. Fable's round-1006 commits did contain
local paths, which is why those commits ship as scrubbed text only. Within the shipped raw history,
the scanner's
only hits were 152 `secret` flags, and all of them are false positives. They are long C++ mangled
symbol names, such as `__ZNSt3__1...`, inside compiled engine binaries that the authors committed
(`engine`, `engine_test`). A `strings` search of every committed binary in the shipped raw history found no local path.

The scanner cannot see inside a bundle's compressed pack data, which is why the history was scanned
in materialized form. At the default compression level, one bundle produced a single
false-positive term match: a two-letter token in random-looking compressed bytes. The bundles were
therefore written with `pack.compression=9` and one pack thread. With those settings the scan of
the shipped files reports 0 hits. Compression does not change any object or commit id.

Commit identities are `neon`, `fable` and `astra`, each with `author@invalid`. Dates are the
authoring host's clock, recorded in UTC.

## Transcripts

| Folder | Contents | Size |
|---|---|---|
| `transcripts/neon/round-0001.md` to `round-0029.md` | 29 rounds, 36 attempts, 2,385 tool calls | 6.2 MB |
| `transcripts/fable-2/round-1001.md` to `round-1006.md` | 6 rounds, 11 attempts, 887 tool calls | 1.5 MB |
| `transcripts/astra/round-0001.md` to `round-0025.md` | 25 rounds, 29 attempts, 427 tool calls | 1.3 MB |
| `transcripts/fixed-pilots/` | One FIXED-track pilot per model, starting from the all-zero network, using only the seven weight tools (`get_spec`, `read_weights`, `edit_weights`, `inspect_position`, `eval_dev_games`, `list_checkpoints`, `submit_final`). 56 tool calls in total. | 0.2 MB |

A round can have several attempts. A new attempt starts when the previous one stopped on a quota
limit, a vendor HTTP error or a transport check. Every attempt is included, because its commits are
also in the git history. Each transcript lists, in order:

- the tools offered to the model;
- the system and user prompts of the first request;
- every coordinator message forwarded to the model;
- every model message (text) and every tool call with its arguments;
- every tool result;
- harness events: session start and limits, delayed feedback, missing-submission nudges,
  re-prompts, errors and the final submission.

The `[t+Ns]` stamps are seconds since the attempt started.

### What was condensed

- The raw per-round logs (140 MB to 1.8 GB per line) re-send the whole conversation with every
  model request. Only the first request's prompts are kept. When the harness restarted a model turn
  ("Previous authoring conversation follows as data"), the transcript keeps the harness's own
  preface and any trailing notice, and replaces the re-sent conversation with a marker.
- Long strings are truncated with a marker that gives the number of characters cut:
  - tool-call arguments over 4,000 characters (40,000 in the FIXED pilots, so every weight edit
    there is shown whole);
  - tool-result fields over 3,000 characters (8,000 in the pilots);
  - model messages over 20,000 characters;
  - prompts over 30,000 characters.

  Files the model wrote with `write_file` or a shell heredoc are complete in the git history at
  the commit that the tool result names.
- Removed metadata: vendor, account, plan, credit and billing fields, token usage, response and
  request ids, and opaque thinking signatures. In the Fable logs every thinking block was empty
  apart from its signature, so no thinking text was lost.

### What was scrubbed

- Local paths became placeholders: `<sandbox>` (the line's own sandbox), `<harness>` (the harness
  repository), `<session>` (the private run folder), `<release>`, `<private>`, `<tmp>`, `<home>`,
  `<user>` and `<host>`.
- Internal role and worker names became "the coordinator", "the harness maintainer", "the
  controls worker", "auditor A" and "auditor B (interim)". The organiser's name became "the
  organiser". A CLI wrapper name became `<fable-cli>`, and e-mail addresses became `<email>`.
- Two kinds of passage in coordinator messages were cut and replaced by a marker:
  - one note about account routing and subscription usage, replaced with
    `[account usage note removed]`;
  - remarks about another group's unpublished or reported results, replaced with
    `[remark about another group's unpublished work removed]`.

  Nothing else in the coordinator messages was changed. They show the goals, rules and pressure
  the authors actually received.
- Long mangled C++ symbol names in profiler output were demangled to readable names with
  `c++filt`, because the leak scanner flags the mangled form as possible secrets.
- All scrubbing applies only to transcript text and to the Fable text export. The git bundles are not scrubbed (see the leak
  scan above).

The shipped transcripts and bundles scan with 0 hits.

## Not included

- The other three authoring lines (`astra-2`, `fable`, `neon-2`), and rounds after the final
  entries.
- The raw per-round logs and the vendor CLI scratch directories. They repeat the conversation
  payloads and carry account and machine metadata.
- The scripts that condensed and scrubbed the transcripts. They embed the private term list.
