"""A minimal UCI engine for harness tests: plays the first legal capture, else the first legal move."""

import sys

import chess


def main() -> None:
    board = chess.Board()
    for line in sys.stdin:
        words = line.split()
        if not words:
            continue
        if words[0] == "uci":
            print("id name toy\nid author test\nuciok", flush=True)
        elif words[0] == "isready":
            print("readyok", flush=True)
        elif words[0] == "position":
            if words[1] == "startpos":
                board = chess.Board()
                moves = words[3:] if len(words) > 2 else []
            else:
                end = words.index("moves") if "moves" in words else len(words)
                board = chess.Board(" ".join(words[2:end]))
                moves = words[end + 1:]
            for move in moves:
                board.push_uci(move)
        elif words[0] == "go":
            legal = sorted(board.legal_moves, key=lambda move: (not board.is_capture(move), move.uci()))
            print("info depth 1 nodes 1", flush=True)
            print(f"bestmove {legal[0].uci()}", flush=True)
        elif words[0] == "quit":
            return


if __name__ == "__main__":
    main()
