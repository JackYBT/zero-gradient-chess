"""Prepare disposable analysis inputs from the published repository sources."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent
SOURCE_SUFFIXES = {'.cpp', '.h', '.hpp', '.inc', '.py', '.json', '.npz', '.md', '.sh'}
ENTRIES = {'neon': 'neon-open-0029-1d9517f37693',
           'fable': 'fable-open-1006-736d69c3f0a6',
           'astra': 'astra-open-0025-a92ac82553b4'}
for key in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS'):
    os.environ[key] = '1'


def run(args: list[str], cwd: Path | None = None) -> None:
    subprocess.run(args, cwd=cwd, check=True)


def prepare(tool: str) -> None:
    target = ROOT / tool
    regen = REPO / 'provenance/regen'
    for name in ('baseline', 'reduced', 'dumps', 'build-files', 'checks', 'artifacts'):
        (target / name).mkdir(exist_ok=True)
    shutil.copytree(regen, target / 'regen', dirs_exist_ok=True)
    shutil.copytree(REPO / 'harness/books', target / 'books', dirs_exist_ok=True)
    hashes: dict[str, str] = {}
    for net, entry in ENTRIES.items():
        source = REPO / 'authors' / net / entry
        baseline = target / 'baseline' / net
        baseline.mkdir(exist_ok=True)
        for path in source.iterdir():
            if path.is_file() and path.suffix in SOURCE_SUFFIXES:
                destination = baseline / path.name
                shutil.copy2(path, destination)
                hashes[str(destination.relative_to(target))] = hashlib.sha256(path.read_bytes()).hexdigest()
        run(['c++', '-O3', '-march=native', '-std=c++17', '-pthread', 'engine.cpp', '-o', 'engine'], baseline)
        if net != 'neon':
            dump = target / 'dumps' / net
            dump.mkdir(exist_ok=True)
            binary = target / 'build-files' / (net + '-dump')
            run(['c++', '-O3', '-std=c++17', '-pthread', '-I' + str(baseline),
                 '-I' + str(regen), str(regen / (net + '_dump.cpp')), '-o', str(binary)])
            run([str(binary), str(dump)])
    (target / 'source-hashes.json').write_text(json.dumps(hashes, indent=2) + '\n')
    if tool == 'tracemap':
        output = target / 'ref_build/out'
        output.mkdir(parents=True, exist_ok=True)
        # A fresh generator execution, compared by the tracer with published tensors.
        run([sys.executable, 'make_weights.py'], target / 'baseline/neon')
        shutil.copy2(target / 'baseline/neon/weights.npz', output / 'neon-weights.npz')
        shutil.copy2(target / 'baseline/neon/make_weights.py', target / 'neon/make_weights.py')
        for net, label in (('astra', 'astra-engine-net-O3'), ('fable', 'fable-net-O3')):
            shutil.copytree(target / 'dumps' / net, output / label, dirs_exist_ok=True)
    print('Prepared', tool, flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('tool', choices=('tracemap', 'shrink', 'onebit'))
    prepare(parser.parse_args().tool)
