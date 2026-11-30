"""Render reference tables as charts (optional dependency: matplotlib)."""
from __future__ import annotations

import argparse
import csv
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('tool', choices=('shrink', 'onebit'))
    args = parser.parse_args()
    folder = ROOT / args.tool
    with (folder / 'summary.csv').open() as handle:
        rows = list(csv.DictReader(handle))
    before_key, after_key = ('materialized_values', 'reduced_values') if args.tool == 'shrink' else ('weight_products_before', 'weight_products_after')
    before = [float(row[before_key]) for row in rows]
    after = [float(row[after_key]) for row in rows]
    fig, ax = plt.subplots(figsize=(12, 7), layout='constrained')
    xs = list(range(len(rows)))
    for offset, values, label, color in ((-.2, before, 'Before', '#788b95'), (.2, after, 'After / retained fallback', '#168087')):
        bars = ax.bar([x + offset for x in xs], [100*v/b for v,b in zip(values,before)], width=.4, label=label, color=color)
        ax.bar_label(bars, labels=[f'{v:,.3f}'.rstrip('0').rstrip('.') if args.tool == 'onebit' else f'{v:,.0f}' for v in values], padding=4)
    ax.set_xticks(xs, [row['net'].title() for row in rows])
    ax.set_ylabel('Percent of each original baseline')
    ax.set_ylim(0, 225 if args.tool == 'shrink' else 130)
    ax.legend(loc='upper left')
    ax.set_title('Stored coefficients and wiring' if args.tool == 'shrink' else 'Weight × activation products per final evaluation')
    fig.text(.02, .01, 'Historical reference counts; fixed-depth equality does not establish identical timed play.' if args.tool == 'shrink' else 'Historical scalar operation counts; nonlinear products remain. Astra retains its original network.', fontsize=10)
    fig.savefig(folder / 'reference-chart.png', dpi=150)


if __name__ == '__main__':
    main()
