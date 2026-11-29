"""Write the material-count-only evaluator as a weight file.

Usage: python -m tools.make_material <output.npz>
"""

from __future__ import annotations

import sys

from hwchess import net
from hwchess.anchors import material_weights

if __name__ == "__main__":
    net.save_weights(sys.argv[1], material_weights())
