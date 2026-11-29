"""Handwritten-weights chess: locked forward pass, fixed search, match runner and Elo."""

import os

# One numerical thread per process; must be set before NumPy loads its BLAS.
for _var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "VECLIB_MAXIMUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_var, "1")
