import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from .self_tests import self_test
from .open_tools import OpenTools


class SelfTestTests(unittest.TestCase):
    def test_own_submitted_entry_can_be_opponent_without_importing_its_weights(self):
        with tempfile.TemporaryDirectory() as directory:
            calls = []
            tools = self.tools(Path(directory), calls)
            entry = 'fable-open-1001-abcdef0'
            self_test(tools, action='match', commit_a='HEAD', entry_b=entry)
            self.assertEqual(calls[0]['entry_b'], entry)
            self.assertNotIn('commit_b', calls[0])
            self.assertIn('entry_b', next(s['function']['parameters']['properties']
                for s in OpenTools.schemas() if s['function']['name'] == 'self_test'))
            for opponent in ('astra-open-1001-abcdef0', '../foreign', ''):
                with self.assertRaises(ValueError):
                    self_test(tools, action='match', commit_a='HEAD', entry_b=opponent)
            with self.assertRaises(ValueError):
                self_test(tools, action='match', commit_a='HEAD', entry_b=entry, stockfish_rung=2000)
            self.assertEqual(len(calls), 1)

    def tools(self, root, calls, result=None):
        sandbox = root / 'own-line'
        sandbox.mkdir()
        (sandbox / 'weights.txt').write_text('Every weight was chosen by the author.\n')
        queue = root / 'queue'
        queue.mkdir()
        entry = 'fable-open-0017-abcdef0'
        (queue / (entry + '.json')).write_text(json.dumps({'provider': 'fable', 'sandbox': str(sandbox)}))
        def submit(session, request):
            calls.append(request)
            return 'job-' + str(len(calls))
        def read(session, provider, ident):
            return {'job_id': ident, 'status': 'done', 'result': result or {
                'book': 'dev', 'backend': 'modal', 'games': 2, 'score': .5}}
        return SimpleNamespace(sandbox=sandbox, repository=root / 'repository', queue=queue, provider='fable',
                               self_test_submit=submit, self_test_read=read,
                               _execute=lambda command, seconds: {'exit_code': 0, 'output': 'a' * 40 + '\n'})

    def test_own_commits_are_queued_without_writing_values(self):
        with tempfile.TemporaryDirectory() as directory:
            calls = []
            tools = self.tools(Path(directory), calls)
            before = (tools.sandbox / 'weights.txt').read_bytes()
            result = self_test(tools, action='match', commit_a='HEAD', commit_b='abcdef0', games=1, threads=8)
            request = calls[0]
            self.assertEqual((request['commit_a'], request['commit_b']), ('a' * 40, 'a' * 40))
            self.assertEqual((request['games'], request['threads'], request['book']), (2, 8, 'dev'))
            self.assertEqual((tools.sandbox / 'weights.txt').read_bytes(), before)
            queued = json.loads(result['text'])
            self.assertEqual((queued['requested_games'], queued['scheduled_games']), (1, 2))
            done = self_test(tools, action='read_results', test_id=result['test_id'])
            self.assertEqual(json.loads(done['text'])['jobs'][0]['status'], 'done')
            self.assertEqual(len(calls), 1)
            self_test(tools, action='analyze', positions=[{'source': queued['job_ids'][0], 'game': 'game-0', 'ply': 1}])
            self.assertEqual(calls[-1]['positions'][0]['source'], queued['job_ids'][0])

    def test_analysis_rejects_free_fens_files_and_other_line_sources(self):
        with tempfile.TemporaryDirectory() as directory:
            calls = []
            tools = self.tools(Path(directory), calls)
            self_test(tools, action='analyze', positions=[{'source': 'fable-open-0017-abcdef0', 'game': 'loss-1', 'ply': 2}])
            for ref in ({'source': '/private/foreign.pgn', 'game': 'loss-1', 'ply': 1},
                        {'source': 'foreign-job', 'game': 'loss-1', 'ply': 1},
                        {'source': 'fable-open-0017-abcdef0', 'game': 'loss-1', 'ply': 1, 'fen': 'arbitrary'}):
                with self.assertRaises(ValueError):
                    self_test(tools, action='analyze', positions=[ref])
            self.assertEqual(len(calls), 1)
            (tools.queue / 'fable-open-0017-abcdef0.json').write_text(json.dumps({'provider': 'fable', 'sandbox': '/other-line'}))
            with self.assertRaisesRegex(ValueError, 'different author line'):
                self_test(tools, action='analyze', positions=[{'source': 'fable-open-0017-abcdef0', 'game': 'loss-1', 'ply': 2}])

    def test_invalid_requests_never_reach_the_callback(self):
        with tempfile.TemporaryDirectory() as directory:
            calls = []
            tools = self.tools(Path(directory), calls)
            for arguments in ({'games': 0}, {'threads': 9}, {'threads': True}, {'commit_a': '../foreign'},
                              {'commit_b': 'abcdef0'}):
                with self.assertRaises(ValueError):
                    self_test(tools, action='match', **{'commit_a': 'HEAD', 'stockfish_rung': 2000, **arguments})
            self.assertFalse(calls)

    def test_feedback_must_be_dev_and_remote_at_eight_threads(self):
        with tempfile.TemporaryDirectory() as directory:
            calls = []
            tools = self.tools(Path(directory), calls, {'book': 'heldout', 'backend': 'modal'})
            queued = self_test(tools, action='match', commit_a='HEAD', stockfish_rung=2000)
            with self.assertRaises(ValueError):
                self_test(tools, action='read_results', test_id=queued['test_id'])
            tools.self_test_read = lambda *args: {'result': {'book': 'dev', 'backend': 'local'}}
            with self.assertRaises(ValueError):
                self_test(tools, action='read_results', test_id=queued['test_id'])
            tools.self_test_read = lambda *args: {'result': {'book': 'dev', 'backend': 'modal', 'pgns': ['x' * 100] * 1000}}
            result = self_test(tools, action='read_results', test_id=queued['test_id'])
            self.assertGreater(result['pages'], 1)
            self.assertLess(len(json.dumps(result)), 11000)

    def test_no_total_game_limit_or_automatic_selection(self):
        with tempfile.TemporaryDirectory() as directory:
            calls = []
            tools = self.tools(Path(directory), calls)
            result = self_test(tools, action='match', commit_a='HEAD', stockfish_rung=2000, games=1000)
            self.assertEqual([r['games'] for r in calls], [400, 400, 200])
            self.assertEqual([r['first_pair'] for r in calls], [0, 0, 0])
            self.assertEqual({r['commit_a'] for r in calls}, {'a' * 40})
            self.assertEqual(json.loads(result['text'])['scheduled_games'], 1000)
            self_test(tools, action='match', commit_a='HEAD', stockfish_rung='sfskill:20@50000', games=2)
            self.assertEqual(calls[-1]['stockfish_rung'], 'sfskill:20@50000')

    def test_local_eligibility_is_checked_at_request_time(self):
        with tempfile.TemporaryDirectory() as directory:
            calls = []
            tools = self.tools(Path(directory), calls)
            with patch('transport.self_tests.os.getloadavg', return_value=(9.9, 9, 9)):
                self_test(tools, action='match', commit_a='HEAD', stockfish_rung=2000, threads=1)
                self.assertTrue(calls[-1]['local_allowed'])
                self.assertEqual(calls[-1]['local_nice'], 10)
                self_test(tools, action='match', commit_a='HEAD', stockfish_rung=2000, threads=8)
                self.assertFalse(calls[-1]['local_allowed'])
            with patch('transport.self_tests.os.getloadavg', return_value=(10, 10, 10)):
                self_test(tools, action='match', commit_a='HEAD', stockfish_rung=2000, threads=1)
                self.assertFalse(calls[-1]['local_allowed'])

    def test_schema_has_no_parameter_fitting_or_free_position_interface(self):
        schema = next(s['function']['parameters'] for s in OpenTools.schemas() if s['function']['name'] == 'self_test')
        self.assertFalse(schema['additionalProperties'])
        for forbidden in ('weights', 'fit', 'optimizer', 'trials', 'tune', 'fen', 'book', 'sandbox', 'provider'):
            self.assertNotIn(forbidden, schema['properties'])

    def test_flat_callback_results_are_checked_too(self):
        with tempfile.TemporaryDirectory() as directory:
            calls = []
            tools = self.tools(Path(directory), calls)
            queued = self_test(tools, action='match', commit_a='HEAD', stockfish_rung=2500)
            tools.self_test_read = lambda *args: {'status': 'done', 'book': 'dev', 'backend': 'modal', 'games': []}
            self.assertIn('done', self_test(tools, action='read_results', test_id=queued['test_id'])['text'])
            tools.self_test_read = lambda *args: {'status': 'done', 'book': 'heldout', 'backend': 'modal'}
            with self.assertRaises(ValueError):
                self_test(tools, action='read_results', test_id=queued['test_id'])

    def test_callback_can_use_local_after_load_falls_before_start(self):
        with tempfile.TemporaryDirectory() as directory:
            tools = self.tools(Path(directory), [], {'book': 'dev', 'backend': 'local'})
            with patch('transport.self_tests.os.getloadavg', return_value=(15, 15, 15)):
                queued = self_test(tools, action='match', commit_a='HEAD', stockfish_rung=2500, threads=1)
            self.assertIn('local', self_test(tools, action='read_results', test_id=queued['test_id'])['text'])
