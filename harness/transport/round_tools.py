"""Model-selected checkpoint reverts and read-only development feedback."""
from __future__ import annotations

import json
from typing import Any

import numpy as np

from .weights import WeightTools, encode


class RoundTools(WeightTools):
    def __init__(self, *args: Any, feedback: dict[str, Any] | None = None,
                 network: Any = None, **kwargs: Any) -> None:
        feedback = feedback or {'book': 'dev', 'message': 'No previous development round.'}
        if feedback.get('book') != 'dev':
            raise ValueError('Author feedback must come only from development games')
        super().__init__(*args, **kwargs)
        self.feedback = feedback
        self.network = network
        self._update_specification()

    def _update_specification(self) -> None:
        self.shapes = {name: value.shape for name, value in self.weights.items()}
        if self.network and hasattr(self.network, 'hidden_dims_of'):
            dims = self.network.hidden_dims_of(self.weights)
            self.spec_string = 'hwchess-net-v0' if dims == (16, 8) else 'hwchess-net-v1'
            self.specification = {**self.specification, 'spec': self.spec_string,
                'hidden_dims': list(dims), 'parameters': sum(value.size for value in self.weights.values()),
                'architecture_rule': '768 raw inputs, 1 to 3 clip01 hidden layers, at most 100000 parameters.',
                'forward': 'Each hidden layer is clip01(w@previous+b). Output is psqt@x plus the final linear layer.'}

    def dispatch(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if self.submitted:
            raise ValueError('The authoring session is closed')
        if not isinstance(arguments, dict):
            raise ValueError('Tool arguments must be an object')
        if name == 'read_feedback':
            return self.read_feedback(**arguments)
        if name == 'restore_checkpoint':
            return self.restore_checkpoint(**arguments)
        if name == 'set_architecture':
            return self.set_architecture(**arguments)
        return super().dispatch(name, arguments)

    def read_feedback(self, page: int = 0) -> dict[str, Any]:
        if type(page) is not int or page < 0:
            raise ValueError('Page must be a nonnegative integer')
        text = encode(self.feedback)
        # ASCII escaping makes a character page a strict byte page too.
        text = json.dumps(json.loads(text), ensure_ascii=True, sort_keys=True)
        pages = [text[index:index + 10000] for index in range(0, len(text), 10000)]
        if page >= len(pages):
            raise ValueError('Page outside development feedback')
        return {'book': 'dev', 'page': page, 'pages': len(pages), 'text': pages[page]}

    def restore_checkpoint(self, checkpoint_id: str) -> dict[str, Any]:
        if checkpoint_id not in {row['checkpoint_id'] for row in self.checkpoints}:
            raise ValueError('Unknown checkpoint')
        path = self.directory / (checkpoint_id + '.npz')
        if self.load_weights:
            self.weights = self.load_weights(path)
        else:
            with np.load(path, allow_pickle=False) as stored:
                self.weights = {name: stored[name].copy() for name in self.shapes}
        self._update_specification()
        return {'restored': checkpoint_id, 'counts': self.counts.copy()}

    def set_architecture(self, hidden_dims: list[int], preserve_overlap: bool = True) -> dict[str, Any]:
        if not isinstance(hidden_dims, list) or not 1 <= len(hidden_dims) <= 3:
            raise ValueError('Supply one to three hidden widths')
        if any(type(width) is not int or width < 1 for width in hidden_dims) or type(preserve_overlap) is not bool:
            raise ValueError('Widths must be positive integers and preserve_overlap must be boolean')
        previous = 768
        count = 768
        for width in hidden_dims:
            count += width * previous + width
            previous = width
        count += previous + 1
        if count > 100000:
            raise ValueError('Architecture exceeds the 100000 parameter cap')
        if not self.network or not hasattr(self.network, 'hidden_dims_of'):
            raise ValueError('The shared variable-shape forward pass is not installed yet')
        old_dims = self.network.hidden_dims_of(self.weights)
        new = self.network.zero_weights(tuple(hidden_dims))
        if preserve_overlap:
            new['psqt'][:] = self.weights['psqt']
            new[f'b{len(hidden_dims) + 1}'][:] = self.weights[f'b{len(old_dims) + 1}']
            for layer in range(1, min(len(old_dims), len(hidden_dims)) + 1):
                old, target = self.weights[f'w{layer}'], new[f'w{layer}']
                rows, columns = min(old.shape[0], target.shape[0]), min(old.shape[1], target.shape[1])
                target[:rows, :columns] = old[:rows, :columns]
                length = min(old.shape[0], target.shape[0])
                new[f'b{layer}'][:length] = self.weights[f'b{layer}'][:length]
            old, target = self.weights[f'w{len(old_dims) + 1}'], new[f'w{len(hidden_dims) + 1}']
            target[:min(old.size, target.size)] = old[:min(old.size, target.size)]
        self.network.validate(new)
        self.weights = new
        self._update_specification()
        return {**self._save(), 'hidden_dims': hidden_dims, 'parameters': count,
                'preserve_overlap': preserve_overlap}

    @staticmethod
    def schemas() -> list[dict[str, Any]]:
        extra = [
            ('read_feedback', 'Read a page of your previous development score, Elo interval and lost-game PGNs.',
             {'page': {'type': 'integer'}}, []),
            ('restore_checkpoint', 'Explicitly restore one of your own immutable weight checkpoints.',
             {'checkpoint_id': {'type': 'string'}}, ['checkpoint_id']),
            ('set_architecture', 'Choose 1 to 3 clip01 hidden layers within 100000 parameters; copy overlap or reset to zeros.',
             {'hidden_dims': {'type': 'array', 'items': {'type': 'integer'}},
              'preserve_overlap': {'type': 'boolean'}}, ['hidden_dims']),
        ]
        return WeightTools.schemas() + [
            {'type': 'function', 'function': {'name': name, 'description': description,
             'parameters': {'type': 'object', 'properties': fields, 'required': required,
                            'additionalProperties': False}}}
            for name, description, fields, required in extra]
