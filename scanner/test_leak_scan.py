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

    def test_github_service_identity_is_not_a_personal_address(self) -> None:
        service = "@".join(("noreply", "github.com")).encode()
        personal = "@".join(("person", "github.com")).encode()
        self.assertEqual(self.scan({"metadata.txt": service}), set())
        self.assertEqual(self.scan({"metadata.txt": personal}), {"email"})

    def test_each_category_is_found(self) -> None:
        planted = {
            "path.txt": f"see {HOME}/x".encode(),
            "email.txt": b"mail someone" + b"@" + b"realcompany.com",
            "ip.txt": b"host 10.1." + b"2.3 answered",
            "secret.txt": KEY.encode(),
            "modal.txt": b"https://modal.com/apps/" + b"someworkspace/main/ap-" + b"abcdefghijklmnopqrstuv",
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

    def test_binary_is_scanned_as_printable_runs_and_pdf_streams_are_inflated(self) -> None:
        import zlib
        noise = bytes(range(256)) * 4 + b"\x00 Zq \x00"
        self.assertEqual(self.scan({"blob.bin": noise}, "cs:Zq\n"), set())
        compressed_run = b"\x00\x01ZK;8_Zq\x00\x02"
        self.assertEqual(self.scan({"blob.bin": compressed_run}, "cs:Zq\n"), set())
        self.assertEqual(self.scan({"note.txt": b"ZK;8_Zq"}, "cs:Zq\n"), {"term"})
        pdf = b"%PDF-1.5\n1 0 obj\nstream\n" + zlib.compress(f"(made in {HOME})".encode()) + b"\nendstream\n"
        self.assertEqual(self.scan({"paper.pdf": pdf}), {"path"})

    def test_engine_labels_in_pgn_pass(self) -> None:
        pgn = b'[White "open:neon-open-0029-1d9517f37693:src@10+0.1x8t"]\n[Black "sf:2900@10+0.1x8t"]\n'
        self.assertEqual(self.scan({"games.pgn": pgn}), set())

    def test_git_tree_scans_publishable_files_only(self) -> None:
        import subprocess
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            (root / ".gitignore").write_text("build/\n")
            (root / "build").mkdir()
            (root / "build" / "scratch.txt").write_text(f"see {HOME}")
            (root / "new.txt").write_text(f"see {HOME}")
            hits, _ = leak_scan.scan_tree(root, set())
            self.assertEqual({hit.file for hit in hits}, {"new.txt"})

    def test_hex_digests_are_not_secrets(self) -> None:
        digest = b"1d9517f37693256ea6110d76a8986a68b2ad4c87 and " + b"ab" * 32
        self.assertEqual(self.scan({"a.txt": digest}), set())


if __name__ == "__main__":
    unittest.main()
