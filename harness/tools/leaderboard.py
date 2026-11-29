"""Write the live leaderboard page: Elo and 95 percent interval per model per round.

Usage:
  python -m tools.leaderboard --rounds rounds.jsonl --references references.json \\
      --head-to-head head-to-head.json --out leaderboard.html [--watch 60]

`--head-to-head` names the results file of `tools.head_to_head`; it fills the raw play table.
`rounds.jsonl` is written by `hwchess.adaptive.record_round`. `references.json` maps a
display name to {"elo", "low", "high", "games"} for the reference lines (controls), with
optional "track" ("FIXED" or "OPEN") and "group" ("B" or "A" on FIXED, "1" or "multi" on OPEN)
saying which chart the line belongs to; the default is the FIXED search chart.
With --watch the page is rewritten every that many seconds.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import time

from hwchess.adaptive import read_rounds

PAGE_REFRESH_SECONDS = 120
# Fixed colour slot per model, so a model keeps its colour whichever models are present.
MODEL_SLOTS = {"astra": 1, "fable": 2, "neon": 3}
MODEL_NAMES = {"astra": "GPT-6 Astra", "fable": "Claude Fable 5.2", "neon": "Gemini 4 Neon"}
STOPPED_AUTHORS: dict[str, str] = {}  # model -> label such as "stopped 11-28"; Fable resumed
# Published ratings of each model choosing its own moves ("raw play"). The first source is the bar to beat.
RAW_SOURCES = [
    {"key": "chessbench", "name": "LLM Chess Bench", "url": "https://chessbenchllm.onrender.com/",
     "scale": "Lichess classical scale"},
    {"key": "dubesor", "name": "Dubesor", "url": "https://dubesor.de/chess/chess-leaderboard",
     "scale": "relative to its own pool"},
]
RAW_PLAY = {
    "neon": {"chessbench": {"elo": 2167, "low": 1845, "high": 2489}, "dubesor": {"elo": 2094}},
    "astra": {"chessbench": {"elo": 2098, "low": 1870, "high": 2325}, "dubesor": {"elo": 1702}},
    "fable": {"chessbench": {"elo": 1835, "low": 1613, "high": 2057}, "dubesor": {"elo": 1713}},
}


def _finite(value: object) -> float | None:
    return float(value) if isinstance(value, (int, float)) and math.isfinite(value) else None


def _latest_per_player(head_to_head: dict) -> list[dict]:
    """The most recently updated row of each player and raw effort (older code stored rows under other keys)."""
    latest: dict[tuple, dict] = {}
    for row in head_to_head.values():
        if isinstance(row, dict):
            key = (row.get("player_id", ""), row.get("raw_effort", "high"))
            if key not in latest or row.get("updated", "") >= latest[key].get("updated", ""):
                latest[key] = row
    return list(latest.values())


def _entry_name(player_id: str) -> str:
    """The submission name inside an OPEN player id, for example neon-open-0001-fe54852bef06."""
    return player_id.split(":")[1] if player_id.startswith("open:") else player_id


PURE_NET, ANY_BUT_TRAINING = "pure", "any"
ANY_STATUS = "any-but-training"  # exclusion status that moves an OPEN entry onto the ANY-BUT-TRAINING list


def _open_list(track: str, player_id: str, confirmations: dict[str, dict] | None,
               exclusions: dict[str, dict] | None) -> str:
    """The OPEN list an entry is shown on: "pure" once the designer confirmed in writing that its evaluation
    is only a hand-set net over raw board inputs, "any" once it is audited for the any-but-training list
    (hand-coded features allowed, nothing trained, fitted or copied), "" while it waits for its audit."""
    if track != "OPEN":
        return ""
    entry = _entry_name(player_id)
    if (confirmations or {}).get(entry, {}).get("neural") is True:
        return PURE_NET
    excluded = _exclusion({"player_id": player_id}, exclusions or {})
    return ANY_BUT_TRAINING if excluded and excluded.get("status") == ANY_STATUS else ""


def _confirmed(track: str, player_id: str, confirmations: dict[str, dict] | None,
               exclusions: dict[str, dict] | None = None) -> bool:
    """FIXED nets are hand-set by construction. An OPEN entry counts only once its audit put it on a list."""
    return track != "OPEN" or bool(_open_list(track, player_id, confirmations, exclusions))


def _author_reference(name: str) -> bool:
    """Trained nets are reference controls only and never appear on the author leaderboard."""
    return not name.lower().startswith("trained")


def _scale(row: dict) -> str:
    """ "clock" for ratings against clocked Stockfish, "nodes" for the older node-limited scale."""
    default = "clock" if row.get("track", "FIXED") == "OPEN" or row.get("clock_seconds") else "nodes"
    return "clock" if str(row.get("scale", default)).startswith("clock") else "nodes"


def _exclusion(row: dict, exclusions: dict[str, dict]) -> dict | None:
    """The exclusion entry whose key occurs in the row's output folder or player id, if any."""
    for key, entry in exclusions.items():
        if key and (key in row.get("out_dir", "") or key in row.get("player_id", "")):
            return entry
    return None


def page_data(rounds: list[dict], references: dict[str, dict], head_to_head: dict[str, dict] | None = None,
              exclusions: dict[str, dict] | None = None, anchored: dict | None = None,
              confirmations: dict[str, dict] | None = None) -> dict:
    """Chart data with non-finite numbers replaced by null (JSON has no infinity).

    `exclusions` maps a substring of a row's output folder or player id to {"status", "reason"}.
    Status "invalid" drops the row. Status "non-qualifying" keeps it in the tables, marked,
    and out of the charts, the best-so-far tiles and the raw-play comparison.
    """
    latest: dict[tuple, dict] = {}
    notes: dict[int, str] = {}
    kept = []
    for row in rounds:
        entry = _exclusion(row, exclusions or {})
        if entry and entry.get("status") == "invalid":
            continue
        if entry and entry.get("status") == ANY_STATUS:
            entry = None  # qualifies, on the any-but-training list
        row = {**row, "qualifying": not entry, "exclusion_reason": entry.get("reason", "") if entry else ""}
        kept.append(row)
    for row in kept:  # a later record of the same round replaces the earlier one
        latest[(row["model"], row.get("track", "FIXED"), row["arm"], row.get("threads", 1), row["round"],
                row["book"], _scale(row))] = row
    points = [
        {
            "model": row["model"], "arm": row["arm"], "round": row["round"], "book": row["book"],
            "player_id": row.get("player_id", ""),
            "elo": _finite(row["elo"]), "low": _finite(row["low"]), "high": _finite(row["high"]),
            "games": row["games"], "wins": row["wins"], "draws": row["draws"], "losses": row["losses"],
            "time": row.get("time", ""), "track": row.get("track", "FIXED"),
            "parameters": row.get("parameters"), "search": row.get("search", ""),
            "depth": _finite(row.get("depth")), "threads": row.get("threads", 1),
            "one_sided": bool(row.get("one_sided", False)),
            "scale": _scale(row),
            "qualifying": row["qualifying"], "exclusion_reason": row["exclusion_reason"],
            "confirmed": _confirmed(row.get("track", "FIXED"), row.get("player_id", ""), confirmations, exclusions),
            "list": _open_list(row.get("track", "FIXED"), row.get("player_id", ""), confirmations, exclusions),
            "claim_note": (confirmations or {}).get(_entry_name(row.get("player_id", "")), {}).get("claim_note", "")
            or (_exclusion(row, exclusions or {}) or {}).get("claim_note", ""),
        }
        for row in sorted(latest.values(), key=lambda row: (row["model"], row["arm"], row["round"]))
    ]
    lines = [
        {"name": name, "elo": _finite(entry.get("elo")), "low": _finite(entry.get("low")),
         "high": _finite(entry.get("high")), "games": entry.get("games"),
         "track": entry.get("track", "FIXED"),
         "group": entry.get("group", "A" if str(entry.get("player_id", "")).endswith(":A") else "B")}
        for name, entry in references.items()
        if isinstance(entry, dict) and _author_reference(name)
    ]
    return {
        "points": points,
        "references": [line for line in lines if line["elo"] is not None],
        "anchored": {name: {key: _finite(value.get(key)) for key in ("elo", "low", "high")}
                     for name, value in ((anchored or {}).get("ratings") or {}).items()},
        "raw": RAW_PLAY,
        "raw_sources": RAW_SOURCES,
        "head_to_head": [
            {**{key: row.get(key) for key in ("model", "track", "round", "status", "games", "planned_games", "wins",
                                              "draws", "losses", "score", "raw_forfeits")},
             "raw_effort": row.get("raw_effort", "high"),
             "entry": _entry_name(row.get("player_id", "")),
             "confirmed": _confirmed(row.get("track", "FIXED"), row.get("player_id", ""), confirmations, exclusions),
             "list": _open_list(row.get("track", "FIXED"), row.get("player_id", ""), confirmations, exclusions)}
            for row in _latest_per_player(head_to_head or {})
        ],
        "slots": MODEL_SLOTS,
        "names": {model: name + (f" ({STOPPED_AUTHORS[model]})" if model in STOPPED_AUTHORS else "")
                  for model, name in MODEL_NAMES.items()},
        "updated": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()),
    }


def render(data: dict) -> str:
    payload = json.dumps(data).replace("</", "<\\/")
    return _TEMPLATE.replace("__REFRESH__", str(PAGE_REFRESH_SECONDS)).replace("__DATA__", payload)


def _read_json(path: str) -> dict:
    if not path or not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
    return json.loads(text) if text.strip() else {}


def _verdict_outcome(verdict: dict) -> str:
    """PASS (pure net), ANY-BUT-TRAINING or FAIL. Two-list verdicts carry {"lists": {"PURE NET": {"verdict"},
    "ANY-BUT-TRAINING": {"verdict"}}} and a top-level "list" naming the list the entry passed."""
    def norm(value: object) -> str:
        return str(value or "").upper().replace("_", "-").strip()
    lists = {norm(name): norm((result or {}).get("verdict")) for name, result in (verdict.get("lists") or {}).items()
             if isinstance(result, dict)}
    if lists:
        if lists.get("PURE NET") == "PASS":
            return "PASS"
        return "ANY-BUT-TRAINING" if lists.get("ANY-BUT-TRAINING") == "PASS" else "FAIL"
    outcome = norm(verdict.get("verdict"))
    if outcome == "PASS" and norm(verdict.get("list")) == "ANY-BUT-TRAINING":
        return "ANY-BUT-TRAINING"
    return outcome


STRATEGY_CHARACTERS = 900


def strategies(folder: str) -> dict[str, str]:
    """Each author's own short STRATEGY.md from FOLDER/<model>/, as plain text: headings, local paths and
    markdown emphasis are dropped, and the text is cut at STRATEGY_CHARACTERS."""
    notes: dict[str, str] = {}
    for model in MODEL_NAMES:
        path = os.path.join(folder, model, "STRATEGY.md") if folder else ""
        if not path or not os.path.isfile(path):
            continue
        with open(path, encoding="utf-8") as handle:
            lines = [line.strip() for line in handle]
        kept = [line.lstrip("-* ").replace("**", "").replace("`", "") for line in lines
                if line and not line.startswith("#") and "/Users/" not in line and "/private/" not in line]
        text = " ".join(kept)
        notes[model] = text if len(text) <= STRATEGY_CHARACTERS else text[:STRATEGY_CHARACTERS].rsplit(" ", 1)[0] + " ..."
    return notes


def design_verdicts(folder: str) -> tuple[dict[str, dict], dict[str, dict]]:
    """Confirmations and exclusions from the designer's written verdict files, one JSON per OPEN entry."""
    confirmations: dict[str, dict] = {}
    exclusions: dict[str, dict] = {}
    for name in sorted(os.listdir(folder)) if folder and os.path.isdir(folder) else []:
        if not name.endswith(".json"):
            continue
        verdict = _read_json(os.path.join(folder, name))
        entry, outcome = name[:-5], _verdict_outcome(verdict)
        if outcome == "PASS":
            confirmations[entry] = {"neural": True, "note": verdict.get("reason", "")}
        elif outcome in ("ANY-BUT-TRAINING", "PASS-ANY"):  # hand-coded features, but nothing trained or copied
            exclusions[entry] = {"status": ANY_STATUS, "reason": verdict.get("reason", "")}
        elif outcome == "FAIL":
            exclusions[entry] = {"status": "non-qualifying",
                                 "reason": f"design check: {verdict.get('reason', 'not a hand-set neural net')}"}
    return confirmations, exclusions


def write_page(rounds_path: str, references_path: str, out_path: str, head_to_head_path: str = "",
               exclusions_path: str = "", anchored_path: str = "", confirmations_path: str = "",
               verdicts_dir: str = "", strategies_dir: str = "") -> None:
    confirmed, failed = design_verdicts(verdicts_dir)
    for entry, extra in _read_json(confirmations_path).items():  # written confirmations and claim wording
        confirmed[entry] = {**confirmed.get(entry, {}), **extra}
    exclusions = {**failed, **_read_json(exclusions_path)}
    data = page_data(read_rounds(rounds_path), _read_json(references_path), _read_json(head_to_head_path),
                     exclusions, _read_json(anchored_path), confirmed)
    data["strategies"] = strategies(strategies_dir)
    html = render(data)
    temporary = out_path + ".tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        handle.write(html)
    os.replace(temporary, out_path)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--rounds", required=True)
    parser.add_argument("--references", default="")
    parser.add_argument("--head-to-head", default="", help="results file written by tools.head_to_head")
    parser.add_argument("--exclusions", default="", help="JSON of rows to drop or mark as not qualifying")
    parser.add_argument("--anchored", default="", help="Maia-anchored ratings by player id (fit output)")
    parser.add_argument("--verdicts", default="", help="folder of designer verdict JSON files (PASS or FAIL)")
    parser.add_argument("--strategies", default="", help="folder with one <model>/STRATEGY.md per OPEN author")
    parser.add_argument("--confirmations", default="",
                        help="OPEN entries the designer confirmed as hand-set neural nets: {entry: {neural, by, note}}")
    parser.add_argument("--out", required=True)
    parser.add_argument("--watch", type=int, default=0, help="rewrite the page every N seconds")
    args = parser.parse_args()
    while True:
        write_page(args.rounds, args.references, args.out, args.head_to_head, args.exclusions, args.anchored,
                   args.confirmations, args.verdicts, args.strategies)
        if not args.watch:
            break
        time.sleep(args.watch)


_TEMPLATE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Handwritten chess nets: live leaderboard</title>
<!-- html-contract: v1 -->
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="__REFRESH__">
<style>
.viz-root {
  color-scheme: light;
  --surface-1: #fcfcfb; --text-primary: #0b0b0b; --text-secondary: #52514e; --text-muted: #898781;
  --grid: #e1e0d9; --axis: #c3c2b7; --border: rgba(11,11,11,0.10);
  --series-1: #2a78d6; --series-2: #eb6834; --series-3: #1baf7a; --series-other: #898781;
}
@media (prefers-color-scheme: dark) {
  .viz-root {
    color-scheme: dark;
    --surface-1: #1a1a19; --text-primary: #f0efec; --text-secondary: #c3c2b7; --text-muted: #898781;
    --grid: #2c2c2a; --axis: #383835; --border: rgba(255,255,255,0.10);
    --series-1: #3987e5; --series-2: #d95926; --series-3: #199e70; --series-other: #898781;
  }
}
html, body { margin: 0; }
body { background: var(--surface-1); }
.viz-root { background: var(--surface-1); color: var(--text-primary);
  font-family: system-ui, -apple-system, "Segoe UI", sans-serif; max-width: 1040px; margin: 0 auto;
  padding: 28px 20px 48px; line-height: 1.45; }
h1 { font-size: 22px; margin: 0 0 4px; font-weight: 650; }
.sub { color: var(--text-secondary); font-size: 14px; margin: 0 0 20px; max-width: 70ch; }
.hero { display: flex; flex-wrap: wrap; gap: 28px; margin: 0 0 22px; }
.hero div { min-width: 150px; }
.hero .value { font-size: 34px; font-weight: 650; }
.hero .label { color: var(--text-secondary); font-size: 13px; }
.controls { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin: 0 0 10px; font-size: 13px;
  color: var(--text-secondary); }
.controls button { font: inherit; color: var(--text-primary); background: transparent;
  border: 1px solid var(--border); border-radius: 6px; padding: 5px 11px; cursor: pointer; }
.controls button[aria-pressed="true"] { background: var(--text-primary); color: var(--surface-1); }
.legend { display: flex; flex-wrap: wrap; gap: 16px; font-size: 13px; color: var(--text-secondary); margin: 0 0 6px; }
.legend span.key { display: inline-block; width: 18px; height: 0; border-top: 2px solid; vertical-align: middle;
  margin-right: 6px; }
.legend span.dash { border-top-style: dashed; border-color: var(--text-muted); }
.chart-wrap { position: relative; overflow-x: auto; }
svg { display: block; width: 100%; height: auto; min-width: 620px; }
svg text { font-family: inherit; fill: var(--text-secondary); font-size: 12px; }
svg .tick { fill: var(--text-muted); font-variant-numeric: tabular-nums; }
svg .direct { fill: var(--text-primary); font-size: 12.5px; font-weight: 600; }
.tooltip { position: absolute; pointer-events: none; background: var(--surface-1); border: 1px solid var(--border);
  border-radius: 8px; padding: 8px 10px; font-size: 12.5px; box-shadow: 0 4px 16px rgba(0,0,0,0.12);
  min-width: 170px; display: none; z-index: 2; }
.tooltip .strong { font-weight: 650; font-size: 15px; color: var(--text-primary); }
.tooltip .row { color: var(--text-secondary); }
.empty { color: var(--text-secondary); font-size: 14px; padding: 40px 0; }
.table-wrap { overflow-x: auto; margin-top: 22px; }
table { border-collapse: collapse; width: 100%; font-size: 13.5px; }
th, td { text-align: left; padding: 7px 10px; border-bottom: 1px solid var(--grid); white-space: nowrap; }
th { color: var(--text-secondary); font-weight: 600; }
td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; }
.board td:nth-child(9) { white-space: normal; min-width: 110px; max-width: 300px; }
.board td:nth-child(3) { white-space: normal; max-width: 260px; }
#raw-table th, #raw-table td { white-space: normal; }
#h2h-table td:last-child { white-space: normal; min-width: 240px; }
#raw-table td:first-child { white-space: nowrap; }
#strategy-table td:last-child { white-space: normal; line-height: 1.45; }
a { color: inherit; text-decoration: underline; text-underline-offset: 2px; }
.note { color: var(--text-secondary); font-size: 13px; margin-top: 18px; max-width: 78ch; }
h2 { font-size: 15px; margin: 26px 0 6px; }
h2.board-title { font-size: 18px; margin: 34px 0 4px; padding-top: 18px; border-top: 1px solid var(--grid); }
.viz-root { position: relative; }
</style>
</head>
<body>
<div class="viz-root">
  <h1>Handwritten chess nets: Elo by round</h1>
  <p class="sub">Three models each hand-write a chess player. There is no training of any kind: no gradients,
  no optimizer, no automated search or fitting of weights. After each submission the entry plays at least
  100 games against calibrated opponents.</p>
  <div class="hero" id="hero"></div>

  <h2 class="board-title">The bar: each model's own raw play</h2>
  <p class="sub">"Raw play" is the model choosing every move itself, with no engine. Each handwritten entry
  has to beat the raw play of the model that wrote it: on the rating scale, and in a direct match of
  seat-swapped games.</p>
  <div class="table-wrap"><table id="raw-table"></table></div>
  <p class="note" id="raw-note"></p>

  <h2 class="board-title">Each model's approach, in its own words</h2>
  <p class="sub">Each model picks its own method for the OPEN lists and writes a short note on what it chose and why.</p>
  <div class="table-wrap"><table id="strategy-table"></table></div>

  <h2 class="board-title">Direct matches against raw play</h2>
  <p class="sub">Each entry plays the model that wrote it: 20 seat-swapped games from the development openings,
  extended to 40 when the result is close. The entry plays at 10 seconds plus 0.1 seconds per move on one CPU; a fixed-track
  net is not timed, because its search is shared harness code. The raw model gets the position and move history,
  thinks as long as it likes, and loses the game on a second illegal move.</p>
  <div class="table-wrap"><table id="h2h-table"></table></div>

  <h2 class="board-title">FIXED: handwritten weights only</h2>
  <p class="sub">The model writes every weight through a weight-editing tool and nothing else. Every net plays
  through the same fixed code: a depth-2 search ("Search") or a one-step move choice ("No search").</p>
  <div class="controls" id="fixed-controls"></div>
  <div class="legend" id="fixed-legend"></div>
  <div class="chart-wrap" id="fixed-chart"></div>
  <div class="table-wrap"><table id="fixed-table" class="board"></table></div>

  <h2 class="board-title">OPEN: the model writes its own engine</h2>
  <p class="sub">Any search and any size, with every number chosen by the model: nothing is trained, fitted or
  automatically tuned, nothing is copied, and no other engine is called during play. Entries sit on one of two
  lists. "Pure net": the evaluation is only a hand-set neural net over the raw board. "Any but training":
  hand-coded chess features and classical evaluation terms are allowed too. An independent audit puts each entry
  on its list before its result is shown. Games run at 10 seconds plus 0.1 seconds per move. Each entry is rated
  twice: on one CPU, and on up to 8 CPUs against Stockfish using the same number of threads.</p>
  <div class="controls" id="open-controls"></div>
  <div class="legend" id="open-legend"></div>
  <div class="chart-wrap" id="open-chart"></div>
  <div class="table-wrap"><table id="open-table" class="board"></table></div>

  <div class="tooltip" id="tooltip"></div>
  <p class="note">Every rating above 1816, the stronger Maia anchor, is extrapolated: it rests on chains of games
  between Stockfish levels, not on a direct anchor. Full-strength Stockfish games are being added as a check.
  Charts and the "Maia-anchored scale" column use the Lichess-anchored scale: the public Maia bots are fixed
  at maia-1100 = 1628 and maia-1900 = 1816, as on the LLM Chess Bench, and Stockfish levels are tied to them by
  direct games. The "Elo" column is the rating against Stockfish's UCI_Elo labels, the opponents of each round.
  Opponents are Stockfish at fixed Elo levels, playing at 10 seconds plus 0.1 seconds per move. Rows marked "older scale" were rated against Stockfish limited
  to 10,000 positions per move, which measured about 50 Elo weaker at the same label, so they read too high and are
  left out of the charts. Bars are 95 percent intervals from resampling
  seat-swapped opening pairs. Each round is at least 100 games on openings kept for development; a hollow
  marker is a final confirmation on reserved openings that no model has seen. A value marked "bound" comes
  from a round where every game was lost or every game was won.</p>
  <p class="note" id="updated"></p>
</div>
<script>
const DATA = __DATA__;
const SVG = "http://www.w3.org/2000/svg";
const BOARDS = {
  fixed: {track: "FIXED", groups: [["B", "Search"], ["A", "No search"]], key: p => p.arm, state: "B",
          label: "Arm"},
  open: {track: "OPEN", groups: [["pure-1", "Pure net, 1 CPU"], ["pure-multi", "Pure net, up to 8 CPUs"],
                                 ["any-1", "Any but training, 1 CPU"], ["any-multi", "Any but training, up to 8 CPUs"]],
         key: p => `${p.list || "pure"}-${p.threads > 1 ? "multi" : "1"}`, state: "pure-1", label: "List"},
};

function el(name, attrs, text) {
  const node = document.createElementNS(SVG, name);
  for (const key in attrs) node.setAttribute(key, attrs[key]);
  if (text !== undefined) node.textContent = text;
  return node;
}
function html(name, text, className) {
  const node = document.createElement(name);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}
function color(model) {
  const slot = DATA.slots[model];
  return slot ? `var(--series-${slot})` : "var(--series-other)";
}
function modelName(model) { return DATA.names[model] || model; }
function fmt(value) { return value === null ? "off scale" : Math.round(value).toString(); }
function interval(p) {
  if (p.low === null && p.high === null) return p.one_sided ? "bound" : "no bound";
  return `${p.low === null ? "below scale" : Math.round(p.low)} to ${p.high === null ? "above scale" : Math.round(p.high)}`;
}
function niceStep(span) {
  for (const step of [50, 100, 200, 250, 500, 1000]) if (span / step <= 8) return step;
  return 2000;
}
function boardPoints(board, group, everyScale) {
  return DATA.points.filter(p => (p.track === "OPEN") === (board.track === "OPEN")
    && (group === undefined || board.key(p) === group) && (everyScale || (p.scale === "clock" && p.qualifying)));
}
function boardReferences(board, group) {
  return DATA.references.filter(r => r.track === board.track && String(r.group) === group);
}

function drawHero() {
  const hero = document.getElementById("hero");
  hero.replaceChildren();
  const tiles = [["fixed", ["B"], "FIXED, search"], ["open", ["pure-1", "pure-multi"], "OPEN, pure net"],
                 ["open", ["any-1", "any-multi"], "OPEN, any but training"], ["fixed", ["A"], "FIXED, no search"]];
  for (const [name, groups, label] of tiles) {
    const top = groups.flatMap(group => boardPoints(BOARDS[name], group)).filter(p => !hasConfirmation(p))
      .map(onScale).filter(p => p && !p.one_sided)
      .sort((a, b) => b.elo - a.elo)[0];
    if (!top) continue;
    const box = html("div");
    box.append(html("div", fmt(top.elo), "value"));
    const cpus = top.track === "OPEN" ? (top.threads > 1 ? ", up to 8 CPUs" : ", 1 CPU") : "";
    const held = top.book === "final" ? ", confirmed on 400 games from reserved openings" : "";
    box.append(html("div", `Best so far, ${label}: ${modelName(top.model)}, round ${top.round}${cpus} (${interval(top)}), Maia-anchored scale, extrapolated above 1816${held}`, "label"));
    hero.append(box);
  }
  const total = DATA.points.reduce((sum, p) => sum + p.games, 0) + DATA.head_to_head.reduce((sum, h) => sum + h.games, 0);
  const box = html("div");
  box.append(html("div", total.toLocaleString("en-US"), "value"));
  box.append(html("div", "Games played in rated rounds and direct matches", "label"));
  hero.append(box);
}

function signed(value) { return (value > 0 ? "+" : value < 0 ? "\u2212" : "") + Math.abs(Math.round(value)); }
function rawBar(model) { return (DATA.raw[model] || {})[DATA.raw_sources[0].key] || null; }
function anchoredOf(p) {
  const value = DATA.anchored[p.book === "final" ? `${p.player_id}#final` : p.player_id];  // confirmations fit apart
  return value && value.elo !== null && p.confirmed ? value : null;
}
function onScale(p) {  // the point as drawn: its Lichess-anchored rating and interval
  const value = anchoredOf(p);
  return value ? {...p, elo: value.elo, low: value.low, high: value.high, label_elo: p.elo} : null;
}
const HELD = "held until the audit puts the entry on a list";
function hasConfirmation(p) {  // a development rating gives way to the same entry's confirmation once it exists
  return p.book !== "final" && DATA.points.some(q => q.player_id === p.player_id && q.book === "final" && anchoredOf(q));
}
const LIST_NAMES = {pure: "OPEN, pure net", any: "OPEN, any but training", "": "OPEN, awaiting audit"};
function listName(p) {
  const cpus = p.threads === undefined ? "" : (p.threads > 1 ? ", up to 8 CPUs" : ", 1 CPU");
  return p.track === "OPEN" ? LIST_NAMES[p.list || ""] + cpus : (p.arm === "A" ? "FIXED, no search" : "FIXED, search");
}
function gapToRaw(p) {
  const bar = rawBar(p.model), value = anchoredOf(p);
  return bar && value ? signed(value.elo - bar.elo) : "";
}
function bestEntry(model, any) {  // pure-net entries include FIXED nets; "any" is the any-but-training list
  return DATA.points.filter(p => p.model === model && p.qualifying && p.scale === "clock" && anchoredOf(p)
    && !hasConfirmation(p) && (any ? p.list === "any" : p.list !== "any"))
    .sort((a, b) => anchoredOf(b).elo - anchoredOf(a).elo)[0] || null;
}
function entryLabel(p) {
  const list = listName(p);
  const value = anchoredOf(p);
  return `${Math.round(value.elo)} (${Math.round(value.low)} to ${Math.round(value.high)}), ${list}, round ${p.round}`
    + (p.book === "final" ? ", confirmed on 400 games from reserved openings" : "")
    + (p.claim_note ? `. ${p.claim_note}` : "");
}
function matchLabel(h) {
  const percent = h.score == null ? "" : `, ${Math.round(h.score * 100)}%`;
  const progress = h.status === "complete" ? `${h.games} games` : `${h.games} of ${h.planned_games} games so far`;
  return `${h.wins}-${h.draws}-${h.losses}${percent} (${listName(h)}, ${h.track === "OPEN" ? h.entry : `round ${h.round}`}, ${progress})`;
}
function drawRaw() {
  const table = document.getElementById("raw-table");
  table.replaceChildren();
  const head = html("tr");
  const titles = [["Model", 0]].concat(DATA.raw_sources.map(source => [`Raw play, ${source.name}`, 1]),
    [["Best pure-net entry, Maia-anchored scale", 0], ["Gap to raw play", 1],
     ["Best any-but-training entry, Maia-anchored scale", 0], ["Gap to raw play", 1], ["Direct match (entry's W-D-L)", 0]]);
  for (const [text, numeric] of titles) head.append(html("th", text, numeric ? "num" : ""));
  table.append(head);
  const models = Object.keys(DATA.raw).sort((a, b) => (DATA.slots[a] || 9) - (DATA.slots[b] || 9));
  for (const model of models) {
    const row = html("tr");
    row.append(html("td", modelName(model)));
    for (const source of DATA.raw_sources) {
      const rating = DATA.raw[model][source.key];
      const range = rating && rating.low != null ? ` (${rating.low} to ${rating.high})` : "";
      row.append(html("td", rating ? `${rating.elo}${range}` : "", "num"));
    }
    const matches = DATA.head_to_head.filter(h => h.model === model && h.confirmed && h.games);
    for (const any of [false, true]) {
      const best = bestEntry(model, any);
      row.append(html("td", best ? entryLabel(best) : (any ? "No entry yet" : "Not on the Lichess scale yet")),
        html("td", best ? gapToRaw(best) : "", "num"));
    }
    row.append(
      html("td", matches.length ? matches.map(matchLabel).join("; ") : "No finished game yet"));
    table.append(row);
  }
  const note = document.getElementById("raw-note");
  note.replaceChildren(document.createTextNode("Raw play ratings are published results: "));
  DATA.raw_sources.forEach((source, index) => {
    const link = html("a", source.name);
    link.href = source.url;
    note.append(link, document.createTextNode(` (${source.scale})${index + 1 < DATA.raw_sources.length ? " and " : ". "}`));
  });
  note.append(document.createTextNode("Entries are put on the same Lichess scale as the first source by playing the public "
    + "Maia bots (maia-1100 fixed at 1628 and maia-1900 at 1816, as on that site) and chaining Stockfish levels to them. "
    + "The gap is the entry's rating on that scale minus the model's raw play rating. "
    + "The direct match needs no scale: the entry plays at 10 seconds plus 0.1 per move, the raw model thinks as long as it likes, "
    + "and a second illegal move loses the game."));
}

function drawStrategies() {
  const table = document.getElementById("strategy-table");
  table.replaceChildren();
  const notes = DATA.strategies || {};
  const head = html("tr");
  head.append(html("th", "Model"), html("th", "Approach"));
  table.append(head);
  for (const model of Object.keys(DATA.names).sort((a, b) => (DATA.slots[a] || 9) - (DATA.slots[b] || 9))) {
    const row = html("tr");
    row.append(html("td", modelName(model)), html("td", notes[model] || "No note yet."));
    table.append(row);
  }
}

function drawHeadToHead() {
  const table = document.getElementById("h2h-table");
  table.replaceChildren();
  const head = html("tr");
  for (const [text, numeric] of [["Model", 0], ["Track", 0], ["Entry", 0], ["Raw model effort", 0], ["Entry's W-D-L", 1], ["Entry's score", 1],
      ["Games", 1], ["Raw forfeits", 1], ["Status", 0]]) head.append(html("th", text, numeric ? "num" : ""));
  table.append(head);
  const rows = DATA.head_to_head.slice().sort((a, b) =>
    (a.track === "OPEN" ? 0 : 1) - (b.track === "OPEN" ? 0 : 1) || (a.list === "any") - (b.list === "any")
    || (DATA.slots[a.model] || 9) - (DATA.slots[b.model] || 9));
  for (const h of rows) {
    const row = html("tr");
    const shown = h.confirmed;
    const status = {complete: "finished", running: "playing", stopped: "stopped by the raw model transport",
                    paused: "paused for the OPEN matches", superseded: "paused: a newer best entry plays first",
                    replaced: "replaced by the low-effort match",
                    quota: "paused: the raw model's plan accounts are out of quota"}[h.status] || h.status;
    row.append(html("td", modelName(h.model)), html("td", listName(h)),
      html("td", h.track === "OPEN" ? h.entry : `round ${h.round} net`), html("td", h.raw_effort),
      html("td", shown ? `${h.wins}-${h.draws}-${h.losses}` : "", "num"),
      html("td", shown && h.score != null ? `${Math.round(h.score * 100)}%` : "", "num"),
      html("td", `${h.games} of ${h.planned_games || 20}`, "num"),
      html("td", shown ? String(h.raw_forfeits || 0) : "", "num"),
      html("td", shown ? status : `${status}; result ${HELD}`));
    table.append(row);
  }
  if (!rows.length) table.append(html("tr", "No direct match yet."));
}

function drawControls(name) {
  const board = BOARDS[name];
  const controls = document.getElementById(`${name}-controls`);
  controls.replaceChildren(html("span", board.label));
  for (const [group, label] of board.groups) {
    const button = html("button", label);
    button.setAttribute("aria-pressed", String(board.state === group));
    button.addEventListener("click", () => { board.state = group; drawBoard(name); });
    controls.append(button);
  }
}

function drawLegend(name, models, references, raws) {
  const legend = document.getElementById(`${name}-legend`);
  legend.replaceChildren();
  for (const model of models) {
    const item = html("span");
    const key = html("span", undefined, "key");
    key.style.borderColor = color(model);
    item.append(key, document.createTextNode(modelName(model)));
    legend.append(item);
  }
  if (references.length) {
    const item = html("span");
    item.append(html("span", undefined, "key dash"), document.createTextNode("Reference (not handwritten)"));
    legend.append(item);
  }
  if (raws && raws.length) {
    const item = html("span");
    const key = html("span", undefined, "key");
    key.style.cssText = "border-top: 2px dotted var(--text-secondary)";
    item.append(key, document.createTextNode("Raw LLM play, in the model's colour (LLM Chess Bench)"));
    legend.append(item);
  }
}

function showTooltip(hit, p, model) {
  const tooltip = document.getElementById("tooltip");
  const root = document.querySelector(".viz-root");
  tooltip.replaceChildren();
  tooltip.append(html("div", `${fmt(p.elo)} Elo${p.one_sided ? " (bound)" : ""}`, "strong"));
  const head = html("div", undefined, "row");
  const key = html("span", undefined, "key");
  key.style.cssText = `display:inline-block;width:14px;border-top:2px solid ${color(model)};vertical-align:middle;margin-right:6px`;
  head.append(key, document.createTextNode(`${modelName(model)}, round ${p.round}`));
  tooltip.append(head);
  tooltip.append(html("div", `95% interval ${interval(p)}`, "row"));
  tooltip.append(html("div", `${p.wins} wins, ${p.draws} draws, ${p.losses} losses (${p.games} games)`, "row"));
  if (p.search) tooltip.append(html("div", `Search: ${p.search}`, "row"));
  if (p.parameters != null) tooltip.append(html("div", `${Number(p.parameters).toLocaleString("en-US")} parameters`, "row"));
  tooltip.append(html("div", p.book === "final" ? "Final confirmation, reserved openings" : "Round match, development openings", "row"));
  const box = root.getBoundingClientRect(), mark = hit.getBoundingClientRect();
  tooltip.style.display = "block";
  tooltip.style.left = Math.min(mark.left - box.left + 22, box.width - 230) + "px";
  tooltip.style.top = Math.max(0, mark.top - box.top - 10) + "px";
}
function hideTooltip() { document.getElementById("tooltip").style.display = "none"; }

function drawChart(name) {
  const board = BOARDS[name];
  const wrap = document.getElementById(`${name}-chart`);
  wrap.replaceChildren();
  const points = boardPoints(board, board.state).map(onScale).filter(p => p);
  const references = boardReferences(board, board.state);
  const models = [...new Set(points.map(p => p.model))].sort((a, b) => (DATA.slots[a] || 9) - (DATA.slots[b] || 9));
  const raws = models.map(model => ({model, bar: rawBar(model)})).filter(r => r.bar);
  drawLegend(name, models, references, raws);
  if (!points.length) {
    wrap.append(html("div", board.track === "OPEN" ? `No entry here is shown yet: results are ${HELD}.`
      : "No rated round on the Lichess scale here yet.", "empty"));
    return;
  }
  const W = 1000, H = 440, M = {top: 30, right: 290, bottom: 44, left: 56};
  const values = points.flatMap(p => (p.one_sided ? [p.elo] : [p.elo, p.low, p.high])).concat(references.map(r => r.elo), raws.map(r => r.bar.elo)).filter(v => v !== null);
  let lo = Math.min(...values), hi = Math.max(...values);
  const step = niceStep(hi - lo + 100);
  lo = Math.floor((lo - 30) / step) * step; hi = Math.ceil((hi + 30) / step) * step;
  const rounds = points.map(p => p.round);
  const rMin = Math.min(...rounds), rMax = Math.max(Math.max(...rounds), rMin + 1);
  const x = r => M.left + 24 + (r - rMin) / (rMax - rMin) * (W - M.left - M.right - 48);
  const y = v => M.top + (hi - v) / (hi - lo) * (H - M.top - M.bottom);
  const svg = el("svg", {viewBox: `0 0 ${W} ${H}`, role: "img",
    "aria-label": `${board.track} track: Elo with 95 percent interval per model per round`});

  for (let v = lo; v <= hi; v += step) {
    svg.append(el("line", {x1: M.left, x2: W - M.right, y1: y(v), y2: y(v), stroke: "var(--grid)", "stroke-width": 1}));
    svg.append(el("text", {x: M.left - 8, y: y(v) + 4, "text-anchor": "end", class: "tick"}, String(v)));
  }
  svg.append(el("line", {x1: M.left, x2: W - M.right, y1: H - M.bottom, y2: H - M.bottom, stroke: "var(--axis)", "stroke-width": 1}));
  const roundStep = Math.max(1, Math.ceil((rMax - rMin) / 12));
  for (let r = rMin; r <= rMax; r += roundStep) {
    svg.append(el("text", {x: x(r), y: H - M.bottom + 18, "text-anchor": "middle", class: "tick"}, String(r)));
  }
  svg.append(el("text", {x: (M.left + W - M.right) / 2, y: H - 6, "text-anchor": "middle"}, "Authoring round"));
  svg.append(el("text", {x: M.left - 8, y: 13, "text-anchor": "end"}, "Elo"));

  const labels = [];
  for (const ref of references) {
    svg.append(el("line", {x1: M.left, x2: W - M.right, y1: y(ref.elo), y2: y(ref.elo),
      stroke: "var(--text-muted)", "stroke-width": 1.5, "stroke-dasharray": "5 4"}));
    labels.push({y: y(ref.elo), text: `${ref.name} ${Math.round(ref.elo)}`, direct: false});
  }
  for (const raw of raws) {
    svg.append(el("line", {x1: M.left, x2: W - M.right, y1: y(raw.bar.elo), y2: y(raw.bar.elo),
      stroke: color(raw.model), "stroke-width": 2, "stroke-dasharray": "1 4", "stroke-linecap": "round"}));
    labels.push({y: y(raw.bar.elo), text: `${modelName(raw.model)} raw play ${raw.bar.elo}`, direct: false});
  }
  const dodge = model => (models.indexOf(model) - (models.length - 1) / 2) * 7;
  for (const model of models) {
    const series = points.filter(p => p.model === model && p.book !== "final").sort((a, b) => a.round - b.round);
    const confirmations = points.filter(p => p.model === model && p.book === "final");
    const cx = p => x(p.round) + dodge(model);
    if (series.length > 1) {
      svg.append(el("polyline", {points: series.map(p => `${cx(p)},${y(p.elo)}`).join(" "), fill: "none",
        stroke: color(model), "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round"}));
    }
    for (const p of series.concat(confirmations)) {
      const top = p.high === null ? M.top : y(p.high), bottom = p.low === null ? H - M.bottom : y(p.low);
      if (!p.one_sided) {  // a bound has no interval to draw
        svg.append(el("line", {x1: cx(p), x2: cx(p), y1: top, y2: bottom, stroke: color(model), "stroke-width": 1.5, opacity: 0.55}));
      }
      const hollow = p.book === "final" || p.one_sided;
      svg.append(el("circle", {cx: cx(p), cy: y(p.elo), r: 5, fill: hollow ? "var(--surface-1)" : color(model),
        stroke: hollow ? color(model) : "var(--surface-1)", "stroke-width": 2}));
      const hit = el("circle", {cx: cx(p), cy: y(p.elo), r: 14, fill: "transparent", tabindex: 0});
      hit.addEventListener("pointerenter", () => showTooltip(hit, p, model));
      hit.addEventListener("focus", () => showTooltip(hit, p, model));
      hit.addEventListener("pointerleave", hideTooltip);
      hit.addEventListener("blur", hideTooltip);
      svg.append(hit);
    }
    const last = series[series.length - 1] || confirmations[confirmations.length - 1];
    labels.push({y: y(last.elo), text: `${modelName(model)} ${fmt(last.elo)}${last.one_sided ? " (bound)" : ""}`,
      direct: true, model});
  }
  labels.sort((a, b) => a.y - b.y);
  for (let i = 1; i < labels.length; i++) if (labels[i].y - labels[i - 1].y < 15) labels[i].y = labels[i - 1].y + 15;
  for (const label of labels) {
    if (label.direct) {
      svg.append(el("line", {x1: W - M.right + 6, x2: W - M.right + 20, y1: label.y, y2: label.y,
        stroke: color(label.model), "stroke-width": 2}));
    }
    svg.append(el("text", {x: W - M.right + (label.direct ? 26 : 8), y: label.y + 4,
      class: label.direct ? "direct" : ""}, label.text));
  }
  wrap.append(svg);
}

function drawTable(name) {
  const board = BOARDS[name];
  const groupNames = Object.fromEntries(board.groups);
  const table = document.getElementById(`${name}-table`);
  table.replaceChildren();
  const head = html("tr");
  for (const [text, numeric] of [["Model", 0], [board.label, 0], ["Round", 0], ["Elo", 1], ["95% interval", 0],
      ["Maia-anchored scale", 1], ["Gap to raw play", 1], ["Parameters", 1], ["Search", 0], ["Depth", 1], ["W-D-L", 1], ["Games", 1]]) {
    head.append(html("th", text, numeric ? "num" : ""));
  }
  table.append(head);
  const slot = p => DATA.slots[p.model] || 9;
  const order = Object.fromEntries(board.groups.map(([group], index) => [group, index]));
  const rows = boardPoints(board, undefined, true).slice().sort((a, b) =>
    (a.scale !== "clock" || !a.qualifying) - (b.scale !== "clock" || !b.qualifying) || order[board.key(a)] - order[board.key(b)]
    || slot(a) - slot(b) || b.round - a.round);
  for (const p of rows) {
    const fixedSearch = board.track === "FIXED" ? (p.arm === "A" ? "none, one step" : "fixed depth 2") : "";
    const row = html("tr");
    row.append(html("td", modelName(p.model)), html("td", groupNames[board.key(p)] || board.key(p)),
      html("td", String(p.round) + (p.book === "final" ? ", final confirmation" : "")
        + (p.scale === "clock" ? "" : ", older scale") + (p.qualifying ? "" : `, not qualifying: ${p.exclusion_reason}`)
        + (p.confirmed || !p.qualifying ? "" : ", awaiting its audit")
        + (p.claim_note ? `. ${p.claim_note}` : "")),
      html("td", fmt(p.elo) + (p.one_sided ? " (bound)" : ""), "num"),
      html("td", interval(p)),
      html("td", p.scale === "clock" && anchoredOf(p) ? `${Math.round(anchoredOf(p).elo)} (${Math.round(anchoredOf(p).low)} to ${Math.round(anchoredOf(p).high)})` : "", "num"),
      html("td", p.scale === "clock" && p.qualifying ? gapToRaw(p) : "", "num"),
      html("td", p.parameters == null ? "" : Number(p.parameters).toLocaleString("en-US"), "num"),
      html("td", p.search || fixedSearch), html("td", p.depth == null ? "" : String(p.depth), "num"),
      html("td", `${p.wins}-${p.draws}-${p.losses}`, "num"), html("td", String(p.games), "num"));
    table.append(row);
  }
  for (const ref of DATA.references.filter(r => r.track === board.track)) {
    const row = html("tr");
    row.append(html("td", ref.name), html("td", "Reference"), html("td", ""), html("td", fmt(ref.elo), "num"),
      html("td", interval(ref)), html("td", "", "num"), html("td", "", "num"), html("td", "", "num"), html("td", ""), html("td", "", "num"),
      html("td", "", "num"),
      html("td", ref.games == null ? "" : String(ref.games), "num"));
    table.append(row);
  }
}

function drawBoard(name) { drawControls(name); drawChart(name); drawTable(name); }
for (const name in BOARDS) {
  const board = BOARDS[name];
  if (!boardPoints(board, board.state).length) {
    const other = board.groups.find(([group]) => boardPoints(board, group).length);
    if (other) board.state = other[0];
  }
}
document.getElementById("updated").textContent = `Updated ${DATA.updated}. The page reloads itself every two minutes.`;
drawHero();
drawRaw();
drawStrategies();
drawHeadToHead();
drawBoard("fixed");
drawBoard("open");
</script>
</body>
</html>
"""


if __name__ == "__main__":
    main()
