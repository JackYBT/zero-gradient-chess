# Lichess bot

This directory runs the project's strongest PURE NET entry, `neon-open-0029-1d9517f37693`, as a
Lichess BOT. It uses the official [lichess-bot](https://github.com/lichess-bot-devs/lichess-bot)
bridge and runs on one [Modal](https://modal.com) CPU container. Nothing runs on your own machine
except the Modal client.

| File | What it is |
|---|---|
| `engine/` | Vendored copy of the entry's build inputs: `engine.cpp`, `purenet_v21.hpp`, `weights.npz` (2,876,052 hand-set parameters), `engine.json`. They are byte-identical to the submitted archive, and `SHA256SUMS` is checked before every build. The full entry, with its strategy notes and weight generator, is under `authors/neon/`. |
| `build_engine.sh` | Builds the engine with the entry's own command, `g++ -O3 -march=native -std=c++17 -pthread`, copies the weights next to it and checks the UCI handshake. `-march=native` ties the binary to one CPU, so the build runs inside the container at start-up. |
| `config.yml` | lichess-bot settings: 8 threads, 256 MiB hash, no pondering (the engine does not implement it), no opening book, no online books or tablebases, one game at a time, standard chess from bullet to classical (base 1 to 30 minutes, increment up to 20 seconds). It contains no token. |
| `modal_bot.py` | Modal app `hwchess-release-lichess`. It installs lichess-bot (pinned to commit `a31b965`), builds the engine and runs lichess-bot for a fixed number of hours. The token is read from a local file at start. The file also defines the test app `hwchess-release-lichess-e2e`. |
| `e2e_test.py` | End-to-end test that runs inside the container. It needs no Lichess account (see [Test evidence](#test-evidence)). |
| `e2e_modal.py` | Local controller for the test. It always stops its app, waits until no container is left and prints the cost. |

## Account and token

The bot plays as whichever Lichess account owns the token. Nothing in this directory names the
account. The account must be a BOT account: an account that has never played a game, upgraded with
`POST /api/bot/account/upgrade`. **The upgrade cannot be undone.** After it, the account can only
play challenge games through the Bot API. lichess-bot's `python3 lichess-bot.py -u` does the same
upgrade. These rules were checked against the lichess-bot wiki and the Lichess API specification
(`botAccountUpgrade` and the Bot tag in `lichess-org/api`).

The token needs only the `bot:play` scope ("Play games with the bot API"). Create one at
<https://lichess.org/account/oauth/token/create?scopes[]=bot:play&description=lichess-bot>.
Keep it in a file that only you can read:

```sh
printf 'Lichess token: '; read -rs T; echo
(umask 077; printf '%s\n' "$T" > path/to/token); unset T
export LICHESS_BOT_TOKEN_FILE=path/to/token
```

`modal_bot.py` reads the file when a run starts. It hands the token to the container as an
ephemeral Modal Secret (`modal.Secret.from_dict`), which exists only for that run. The token is
never stored in Modal, the image, a log or a command line. **To swap the token,** create the new one, overwrite the
file and revoke the old one at <https://lichess.org/account/oauth/token>. The next run uses the
new token.

## Run the bot

From this directory, with the Modal client installed (`pip install modal`, then `modal setup`):

```sh
modal run --detach modal_bot.py --hours 4
```

The command reads the token file named by `LICHESS_BOT_TOKEN_FILE`, builds the image (cached after the first run) and starts one
container with 8 cores and 2 GiB of memory. In that container it builds the engine and connects lichess-bot to Lichess.
It then prints the stop command with the app id. `--detach` keeps the bot running after you
close the terminal. While it runs, anyone can challenge the bot on Lichess. To let it challenge
other bots when it is idle, set `matchmaking: allow_matchmaking: true` in `config.yml`.

When the `--hours` window ends, lichess-bot finishes the game it is playing and exits. The window
can be at most 23 hours, Modal's 24-hour function limit minus margin. The container's timeout is
set to the window plus one hour for the last game, plus 10 minutes for start-up.

**Stop it early:**

```sh
modal app list                      # the running app is named hwchess-release-lichess
modal app stop <app-id> --yes       # the id printed at start, e.g. ap-...
modal container list                # should show no container for that app
```

Stopping kills the container at once, so a game in progress is lost on time.

**First session:** while the bot is running, challenge it yourself from another Lichess account
to a casual game (for example 3+2). Check that it accepts, moves, chats and finishes the game.

## Cost

The container is billed for the whole time it runs, whether or not a game is in progress. At
Modal's published CPU rates (0.0000131 USD per physical core-second, 0.00000222 USD per
GiB-second; checked 2026-11-29):

| | per hour | per 24 h |
|---|---|---|
| 8 cores | 0.377 USD | 9.05 USD |
| 2 GiB memory | 0.016 USD | 0.38 USD |
| **total** | **about 0.39 USD** | **about 9.4 USD** |

The first image build and the engine compile at each start add a few cents at most. Modal bills whichever is
higher, the reservation or the actual use, so these figures are the expected bill, not a floor.

## Test evidence

The test needs no Lichess account:

```sh
python e2e_modal.py --out results/e2e --bridge-games 2 --sf-elo 2900
```

It runs on one 16-core Modal container (8 engine threads per side) and does four things:

1. **lichess-bot's own test suite** (`test_bot/test_bot.py`, unchanged) against its mock lichess.org.
2. **Config check:** lichess-bot loads and validates this `config.yml` and starts the engine
   through its engine wrapper. These are the same two steps it runs before it connects to Lichess.
3. **Bridge games:** lichess-bot plays full games with this `config.yml` and the engine against a
   mock lichess.org. The mock extends lichess-bot's own test mock (`test_bot/lichess.py`). Its
   referee plays Stockfish 19 (`UCI_LimitStrength`, `UCI_Elo` 2900, 8 threads) as the opponent,
   keeps both clocks the way Lichess does (each clock starts after that side's first move) and
   streams the game state. The bot uses its real event stream, game stream, clock handling, engine
   and move upload. It plays one game as white and one as black.
4. **UCI match:** the engine against the same Stockfish through UCI alone, at 10+0.1, the time
   control the entry was built for. Three openings, each played with both colours.

Results on 2026-11-29:

Measured in three Modal runs of this code, each on one 16-core container with AVX2
(Stockfish 19, `UCI_Elo` 2900, 8 threads, 16 MiB hash):

| Check | Result |
|---|---|
| lichess-bot test suite | 7 passed |
| Config check | Config validated. The engine answered as `PureNetV21` with options `Hash` and `Threads`; `Threads` was set to 8 |
| Token path | An ephemeral secret attached with `with_options(secrets=...)`, the same way the token is attached, was visible inside the container |
| Bridge game, bot white, 60+1 | 0-1, Stockfish mated in 150 plies. The bot had 14.9 s left |
| Bridge game, bot black, 60+1 | 1-0, Stockfish mated in 277 plies. The bot had 21.7 s left |
| UCI match, 10+0.1, 6 games | +1 =4 -1 (3.0/6): Italian 1/2 as white and 1/2 (stalemate) as black; Queen's Gambit Declined 1-0 by mate as white and 1/2 as black; Sicilian 1/2 as white and 0-1 by mate as black |

In the bridge games every bot move went through lichess-bot. The game logs contain no errors. The
first move took 10.0 to 10.6 s, because lichess-bot gives every first move a fixed 10 s (Lichess
allows 30 s). After that the bot averaged 1.3 to 1.7 s per move. lichess-bot's own PGN carries the
engine's evaluations, at depths of about 18 to 25. In the UCI match the engine searched to a median
depth of 15 to 19 per game, spent at most 1.13 s on a move and never lost on time.

Eight games are a functional test, not a strength measurement. The entry's 200-game 8-thread rating
run against Stockfish levels is the strength evidence.

What the test does not cover: the real network path to lichess.org, meaning the token,
the account's BOT status, challenge handling and real latency. That path is lichess-bot's
unchanged code, but it is first exercised in the first-session check above.
