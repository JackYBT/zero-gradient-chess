"""Write a copy of a weight file with the hidden layers switched off (output weights = 0).

Usage: python -m tools.ablate_hidden <input.npz> <output.npz>

The copy keeps `psqt` and the output bias, so it is the net's linear piece-square part alone. Rating it
next to the original shows how much the hidden layers contribute.
"""

from __future__ import annotations

import sys

import numpy as np

from hwchess import net

if __name__ == "__main__":
    weights = net.load_weights(sys.argv[1])
    output_name = net.output_weight_name(weights)
    weights[output_name] = np.zeros_like(weights[output_name])
    net.save_weights(sys.argv[2], weights)
