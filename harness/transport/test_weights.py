"""Contract tests for literal editing and final weight-file submission."""
from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

import numpy as np

from .weights import Limits, WeightTools


class WeightTests(unittest.TestCase):
    def test_edit_changes_forward_and_only_submits_weights(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            handler = WeightTools({'bias': np.zeros(1, np.float32)}, Path(root),
                                  specification={'test_network': True},
                                  inspect=lambda fen, weights, top_k: {'value': float(weights['bias'][0])})
            self.assertEqual(handler.inspect_position('test')['value'], 0)
            handler.edit_weights([{'tensor': 'bias', 'indices': [0], 'values': [0.125]}], 'Test bias signal.')
            self.assertEqual(handler.inspect_position('test')['value'], 0.125)
            final = handler.submit_final('ckpt_001', 'Test only.')
            self.assertTrue(final['submitted'])
            with np.load(Path(root) / 'final-weights.npz', allow_pickle=False) as stored:
                self.assertEqual(set(stored.files), {'bias', 'spec'})
                self.assertEqual(stored['bias'].dtype, np.float32)
            with self.assertRaises(ValueError):
                handler.dispatch('read_weights', {'tensor_name': 'bias'})

    def test_bad_edit_is_atomic_and_rejects_expressions(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            handler = WeightTools({'bias': np.zeros(2, np.float32)}, Path(root), specification={},
                                  inspect=lambda *args: {})
            with self.assertRaises(ValueError):
                handler.edit_weights([{'tensor': 'bias', 'indices': [0, 1], 'values': [1.0, '1+1']}], 'Invalid.')
            self.assertTrue(np.all(handler.weights['bias'] == 0))
            self.assertEqual(handler.counts['edits'], 0)
            with self.assertRaises(ValueError):
                handler.dispatch('python', {'code': 'pass'})

    def test_edits_and_dev_games_are_bounded(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            handler = WeightTools({'bias': np.zeros(1, np.float32)}, Path(root), specification={},
                                  inspect=lambda *args: {}, evaluate=lambda ids, weights: {'ids': ids},
                                  dev_ids=('dev01',), limits=Limits(edits=1, dev_games=1))
            handler.edit_weights([{'tensor': 'bias', 'indices': [0], 'values': [1]}], 'One edit.')
            with self.assertRaises(ValueError):
                handler.edit_weights([{'tensor': 'bias', 'indices': [0], 'values': [2]}], 'Second edit.')
            self.assertEqual(handler.eval_dev_games(['dev01'])['ids'], ['dev01'])
            with self.assertRaises(ValueError):
                handler.eval_dev_games(['dev01'])
            with self.assertRaises(ValueError):
                handler.eval_dev_games(['held-out-opening'])


if __name__ == '__main__':
    unittest.main()
