"""Local, offline helpers for the shrink audit."""
from __future__ import annotations

import hashlib
import json
import os
import struct
import zlib
from pathlib import Path

for _key in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS'):
    os.environ[_key] = '1'
os.environ['PYTHONDONTWRITEBYTECODE'] = '1'

import numpy as np

ROOT = Path(__file__).resolve().parent


def dump_load(name: str) -> tuple[dict, dict]:
    directory = ROOT / 'dumps' / name
    manifest = json.loads((directory / 'manifest.json').read_text())
    tensors = {e['name']: np.fromfile(directory / (e['name'] + '.bin'), e['dtype']).reshape(e['shape'])
               for e in manifest['tensors']}
    return tensors, manifest['counts']


def write_json(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, indent=2) + '\n')


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sparse_save(path: Path, tensors: dict, index_names: set[str] | None = None,
                dense_values: set[str] | None = None) -> dict:
    """Store exact bit patterns and flat uint32 addresses; zlib is byte compression only.

    Original routing arrays stay dense. Negative zero has a nonzero bit pattern and is
    retained, so decoding is byte-exact even when numeric zero has two encodings.
    """
    index_names = index_names or set()
    dense_values = dense_values or set()
    metadata, chunks = [], []
    value_count = routing_count = coordinate_count = 0
    for key, value in tensors.items():
        value = np.ascontiguousarray(value)
        flat = value.ravel()
        entry = dict(name=key, dtype=value.dtype.str, shape=list(value.shape))
        if key in index_names or key in dense_values:
            entry.update(mode='dense', count=int(flat.size))
            if key.endswith('_address'):
                assert np.all(flat[1:] >= flat[:-1]) and value.dtype == np.dtype('<u4')
                entry['mode'] = 'dense_delta'
                chunks.append(np.diff(flat, prepend=np.uint32(0)).astype('<u4').tobytes())
            else:
                chunks.append(flat.tobytes())
            if key in index_names:
                routing_count += flat.size
            else:
                value_count += flat.size
        else:
            keep = np.any(flat.view(np.uint8).reshape(-1, value.dtype.itemsize) != 0, axis=1)
            indices = np.flatnonzero(keep).astype('<u4')
            entry.update(mode='sparse_delta', count=int(indices.size))
            deltas = np.diff(indices, prepend=np.uint32(0)).astype('<u4')
            chunks.extend([deltas.tobytes(), flat[keep].tobytes()])
            value_count += indices.size
            coordinate_count += indices.size
        metadata.append(entry)
    header = json.dumps(metadata, separators=(',', ':')).encode()
    raw = b'SHRINK01' + struct.pack('<I', len(header)) + header + b''.join(chunks)
    path.write_bytes(zlib.compress(raw, 9))
    restored = sparse_load(path)
    assert all(restored[k].dtype == v.dtype and restored[k].shape == v.shape and
               restored[k].tobytes() == v.tobytes() for k, v in tensors.items())
    return dict(bytes=path.stat().st_size, uncompressed_bytes=len(raw),
                coefficient_values=int(value_count), coordinates=int(coordinate_count),
                original_routing_values=int(routing_count),
                stored_numbers=int(value_count + coordinate_count + routing_count),
                metadata_bytes=len(header), roundtrip='PASS', sha256=sha(path))


def sparse_load(path: Path) -> dict:
    raw = zlib.decompress(path.read_bytes())
    assert raw[:8] == b'SHRINK01'
    size = struct.unpack_from('<I', raw, 8)[0]
    metadata = json.loads(raw[12:12 + size])
    pos = 12 + size
    result = {}
    for entry in metadata:
        dtype, n = np.dtype(entry['dtype']), entry['count']
        indices = None
        if entry['mode'] == 'sparse_delta':
            indices = np.cumsum(np.frombuffer(raw, '<u4', n, pos), dtype=np.uint32)
            pos += 4 * n
        values = np.frombuffer(raw, dtype, n, pos)
        pos += n * dtype.itemsize
        if entry['mode'] == 'dense_delta':
            values = np.cumsum(values, dtype=np.uint32)
        if indices is None:
            array = values.copy()
        else:
            array = np.zeros(int(np.prod(entry['shape'])), dtype)
            array[indices] = values
        result[entry['name']] = array.reshape(entry['shape'])
    assert pos == len(raw)
    return result


def dense_load(path: Path, compressed: bool = True) -> dict:
    """Decode the materialized tensor container, including its exact dtypes."""
    raw = path.read_bytes()
    if compressed:
        raw = zlib.decompress(raw)
    assert raw[:8] == b'DENSE001'
    size = struct.unpack_from('<I', raw, 8)[0]
    metadata = json.loads(raw[12:12 + size])
    pos, result = 12 + size, {}
    for entry in metadata:
        dtype = np.dtype(entry['dtype'])
        count = int(np.prod(entry['shape']))
        result[entry['name']] = np.frombuffer(raw, dtype, count, pos).copy().reshape(entry['shape'])
        pos += count * dtype.itemsize
    assert pos == len(raw)
    return result


def legal_upper(weights: np.ndarray, bias: np.ndarray) -> np.ndarray:
    """Safe over-approximation: <=32 occupied squares, <=1 piece per square.

    Ignore piece counts, check constraints, kings and pawn-rank rules, enlarging
    the legal input set. Integer sums here avoid numerical uncertainty.
    """
    rows = weights.reshape(-1, 12, 64).astype(np.int64)
    maxima = np.maximum(rows.max(axis=1), 0)
    return bias.ravel().astype(np.int64) + np.sort(maxima, axis=1)[:, -32:].sum(axis=1)
