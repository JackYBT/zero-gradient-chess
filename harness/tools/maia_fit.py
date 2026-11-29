"""Lichess-anchored fit: maia-1100 = 1628 and maia-1900 = 1816 fixed, Stockfish levels free.

Usage: python -m tools.maia_fit SESSION_DIR [RESAMPLES] [--modal]. Reads the Maia bridge, the clocked FIXED ratings
and the 1-CPU OPEN ratings under SESSION_DIR and writes maia-bridge-modal/fit.json and leaderboard/anchored.json.
"""
import glob, json, os, sys
from hwchess import elo
from hwchess.match import load_pairing

S = sys.argv[1]
dirs = sorted(glob.glob(f"{S}/maia-bridge-modal/*/summary.json"))
dirs += sorted(glob.glob(f"{S}/corrected-fixed-b28d736/*/evaluation/vs-*/summary.json"))
dirs += sorted(glob.glob(f"{S}/rerate-clocked/*-B/vs-*/summary.json"))
dirs += sorted(glob.glob(f"{S}/open-work/*/games-1t/vs-*/summary.json"))
dirs += sorted(glob.glob(f"{S}/open-work/*/games-8t/vs-*/summary.json"))  # up to 8 CPUs, tied to 1 CPU by sf8t-sf1t games
dirs += sorted(glob.glob(f"{S}/full-strength/*/summary.json"))  # Stockfish without strength limiting, as a check above 1816
dirs += sorted(glob.glob(f"{S}/full-strength/r3500/*/summary.json"))  # rungs from 3300 to 3600 on 1 and 8 threads
# the controls worker's local net-against-Maia games (no Stockfish in them). The local and Modal Maia builds
# replayed 40 of these games move for move with the same result, so the identities are merged.
dirs += sorted(glob.glob(f"{S}/lichess-scale/rate-*-r0-B/vs-uci*maia*/summary.json"))
MAIA_ALIASES = {"uci:third_party/anchors/maia-1100@1": "maia:1100", "uci:third_party/anchors/maia-1900@1": "maia:1900"}
# 400-game final confirmations on the reserved openings: the entry is a separate player "<id>#final", so the
# confirmed rating is reported on its own and the development games do not move it.
FINAL = sorted(glob.glob(f"{S}/open-work/*/final-*t/vs-*/summary.json"))
dirs += FINAL
FINAL_DIRS = {os.path.dirname(path) for path in FINAL}


def identities(folder: str) -> tuple[str, str, list]:
    a, b, scores = load_pairing(folder)
    a, b = MAIA_ALIASES.get(a, a), MAIA_ALIASES.get(b, b)
    if folder in FINAL_DIRS:
        a, b = (f"{a}#final" if a.startswith("open:") else a), (f"{b}#final" if b.startswith("open:") else b)
    return a, b, scores


pairings = []
for path in dirs:
    a, b, scores = identities(os.path.dirname(path))
    if scores:
        pairings.append((a, b, scores))
fixed = {"maia:1100": 1628.0, "maia:1900": 1816.0}
resamples = int(sys.argv[2]) if len(sys.argv) > 2 else 400
if "--modal" in sys.argv:  # the refits run on Modal containers; only the point fit runs here
    from hwchess import modal_backend
    ratings = modal_backend.bootstrap_ratings(pairings, fixed, resamples)
else:
    ratings = elo.bootstrap_ratings(pairings, fixed, resamples=resamples)
# A player that won or lost every game sits at the edge of the fit's range and has no finite rating; leave it out.
LOW_EDGE, HIGH_EDGE = -3900.0, 7900.0  # the fit searches -4000 to 8000
unbounded = sorted(name for name, e in ratings.items() if not LOW_EDGE < e.elo < HIGH_EDGE)
out = {name: {"elo": e.elo, "low": e.low, "high": e.high}
       for name, e in sorted(ratings.items(), key=lambda kv: -kv[1].elo) if LOW_EDGE < e.elo < HIGH_EDGE}
if unbounded:
    print("no finite rating yet (every game won or lost):", ", ".join(unbounded))
for name, e in out.items():
    print(f"{name:45s} {e['elo']:7.0f}  [{e['low']:.0f}, {e['high']:.0f}]")
summary = {}
for path in dirs:
    a, b, scores = identities(os.path.dirname(path))
    summary.setdefault(f"{a} vs {b}", [0.0, 0])
    summary[f"{a} vs {b}"][0] += sum(scores); summary[f"{a} vs {b}"][1] += len(scores)
for k, (s, n) in summary.items():
    print(f"  {k}: {2*s:.1f} of {2*n} games")
record = {"anchors": fixed, "ratings": out, "pairings": len(pairings), "unbounded": unbounded}
record["note"] = "maia-1100 and maia-1900 fixed as on the LLM Chess Bench; Stockfish 10+0.1 one thread; Maia one node per move"
json.dump(record, open(f"{S}/maia-bridge-modal/fit.json", "w"), indent=2)
json.dump(record, open(f"{S}/leaderboard/anchored.json", "w"), indent=2)
# the progress graph: a dated copy of anchored.json and one progress row per #final rating.
from tools import progress
games = {}
for k, (s, n) in summary.items():
    for name in k.split(" vs "):
        games[name] = games.get(name, 0) + 2 * n
progress.record_refit(S, ratings={name: (e["elo"], e["low"], e["high"]) for name, e in out.items()}, games=games,
                      note=f"Maia-anchored refit, {resamples} resamples" + (", bootstrap on Modal" if "--modal" in sys.argv else ""))
