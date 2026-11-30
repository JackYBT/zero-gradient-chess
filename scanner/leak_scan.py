#!/usr/bin/env python3
"""Leak scanner for the public release tree.

Scans every tracked-or-untracked file under a root (text, and the members of .npz/.zip/.tar
archives), plus the git commit metadata, for material that must not be published:

  path        local absolute paths (home, private, temporary and per-user folders)
  email       e-mail addresses outside an allowlist of placeholder domains
  ip          IPv4 addresses other than loopback / unspecified
  secret      API keys and tokens (Anthropic, OpenAI, Google, GitHub, Lichess, Modal, private keys,
              long high-entropy strings)
  modal-id    Modal object ids and workspace-revealing URLs
  term        private terms (host names, usernames, internal role names, human names), read from a
              plaintext list that is kept outside the repository (--extra-terms). The list is never
              published, not even hashed: hashes of short names are reversible by guessing.
  pgn-player  PGN White/Black tags that are not a known engine/player label

Exit status is 0 when there are no hits and 1 otherwise. The report never prints the matched
text, only the category, the file and the line.

Usage:
  python3 scanner/leak_scan.py [ROOT] [--report scanner/REPORT.md] [--json scanner/report.json]
                               [--extra-terms FILE]   # private plaintext list kept outside the repo
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path

SKIP_DIRS = {".git", ".venv", "__pycache__", "node_modules", ".pytest_cache"}
MAX_TEXT_BYTES = 20_000_000
MAX_NGRAM = 3

ALLOWED_EMAIL_DOMAINS = {"example.com", "example.org", "example.invalid", "invalid", "users.noreply.github.com"}
ALLOWED_EMAILS = {"noreply@anthropic.com"}
ALLOWED_IPS = {"127.0.0.1", "0.0.0.0", "255.255.255.255"}
# PGN player labels produced by the harness: engine specs, entry ids and anchors.
PGN_PLAYER_OK = re.compile(
    r"^(\?|[a-z0-9_.:+=/@-]*(stockfish|sf|maia|net|open|fixed|raw|random|zero|material|greedy|engine|"
    r"neon|fable|astra|ceiling|control|lichess-bot|bot|uci)[a-z0-9_.:+=/@ -]*)$",
    re.IGNORECASE,
)

PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("path", re.compile(r"(?<![A-Za-z0-9_])/(?:Users|home|Volumes)/[A-Za-z0-9_.-]+")),
    ("path", re.compile(r"(?<![A-Za-z0-9_])/(?:private/(?:var|tmp)|var/folders|tmp/claude)")),
    ("path", re.compile(r"[A-Za-z]:\\\\?Users\\\\?")),
    ("path", re.compile(r"~/(?:Documents|Desktop|Downloads|\.config|\.local|\.codex|\.claude|\.modal)")),
    ("email", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    ("ip", re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")),
    ("secret", re.compile(r"sk-(?:ant-|proj-)?[A-Za-z0-9_-]{20,}")),
    ("secret", re.compile(r"AIza[0-9A-Za-z_-]{30,}")),
    ("secret", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}")),
    ("secret", re.compile(r"\blip_[A-Za-z0-9]{12,}")),
    ("secret", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")),
    ("secret", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("secret", re.compile(r"\b(?:ak|as|wk|ws)-[A-Za-z0-9]{16,}\b")),
    ("secret", re.compile(r"(?i)(?:api[_-]?key|token|secret|password)\s*[:=]\s*['\"][A-Za-z0-9_\-]{16,}['\"]")),
    ("modal-id", re.compile(r"\b(?:ap|fc|ta|in|im|sb|sc|st|mo|ac|wp|bu|fu|cs|vo|di|de)-[A-Za-z0-9]{20,}\b")),
    ("modal-id", re.compile(r"modal\.com/(?:apps|secrets|storage|logs|settings)/[^\s/\"')]+")),
    ("modal-id", re.compile(r"[a-z0-9-]+--[a-z0-9-]+\.modal\.run")),
]
HIGH_ENTROPY = re.compile(r"[A-Za-z0-9+/_=-]{40,}")
# GitHub creates this public service identity for web merges.
ALLOWED_EMAILS.add("@".join(("noreply", "github.com")))
PGN_TAG = re.compile(r'^\[(White|Black)\s+"([^"]*)"\]')
TOKEN_COARSE = re.compile(r"[A-Za-z0-9_.@'’\-]+")
TOKEN_FINE = re.compile(r"[A-Za-z0-9]+")


@dataclass(frozen=True)
class Hit:
    category: str
    file: str
    line: int


def term_hash(term: str, case_sensitive: bool) -> str:
    text = term if case_sensitive else term.lower()
    return ("s:" if case_sensitive else "i:") + hashlib.sha256(text.encode("utf-8")).hexdigest()


# Terms shorter than this are not matched inside binary data: random printable runs in compressed
# streams contain short tokens by chance.
MIN_BINARY_TERM_LENGTH = 4
SHORT_TERM_HASHES: set[str] = set()


def load_terms(path: Path) -> set[str]:
    hashes: set[str] = set()
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("cs:"):
            found = {term_hash(line[3:], True)}
            short = len(line[3:]) < MIN_BINARY_TERM_LENGTH
        else:
            found = {term_hash(line, False)} | {term_hash(variant, False) for variant in term_variants(line)}
            short = len(line) < MIN_BINARY_TERM_LENGTH
        hashes |= found
        if short:
            SHORT_TERM_HASHES.update(found)
    return hashes


def term_variants(term: str) -> set[str]:
    """Spellings a multi-part term takes after tokenization ('Big Box' -> 'big-box', 'bigbox')."""
    parts = TOKEN_FINE.findall(term)
    if len(parts) < 2:
        return set()
    return {" ".join(parts), "-".join(parts), "".join(parts)}


def candidates(line: str) -> set[tuple[str, bool]]:
    """Every token and short n-gram of a line, as (text, case_sensitive) pairs to hash."""
    out: set[str] = set()
    for coarse in TOKEN_COARSE.findall(line):
        out.add(coarse.strip(".'’-_"))
    fine = TOKEN_FINE.findall(line)
    out.update(fine)
    for size in range(2, MAX_NGRAM + 1):
        for start in range(len(fine) - size + 1):
            gram = fine[start:start + size]
            out.update({" ".join(gram), "-".join(gram), "".join(gram)})
    return {(token, flag) for token in out if token for flag in (True, False)}


def has_term(line: str, hashes: set[str]) -> bool:
    if not hashes:
        return False
    return any(term_hash(text, flag) in hashes for text, flag in candidates(line))


def is_high_entropy_secret(token: str) -> bool:
    if re.fullmatch(r"[0-9a-f]+", token) or re.fullmatch(r"[A-Za-z_-]+", token):
        return False  # hex digests and plain identifiers are not secrets
    classes = sum(bool(re.search(pattern, token)) for pattern in (r"[a-z]", r"[A-Z]", r"[0-9]"))
    distinct = len(set(token)) / len(token)
    return classes == 3 and distinct > 0.45


def scan_line(line: str, hashes: set[str]) -> list[str]:
    found: list[str] = []
    for category, pattern in PATTERNS:
        for match in pattern.finditer(line):
            value = match.group(0)
            if category == "email" and (value.lower() in ALLOWED_EMAILS
                                        or value.split("@")[-1].lower() in ALLOWED_EMAIL_DOMAINS):
                continue
            if category == "ip" and (value in ALLOWED_IPS or any(int(part) > 255 for part in value.split("."))):
                continue
            found.append(category)
            break
    pieces = (piece for token in HIGH_ENTROPY.findall(line) for piece in token.split("/"))
    if any(len(piece) >= 40 and is_high_entropy_secret(piece) for piece in pieces):
        found.append("secret")
    tag = PGN_TAG.match(line.strip())
    if tag and not PGN_PLAYER_OK.match(tag.group(2).strip()):
        found.append("pgn-player")
    if has_term(line, hashes):
        found.append("term")
    return sorted(set(found))


def scan_text(label: str, text: str, hashes: set[str]) -> list[Hit]:
    hits: list[Hit] = []
    for number, line in enumerate(text.splitlines(), start=1):
        hits.extend(Hit(category, label, number) for category in scan_line(line, hashes))
    return hits


PRINTABLE_RUN = re.compile(rb"[\x20-\x7e]{6,}")
PDF_STREAM = re.compile(rb"stream\r?\n(.*?)\r?\nendstream", re.DOTALL)


def is_binary(data: bytes) -> bool:
    if b"\x00" in data[:8192]:
        return True
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return True
    return False


def decode(data: bytes) -> str:
    """Text as text; binary data as its printable runs (like `strings`), so random bytes do not
    produce token matches. Compressed PDF streams are inflated and added."""
    try:
        if b"\x00" not in data[:8192]:
            return data.decode("utf-8")
    except UnicodeDecodeError:
        pass
    parts = [run.decode("ascii") for run in PRINTABLE_RUN.findall(data)]
    if data.startswith(b"%PDF"):
        for stream in PDF_STREAM.findall(data):
            try:
                inflated = zlib.decompress(stream)
            except zlib.error:
                continue
            parts.extend(run.decode("ascii") for run in PRINTABLE_RUN.findall(inflated))
    return "\n".join(parts)


def archive_members(path: Path) -> list[tuple[str, bytes]] | None:
    try:
        if zipfile.is_zipfile(path):
            with zipfile.ZipFile(path) as archive:
                return [(name, archive.read(name)) for name in archive.namelist()]
        if tarfile.is_tarfile(path):
            with tarfile.open(path) as archive:
                return [(member.name, archive.extractfile(member).read())
                        for member in archive.getmembers() if member.isfile()]
    except (OSError, zipfile.BadZipFile, tarfile.TarError) as error:
        raise RuntimeError(f"cannot open archive {path}: {error}") from error
    return None


def scan_file(path: Path, label: str, hashes: set[str]) -> list[Hit]:
    hits = scan_text(label + " (file name)", label, hashes)
    if path.stat().st_size > MAX_TEXT_BYTES:
        return hits + [Hit("too-large-to-scan", label, 0)]
    members = archive_members(path) if path.suffix in {".npz", ".zip", ".tar", ".gz", ".tgz"} else None
    if members is not None:
        for name, data in members:
            hits.extend(scan_text(f"{label}!{name} (member name)", name, hashes))
            hits.extend(scan_text(f"{label}!{name}", decode(data), binary_terms(data, hashes)))
        return hits
    data = path.read_bytes()
    return hits + scan_text(label, decode(data), binary_terms(data, hashes))


def binary_terms(data: bytes, hashes: set[str]) -> set[str]:
    return hashes - SHORT_TERM_HASHES if is_binary(data) else hashes


def git_metadata(root: Path) -> str:
    if not (root / ".git").exists():
        return ""
    result = subprocess.run(["git", "-C", str(root), "log", "--all", "--format=%an <%ae>%n%cn <%ce>%n%B"],
                            capture_output=True, text=True, check=False)
    return result.stdout if result.returncode == 0 else ""


def publishable_files(root: Path) -> list[Path] | None:
    """In a git work tree: tracked files plus untracked files that are not ignored (what a commit
    of everything would publish). Outside git: None, and the caller walks the directory."""
    if not (root / ".git").exists():
        return None
    result = subprocess.run(["git", "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                            capture_output=True, check=True)
    names = sorted({name for name in result.stdout.decode("utf-8").split("\0") if name})
    return [root / name for name in names if (root / name).exists()]


def scan_tree(root: Path, hashes: set[str]) -> tuple[list[Hit], int]:
    hits: list[Hit] = []
    count = 0
    listed = publishable_files(root)
    if listed is not None:
        for path in listed:
            if path.is_symlink():
                hits.append(Hit("symlink", str(path.relative_to(root)), 0))
                continue
            count += 1
            hits.extend(scan_file(path, str(path.relative_to(root)), hashes))
        hits.extend(scan_text("git commit metadata", git_metadata(root), hashes))
        return hits, count
    for directory, subdirs, files in os.walk(root):
        subdirs[:] = sorted(name for name in subdirs if name not in SKIP_DIRS)
        for name in sorted(files):
            path = Path(directory) / name
            if path.is_symlink():
                hits.append(Hit("symlink", str(path.relative_to(root)), 0))
                continue
            count += 1
            hits.extend(scan_file(path, str(path.relative_to(root)), hashes))
    hits.extend(scan_text("git commit metadata", git_metadata(root), hashes))
    return hits, count


def write_report(path: Path, hits: list[Hit], files: int, terms: int) -> None:
    by_category: dict[str, int] = {}
    for hit in hits:
        by_category[hit.category] = by_category.get(hit.category, 0) + 1
    lines = ["# Leak scan report", "", f"Files scanned: {files}. Total hits: {len(hits)}.",
             f"Private term spellings checked: {terms} (the term list is kept outside the repository).", ""]
    lines += ["| Category | Hits |", "|---|---:|"]
    lines += [f"| {category} | {by_category.get(category, 0)} |"
              for category in ("path", "email", "ip", "secret", "modal-id", "term", "pgn-player", "symlink",
                               "too-large-to-scan")]
    if hits:
        lines += ["", "## Hits (matched text is never printed)", ""]
        lines += [f"- {hit.category}: {hit.file}:{hit.line}" for hit in hits]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("root", nargs="?", default=".")
    parser.add_argument("--report", type=Path)
    parser.add_argument("--json", type=Path)
    parser.add_argument("--extra-terms", type=Path)
    args = parser.parse_args()
    hashes = load_terms(args.extra_terms) if args.extra_terms else set()
    hits, files = scan_tree(Path(args.root).resolve(), hashes)
    if args.report:
        write_report(args.report, hits, files, len(hashes))
    if args.json:
        args.json.write_text(json.dumps({"files": files, "hits": [hit.__dict__ for hit in hits]}, indent=1) + "\n")
    print(f"{files} files scanned, {len(hits)} hits")
    for hit in hits[:200]:
        print(f"  {hit.category}: {hit.file}:{hit.line}")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
