"""Reproduce the core analysis. All generated files stay below analysis/."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent


def run(script: str) -> None:
    subprocess.run([sys.executable, str(ROOT / script)], check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('tool', choices=('tracemap', 'shrink', 'onebit'))
    parser.add_argument('--quick', action='store_true', help='64 static positions and 8 depth-5 searches; not the full audit')
    parser.add_argument('--causal', action='store_true', help='also run the 433-position TRACEMAP ablations')
    args = parser.parse_args()
    for key in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS'):
        os.environ[key] = '1'
    if args.quick:
        os.environ['CHESS_ANALYSIS_QUICK'] = '1'
    else:
        os.environ.pop('CHESS_ANALYSIS_QUICK', None)
    subprocess.run([sys.executable, str(ROOT / 'prepare.py'), args.tool], check=True)
    if args.tool == 'tracemap':
        for net in ('neon', 'fable', 'astra'):
            run(f'tracemap/{net}/trace_{net}.py')
        if args.causal:
            run('tracemap/causal/run_causal.py')
            run('tracemap/causal/check_neon_phase_and_examples.py')
    elif args.tool == 'shrink':
        for script in ('build_shrink', 'verify', 'final_metrics'):
            run(f'shrink/{script}.py')
    else:
        # Generate the identical public corpus without depending on a prior SHRINK run.
        subprocess.run([sys.executable, '-c', 'from verify import make_positions; make_positions()'], cwd=ROOT/'onebit', check=True)
        for script in ('integer_rewrite', 'fixed_routes', 'run_integer_checks', 'prove_integer', 'inventory'):
            run(f'onebit/{script}.py')
    print('Reproduction passed:', args.tool, '(quick subset)' if args.quick and args.tool != 'tracemap' else '', flush=True)


if __name__ == '__main__':
    main()
