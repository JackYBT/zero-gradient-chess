"""Literal tensor edits and callbacks into the fixed chess forward pass."""
from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import json
from pathlib import Path
from typing import Any, Callable, Mapping

import numpy as np


@dataclass(frozen=True)
class Limits:
    """Provisional pilot limits; overridden when the experiment design lands."""

    edits: int | None = 20
    scalar_writes: int | None = 6000
    entries_per_edit: int = 512
    reads: int | None = 100
    inspections: int | None = 40
    dev_games: int | None = 60
    games_per_call: int = 4
    reply_bytes: int = 30000
    returned_bytes: int | None = 1250000
    active_seconds: int | None = 2700
    calendar_seconds: int | None = 10800
    value_bound: float = 1000000.0

    @classmethod
    def continuous(cls) -> Limits:
        """No experiment limits; retain bounded messages and literal edit pages."""
        return cls(edits=None, scalar_writes=None, reads=None, inspections=None,
                   dev_games=None, returned_bytes=None, active_seconds=None, calendar_seconds=None,
                   entries_per_edit=2048)


def encode(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


class WeightTools:
    """Only these seven methods are exposed to the authoring model.

    The host supplies fixed inspect/evaluate functions. Neither code, filenames,
    nor arbitrary engine commands can be supplied by the model.
    """

    def __init__(self, initial: Mapping[str, np.ndarray], directory: Path, *,
                 specification: dict[str, Any],
                 inspect: Callable[[str, Mapping[str, np.ndarray], int], dict[str, Any]],
                 evaluate: Callable[[list[str], Mapping[str, np.ndarray]], dict[str, Any]] | None = None,
                 dev_ids: tuple[str, ...] = (), games_per_id: int = 1,
                 limits: Limits | None = None, continuation: bool = False,
                 save_weights: Callable[..., Any] | None = None,
                 load_weights: Callable[..., Any] | None = None) -> None:
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.weights = {name: np.asarray(value, dtype=np.float32).copy() for name, value in initial.items()}
        self.continuation = continuation
        if not self.weights or (not continuation and any(np.any(value != 0) for value in self.weights.values())):
            raise ValueError('From-scratch authoring must begin with a nonempty all-zero network')
        self.shapes = {name: value.shape for name, value in self.weights.items()}
        self.specification = specification
        self.spec_string = specification.get('spec', 'hwchess-net-v0')
        self.save_weights, self.load_weights = save_weights, load_weights
        self.inspect = inspect
        self.evaluate = evaluate
        self.dev_ids = frozenset(dev_ids)
        self.games_per_id = games_per_id
        self.limits = limits or Limits()
        self.counts = {'edits': 0, 'scalar_writes': 0, 'reads': 0, 'inspections': 0, 'dev_games': 0}
        self.checkpoints: list[dict[str, Any]] = []
        self.submitted = False
        self._save()

    def _save(self) -> dict[str, Any]:
        ident = f'ckpt_{len(self.checkpoints):03d}'
        path = self.directory / (ident + '.npz')
        if self.save_weights:
            self.save_weights(path, self.weights)
        else:
            np.savez(path, spec=np.array(self.spec_string), **self.weights)
        row = {'checkpoint_id': ident, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
               'nonzero': sum(int(np.count_nonzero(v)) for v in self.weights.values())}
        self.checkpoints.append(row)
        return row.copy()

    def _limit(self, name: str, amount: int = 1) -> None:
        limit = getattr(self.limits, name)
        if limit is not None and self.counts[name] + amount > limit:
            raise ValueError(name + ' budget exhausted')

    def dispatch(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if self.submitted:
            raise ValueError('The authoring session is closed')
        methods = {name: getattr(self, name) for name in (
            'get_spec', 'read_weights', 'edit_weights', 'inspect_position',
            'eval_dev_games', 'list_checkpoints', 'submit_final')}
        if name not in methods:
            raise ValueError('Tool is not exposed')
        if not isinstance(arguments, dict):
            raise ValueError('Tool arguments must be an object')
        return methods[name](**arguments)

    def get_spec(self, page: int = 0) -> dict[str, Any]:
        if type(page) is not int or page < 0:
            raise ValueError('Page must be a nonnegative integer')
        text = encode({'network': self.specification, 'tensors': {k: list(v) for k, v in self.shapes.items()},
                       'limits': asdict(self.limits), 'counts': self.counts, 'dev_ids': sorted(self.dev_ids)})
        chunks: list[str] = []
        fragment = ''
        for character in text:
            if len((fragment + character).encode('utf-8')) > 20000:
                chunks.append(fragment)
                fragment = ''
            fragment += character
        chunks.append(fragment)
        if page >= len(chunks):
            raise ValueError('Page outside specification')
        return {'page': page, 'pages': len(chunks), 'text': chunks[page]}

    def read_weights(self, tensor_name: str, offset: int = 0, limit: int = 512,
                     nonzeros_only: bool = False) -> dict[str, Any]:
        self._limit('reads')
        if type(offset) is not int or type(limit) is not int or offset < 0 or not 1 <= limit <= 1024:
            raise ValueError('Invalid weight page')
        value = self.weights[tensor_name].ravel()
        end = min(value.size, offset + limit)
        entries = [[i, float(value[i])] for i in range(offset, end) if not nonzeros_only or value[i] != 0]
        self.counts['reads'] += 1
        return {'tensor': tensor_name, 'shape': list(self.shapes[tensor_name]), 'entries': entries,
                'next_offset': end if end < value.size else None, 'checkpoint': self.checkpoints[-1]}

    def edit_weights(self, edits: list[dict[str, Any]], rationale: str) -> dict[str, Any]:
        self._limit('edits')
        if not isinstance(rationale, str) or len(rationale) > 500:
            raise ValueError('Rationale must be at most 500 characters')
        if not isinstance(edits, list) or not edits:
            raise ValueError('A nonempty literal edit list is required')
        pending: list[tuple[str, int, float]] = []
        seen: set[tuple[str, int]] = set()
        for edit in edits:
            if set(edit) != {'tensor', 'indices', 'values'}:
                raise ValueError('Each edit contains only tensor, flat indices and literal values')
            name, indices, values = edit['tensor'], edit['indices'], edit['values']
            if name not in self.weights or not isinstance(indices, list) or not isinstance(values, list):
                raise ValueError('Invalid tensor or literal entry lists')
            if not indices or len(indices) != len(values):
                raise ValueError('Every flat index needs exactly one literal value')
            for index, value in zip(indices, values):
                if type(index) is not int or not 0 <= index < self.weights[name].size:
                    raise ValueError('Flat tensor index is out of range')
                if type(value) not in (int, float) or not np.isfinite(value) or abs(value) > self.limits.value_bound:
                    raise ValueError('Weights must be literal finite numbers within the allowed range')
                if (name, index) in seen:
                    raise ValueError('Duplicate writes within one edit are ambiguous')
                seen.add((name, index))
                pending.append((name, index, round(float(value), 4)))
        if len(pending) > self.limits.entries_per_edit:
            raise ValueError('Too many scalar writes in one edit')
        self._limit('scalar_writes', len(pending))
        for name, index, value in pending:
            self.weights[name].flat[index] = value
        self.counts['edits'] += 1
        self.counts['scalar_writes'] += len(pending)
        return {**self._save(), 'counts': self.counts.copy(), 'rationale': rationale}

    def inspect_position(self, fen: str, top_k: int = 10) -> dict[str, Any]:
        self._limit('inspections')
        if not isinstance(fen, str) or not 1 <= len(fen) <= 160 or type(top_k) is not int or not 1 <= top_k <= 20:
            raise ValueError('Supply a chess FEN and top_k from 1 to 20')
        result = self.inspect(fen, self.weights, top_k)
        self.counts['inspections'] += 1
        return result

    def eval_dev_games(self, dev_ids: list[str]) -> dict[str, Any]:
        if not isinstance(dev_ids, list) or not 1 <= len(dev_ids) * self.games_per_id <= self.limits.games_per_call:
            raise ValueError('Supply a bounded list of development game IDs')
        if any(not isinstance(ident, str) or ident not in self.dev_ids for ident in dev_ids):
            raise ValueError('Only fixed development games are accessible')
        self._limit('dev_games', len(dev_ids) * self.games_per_id)
        if self.evaluate is None:
            raise ValueError('The host development-game backend is not connected')
        self.counts['dev_games'] += len(dev_ids) * self.games_per_id
        return self.evaluate(dev_ids, self.weights)

    def list_checkpoints(self) -> dict[str, Any]:
        return {'checkpoints': self.checkpoints.copy(), 'counts': self.counts.copy()}

    def submit_final(self, checkpoint_id: str, summary: str) -> dict[str, Any]:
        if checkpoint_id not in {row['checkpoint_id'] for row in self.checkpoints}:
            raise ValueError('Unknown checkpoint')
        if not isinstance(summary, str) or len(summary) > 2000:
            raise ValueError('Summary must be at most 2000 characters')
        source = self.directory / (checkpoint_id + '.npz')
        if self.load_weights:
            self.load_weights(source)
            target = self.directory / 'final-weights.npz'
            target.write_bytes(source.read_bytes())
            self.submitted = True
            return {'submitted': True, 'sha256': hashlib.sha256(target.read_bytes()).hexdigest(),
                    'checkpoint_id': checkpoint_id, 'summary': summary, 'counts': self.counts.copy()}
        with np.load(source, allow_pickle=False) as stored:
            if set(stored.files) != set(self.shapes) | {'spec'}:
                raise ValueError('Unexpected weight tensor set')
            if stored['spec'].shape != () or str(stored['spec']) != self.spec_string:
                raise ValueError('Unexpected network specification string')
            for name, shape in self.shapes.items():
                value = stored[name]
                if value.shape != shape or value.dtype != np.float32 or not np.all(np.isfinite(value)):
                    raise ValueError('Invalid final tensor')
                if np.any(np.abs(value) > self.limits.value_bound):
                    raise ValueError('Final values exceed the allowed range')
        target = self.directory / 'final-weights.npz'
        target.write_bytes(source.read_bytes())
        self.submitted = True
        return {'submitted': True, 'sha256': hashlib.sha256(target.read_bytes()).hexdigest(),
                'checkpoint_id': checkpoint_id, 'summary': summary, 'counts': self.counts.copy()}

    @staticmethod
    def schemas() -> list[dict[str, Any]]:
        integer = {'type': 'integer'}
        string = {'type': 'string'}
        array = lambda item: {'type': 'array', 'items': item}
        definitions = [
            ('get_spec', 'Read the fixed network specification and remaining budgets.', {'page': integer}, []),
            ('read_weights', 'Read a page of flat float32 tensor entries.',
             {'tensor_name': string, 'offset': integer, 'limit': integer, 'nonzeros_only': {'type': 'boolean'}}, ['tensor_name']),
            ('edit_weights', 'Write literal float values at flat tensor indices. No code or expressions.',
             {'edits': array({'type': 'object', 'properties': {'tensor': string, 'indices': array(integer),
                       'values': array({'type': 'number'})}, 'required': ['tensor', 'indices', 'values'],
                       'additionalProperties': False}), 'rationale': string}, ['edits', 'rationale']),
            ('inspect_position', 'Inspect the fixed forward pass and legal move scores on a chess FEN.',
             {'fen': string, 'top_k': integer}, ['fen']),
            ('eval_dev_games', 'Run only the fixed short development games with the current draft weights.',
             {'dev_ids': array(string)}, ['dev_ids']),
            ('list_checkpoints', 'List immutable saved weight checkpoints.', {}, []),
            ('submit_final', 'Submit one saved network weight file and end authoring.',
             {'checkpoint_id': string, 'summary': string}, ['checkpoint_id', 'summary']),
        ]
        return [{'type': 'function', 'function': {'name': name, 'description': description,
                'parameters': {'type': 'object', 'properties': fields, 'required': required,
                               'additionalProperties': False}}}
                for name, description, fields, required in definitions]
