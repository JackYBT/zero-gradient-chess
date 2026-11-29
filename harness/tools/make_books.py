"""Build the frozen opening samples from the public 8moves_v3 book.

dev.epd     200 openings for dev games inside an authoring round.
eval.epd    2,000 openings disjoint from dev.epd, for ladders and controls.
heldout.epd openings 0 to 999 of eval.epd, for occasional held-out checks of a best net.
final.epd   openings 1000 to 1199 of eval.epd, reserved for the final confirmation.

Usage: make_books.py <8moves_v3.pgn.zip> <output directory>
"""

from __future__ import annotations

import io
import os
import random
import sys
import zipfile

import chess.pgn

BOOK_NAME = "8moves_v3"
SAMPLE_SEED = 20261127
DEV_OPENINGS = 200
EVAL_OPENINGS = 2000
HELDOUT_OPENINGS = 1000
FINAL_OPENINGS = 200


def read_openings(zip_path: str) -> list[tuple[int, chess.Board]]:
    with zipfile.ZipFile(zip_path) as archive:
        (member,) = archive.namelist()
        text = archive.read(member).decode("utf-8", errors="replace")
    stream = io.StringIO(text)
    openings: list[tuple[int, chess.Board]] = []
    number = 0
    while (game := chess.pgn.read_game(stream)) is not None:
        number += 1
        if not game.errors:
            openings.append((number, game.end().board()))
    return openings


def write_epd(path: str, openings: list[tuple[int, chess.Board]]) -> None:
    with open(path, "w", encoding="utf-8") as handle:
        for number, board in openings:
            handle.write(board.epd(hmvc=board.halfmove_clock, fmvn=board.fullmove_number,
                                   id=f"{BOOK_NAME}:{number}") + "\n")


def main() -> None:
    zip_path, out_dir = sys.argv[1], sys.argv[2]
    openings = read_openings(zip_path)
    unique = list({board.epd(): (number, board) for number, board in openings}.values())
    random.Random(SAMPLE_SEED).shuffle(unique)
    if len(unique) < DEV_OPENINGS + EVAL_OPENINGS:
        raise SystemExit(f"only {len(unique)} unique openings in {zip_path}")
    write_epd(os.path.join(out_dir, "dev.epd"), unique[:DEV_OPENINGS])
    held_out = unique[DEV_OPENINGS:DEV_OPENINGS + EVAL_OPENINGS]
    write_epd(os.path.join(out_dir, "eval.epd"), held_out)
    write_epd(os.path.join(out_dir, "heldout.epd"), held_out[:HELDOUT_OPENINGS])
    write_epd(os.path.join(out_dir, "final.epd"), held_out[HELDOUT_OPENINGS:HELDOUT_OPENINGS + FINAL_OPENINGS])
    print(f"{len(openings)} games, {len(unique)} unique positions, "
          f"wrote {DEV_OPENINGS} dev and {EVAL_OPENINGS} eval openings")


if __name__ == "__main__":
    main()
