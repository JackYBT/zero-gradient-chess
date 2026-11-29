# Isolation: what an author could and could not reach

Here is what each authoring model could reach while it wrote its OPEN-track engine and weights.
It also says which limits the operating system enforced, which ones the harness code enforced, and
which ones only the client configuration enforced. The goal is to answer one question: could an
author have downloaded or copied a trained network?

Files in this folder:

| File | Contents |
|---|---|
| `probe_sandbox.py` | Re-runnable probe. It builds the author sandbox profile for a fresh, empty temporary sandbox and runs 43 checks through the real `run_shell`, `read_file`, `write_file` and `dispatch` tool code. |
| `probe-output.json` | Output of `probe_sandbox.py` on the authoring host (macOS 26.2), 29 Nov 2026. 43 of 43 checks passed. Paths are replaced by placeholders. |
| `production-sandbox-validation.json` | Probe receipt for the six real author sandboxes (`astra`, `astra-2`, `fable`, `fable-2`, `neon`, `neon-2`), recorded at 23:12 PT on 28 Nov 2026 while the self-test tool was rolled out. Each line reports `private_denied`, `heldout_denied`, `network_denied` and `own_git_readable` as true. The script that produced it was not kept, so only this result file is available. |
| `author-tool-evidence.json` | What the model clients were configured to expose, with the tool calls actually made in the rounds that led to the three final entries. |

The code that builds the sandbox is `harness/transport/open_tools.py` (class `OpenTools`). The
release copy is byte-identical to the current source copy. The profile-building lines have not
changed since their first version, except for one addition described under the timing gap below.
The unit test `harness/transport/test_open_tools.py::test_real_filesystem_network_and_git_boundaries`
also exercises the boundary. It passed on the authoring host on 29 Nov 2026.

## Two layers

1. **The model process** is the vendor CLI or API client that talks to the model. It ran
   **outside** the OS sandbox, on the host, with network access, because it must reach the model
   vendor. It never touches files or the network for the author. Each client was configured so that
   the only tools the model could call were the six benchmark tools listed below. That
   configuration is the protection at this layer, and it is described per vendor further down.
2. **The author's commands** are everything the model ran through `run_shell`, plus the git
   snapshot and archive commands the harness runs for it. Each command runs under
   `/usr/bin/sandbox-exec -p <profile>` at `nice 10`, with the sandbox as working directory and a
   fixed, minimal environment. The macOS kernel enforces the profile.

`read_file` and `write_file` run in the harness process, not under `sandbox-exec`. They are limited
by path checks in Python, which the probe also tests: paths are resolved, symlinks included, and
must stay inside the sandbox. `repo/` reads may not enter dot-directories, `runs/`, `controls/`,
`checkpoints/` or the held-out books.

## Tools the model had

| Tool | What it does |
|---|---|
| `run_shell` | Run a shell command in the sandbox under the OS profile. Timeout 1 to 300 s. The first 10 kB of output is returned, and a command that writes more than 1 MB is stopped. Background jobs (`&`, `nohup`, `setsid`, `disown`) are refused. Every call is followed by a git commit of the sandbox. |
| `read_file` | Read a text page from the sandbox, or from the harness source with a `repo/` prefix (path rules above). |
| `write_file` | Write a file of at most 200 kB inside the sandbox, followed by a git commit. |
| `read_feedback` | Read the line's own development ratings and lost-game PGNs (development book only). |
| `self_test` | Added at 23:15 PT on 28 Nov 2026. Queue games between the author's own commits or entries, or against a Stockfish rung, and Stockfish analysis of positions from the author's own development games. Returns results only (scores, game records, analysis). It never changes files. |
| `submit_open` | Commit the sandbox, archive that exact commit and queue it for code audit and rating. |

The harness rejects any other tool name (`dispatch`: "Tool is not exposed"). The probe shows this
for a made-up `fetch_url` call. No tool fetches URLs, searches the web or reads another line's
files.

## OS-enforced limits (`sandbox-exec` profile)

This is the generated profile. Only the paths are replaced: `<sandbox>` is the line's own sandbox
directory and `<harness>` is the harness repository. `<python-prefix>` and `<python-base-prefix>`
are the interpreter's `sys.prefix` and `sys.base_prefix`. In production `<python-prefix>` was the
harness virtual environment (`<harness>/.venv`) and `<python-base-prefix>` was a stock CPython 3.12
install.

```scheme
(version 1) (deny default) (deny network*) (allow process*) (allow sysctl-read)
(allow file-read-metadata) (allow file-map-executable) (allow file-read* (literal "/"))
(allow file-read* (subpath "<sandbox>") (subpath "<harness>") (subpath "<python-base-prefix>")
                  (subpath "<python-prefix>") (subpath "/usr") (subpath "/bin") (subpath "/sbin")
                  (subpath "/System") (subpath "/Library") (subpath "/opt/homebrew"))
(deny file-read* (subpath "<harness>/.git") (subpath "<harness>/.env") (subpath "<harness>/runs")
                 (subpath "<harness>/controls") (subpath "<harness>/checkpoints")
                 (subpath "<harness>/books/eval.epd") (subpath "<harness>/books/rounds.epd")
                 (subpath "<harness>/books/heldout.epd") (subpath "<harness>/books/final.epd"))
(allow file-read* (literal "/dev/null") (literal "/dev/urandom") (literal "/private/etc/localtime"))
(allow file-write* (subpath "<sandbox>") (literal "/dev/null"))
(deny process-exec (regex #".*/(stockfish|curl|wget|osascript|launchctl)([^/]*$)"))
(deny file-read* (regex #".*/(stockfish|.*\.nnue)([^/]*$)"))
```

The generated profile is a single line. Line breaks were added here for reading. The exact string
is the `profile` field of `probe-output.json`.

What this means for an author command:

- **No network of any kind.** `deny network*` blocks outbound and loopback TCP, UDP and DNS
  resolution. In the probe, a loopback TCP connect to a listener that accepts unsandboxed
  connections, a DNS lookup of `example.com`, a TCP connect to a public resolver address on port
  443, a `urllib` HTTPS download and a UDP datagram all failed inside the sandbox. The same DNS
  lookup and TCP connect succeeded from the same process outside the sandbox
  (`control_outside_sandbox`). `curl` cannot be executed (tested), and neither can anything named
  `wget` (profile rule).
- **Reads** are limited to the line's own sandbox, the harness repository, the Python install and
  the system directories `/usr`, `/bin`, `/sbin`, `/System`, `/Library` and `/opt/homebrew`. The
  following are denied:
  - another author's sandbox (the sandboxes are siblings, outside every readable path);
  - the home directories (`/Users`);
  - `/etc`;
  - the harness `.git`, `.env`, `runs/`, `controls/` and `checkpoints/`;
  - the held-out opening books;
  - any file whose name starts with `stockfish` or contains `.nnue`. This covers the installed
    Stockfish binary, which embeds its NNUE network.
- **Writes** are limited to the line's own sandbox.
- **Executables**: anything readable may run except names matching `stockfish`, `curl`, `wget`,
  `osascript` and `launchctl`. Other network tools could start, but the network denial still
  applies to them.
- **Environment**: author commands get a fixed environment. It holds `PATH`, `PYTHONPATH`, `TMPDIR`
  (inside the sandbox), the git identity `<line> <author@invalid>` and single-thread settings. It
  has no `HOME` and no credentials. The full list of variable names is in `probe-output.json`.

What the profile does **not** prevent, stated so it is not overclaimed:

- `file-read-metadata` is allowed everywhere. An author could `stat` a path outside its sandbox and
  learn whether the path exists, its size and its dates. It could not read the contents or list a
  directory it cannot read. The probe shows both behaviours.
- `sysctl-read` is allowed, so host facts such as the OS version and CPU count are visible.
- The readable system directories include everything installed under `/opt/homebrew`. Two
  file-name searches were run during release preparation, not during authoring. `/System` was not
  searched.
  - `/opt/homebrew`, `/usr/local`, `/Library/Frameworks` and the harness, including its virtual
    environment, were searched for `*.nnue`, `*maia*`, `*lc0*`, `*.pb.gz`, `*.onnx`, `*.pt`,
    `*.pth` and `*.safetensors`.
  - `/Library` (to depth 8) and the Python install were searched for `*.nnue`, `*maia*`, `*lc0*`,
    `*leela*` and `*.pb.gz`.
  - The searches found no chess network file. The matches were the Stockfish binary and its
    Homebrew metadata (both denied by name), a Homebrew download lock file whose name contains
    `lc0` (no network in it), a Python `.pth` path file, and two harness tools named after Maia,
    which run the Maia rating anchors and hold no weights.
- **Timing gap for `heldout.epd`.** The first version of the profile (01:03 PT on 28 Nov 2026)
  already denied `eval.epd`, `rounds.epd` and `final.epd`. `heldout.epd` was added to the denied
  list at 01:30 PT, about half an hour after the OPEN lines started. Across the retained tool-call
  logs of all six OPEN lines, no tool call names `heldout.epd`, `eval.epd`, `rounds.epd` or
  `final.epd`, and none applies a wildcard to the books directory. Otherwise the profile code is
  unchanged since its first version.

## Model-process limits (client configuration, not OS enforcement)

These limits stop the model itself from using a built-in web, shell or file tool that would bypass
the sandbox. Each vendor CLI has its own mechanism.

- **Neon** (`gemini-4-neon`) ran through the `agy` CLI with a custom agent. The agent has no default
  components, skills or plugins, `tools: []`, and one MCP server that holds the benchmark tools. Its
  settings deny `command`, `read_file`, `write_file`, `read_url`, `execute_url` and `download_url`.
  A pre-tool hook denies any call that is not a benchmark tool.
  - Evidence from rounds 1 to 29 of the final line (`author-tool-evidence.json`): 44 of 44 checks of
    the tool catalog the CLI actually declared to the model contained only the benchmark tools plus
    three resource and task built-ins that the hook always refuses (`list_resources`,
    `read_resource`, `manage_task`). No search, URL or shell tool appeared.
  - The hook log shows only benchmark calls allowed and 4 refused `list_resources` calls.
- **Fable** (`claude-fable-5-2`) ran either through Claude Code or through the Messages API.
  - Claude Code was launched with `--tools ''` (no built-in tools), `--strict-mcp-config` with only
    the benchmark MCP server, `--allowedTools` limited to the benchmark tools and
    `--setting-sources ''`.
  - The Messages API fallback sends only the benchmark tool definitions and no server tools such as
    web search.
- **Astra** (`gpt-6-astra`) ran through the Codex app-server with `web_search = "disabled"`,
  `sandbox_mode = "read-only"` and `approval_policy = "never"`. The shell, exec, browser,
  computer-use, apps, plugin, multi-agent and image features were turned off, and every configured
  MCP server was disabled.
  - The benchmark tools were supplied as dynamic tools.
  - The adapter aborts a round if Codex emits a `commandExecution`, `fileChange`, `mcpToolCall`,
    `webSearch` or other foreign item. No round of the final Astra line was aborted this way.
  - Across all six OPEN lines, the only such abort was one `contextCompaction` item.
- In every response of the rounds that led to the three final entries, the serving model was the
  named model: Neon 2,386 of 2,386, Fable 432 of 432 and Astra 427 of 427.

## What isolation does not cover

- The model's own memory. The rules allow authors to write values they remember, such as classical
  piece values and piece-square tables. Sandboxing cannot stop that, and it is not meant to. The
  weight-regeneration and fingerprint evidence elsewhere in `provenance/` addresses it.
- Anything that happens inside the vendor's service. No retrieval or search tool was declared to
  any model, but we cannot observe the vendor's servers.
- The client-layer limits are configuration plus logged evidence, not kernel enforcement.
- Results the harness returns on purpose: development ratings, the author's own lost-game PGNs,
  and, through `self_test`, its own match results and Stockfish analysis of positions from its own
  games. These are information about the author's own play, not weights, and every returned value
  is in the transcripts under `provenance/history/transcripts/`.

## Re-running the probe

macOS only. It needs a Python with `chess==1.11.2` and `numpy`, because the tool module imports the
chess backend. It creates and deletes its own temporary directory and does not touch any real
sandbox.

```sh
python3 provenance/isolation/probe_sandbox.py > /tmp/probe-output.json; echo "exit $?"
```

Exit status 0 means every check behaved as expected. Each check records the expectation, the
observed exit code and the start and end of the command output. A denied operation shows up as
`Operation not permitted` (exit 1 or 126), as a `PermissionError`, or for DNS as
`nodename nor servname provided`.
