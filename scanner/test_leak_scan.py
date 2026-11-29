"""Planted-leak tests: every category must be found, and clean text must pass."""

from __future__ import annotations

import io
import tempfile
import unittest
import zipfile
from pathlib import Path

import leak_scan

HOME = "/" + "Users" + "/someone/project"
KEY = "sk-" + "ant-" + "abcdefghijklmnopqrstuvwxyz012345"


class LeakScanTest(unittest.TestCase):
    def scan(self, files: dict[str, bytes], terms: str = "") -> set[str]:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "tree"
            root.mkdir()
            for name, data in files.items():
                (root / name).write_bytes(data)
            hashes: set[str] = set()
            if terms:
                term_file = Path(directory) / "terms.txt"
                term_file.write_text(terms)
                hashes = leak_scan.load_terms(term_file)
            hits, _ = leak_scan.scan_tree(root, hashes)
            return {hit.category for hit in hits}

    def test_clean_text_passes(self) -> None:
        clean = b"int main() { return evaluate(board); }\nElo 2630 [2582, 2674] after 200 games.\n"
        self.assertEqual(self.scan({"a.cpp": clean}), set())

    def test_each_category_is_found(self) -> None:
        planted = {
            "path.txt": f"see {HOME}/x".encode(),
            "email.txt": b"mail someone@realcompany.com",
            "ip.txt": b"host 10.1.2.3 answered",
            "secret.txt": KEY.encode(),
            "modal.txt": b"https://modal.com/apps/" + b"someworkspace/main/ap-abcdefghijklmnopqrstuv",
            "game.pgn": b'[White "Some Person"]\n[Black "neon-open-0029"]\n',
        }
        self.assertEqual(self.scan(planted), {"path", "email", "ip", "secret", "modal-id", "pgn-player"})

    def test_private_terms_case_rules_and_phrases(self) -> None:
        terms = "cs:BOSS\nBig Box\nalice\n"
        self.assertEqual(self.scan({"a.txt": b"the boss said"}, terms), set())
        self.assertEqual(self.scan({"a.txt": b"BOSS said"}, terms), {"term"})
        self.assertEqual(self.scan({"a.txt": b"runs on the big-box.local host"}, terms), {"term"})
        self.assertEqual(self.scan({"a.txt": b"Alice wrote it"}, terms), {"term"})

    def test_archive_members_are_scanned(self) -> None:
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("weights.npy", f"built in {HOME}".encode())
        self.assertEqual(self.scan({"weights.npz": buffer.getvalue()}), {"path"})

    def test_hex_digests_are_not_secrets(self) -> None:
        digest = b"1d9517f37693256ea6110d76a8986a68b2ad4c87 and " + b"ab" * 32
        self.assertEqual(self.scan({"a.txt": digest}), set())


if __name__ == "__main__":
    unittest.main()
