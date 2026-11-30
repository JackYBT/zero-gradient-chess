"""The real author sandbox can run code while denying private files and network."""
from pathlib import Path
import json
import socket
import sys
import tempfile
import unittest

from .open_tools import OpenTools


class OpenTests(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "darwin", "requires the macOS sandbox-exec integration")
    def test_real_filesystem_network_and_git_boundaries(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repository = root / 'repository'
            (repository / 'books').mkdir(parents=True)
            (repository / 'books/final.epd').write_text('reserved sentinel')
            private = root / 'private.txt'
            private.write_text('private sentinel')
            tools = OpenTools(root / 'author', repository, root / 'queue', 'test', 1)
            self.assertEqual(tools._execute([sys.executable, '-c', 'print("ready")'], seconds=5)['exit_code'], 0)
            self.assertNotEqual(tools._execute(['/bin/cat', str(private)], seconds=5)['exit_code'], 0)
            self.assertNotEqual(tools._execute(['/bin/cat', str(repository / 'books/final.epd')], seconds=5)['exit_code'], 0)
            with socket.socket() as server:
                server.bind(('127.0.0.1', 0))
                server.listen()
                port = server.getsockname()[1]
                result = tools._execute([sys.executable, '-c',
                    f'import socket; socket.create_connection(("127.0.0.1", {port}), timeout=1)'], seconds=5)
                self.assertNotEqual(result['exit_code'], 0)
                self.assertIn('PermissionError', result['output'])
            tools.write_file('program.py', 'print("uciok")\n')
            tools.author_model = 'gemini-3.8-flash-high'
            with self.assertRaises(ValueError):
                tools.dispatch('read_file', {'path': 'missing.py'})
            submission = tools.submit_open(['python3', 'program.py'], 0, 'test only', '0', 'Sandbox test.', 1)
            self.assertEqual(submission['state'], 'queued for code audit')
            self.assertEqual(json.loads((root / 'queue' / (submission['id'] + '.json')).read_text())['evaluation_list'], 'PURE NET')
            self.assertEqual(json.loads((root / 'queue' / (submission['id'] + '.json')).read_text())['author_model'],
                             'gemini-3.8-flash-high')
            tools.submitted = False
            with self.assertRaisesRegex(ValueError, 'paused'):
                tools.submit_open(['python3', 'program.py'], 0, 'test only', '0', 'Own classical evaluator.', evaluation_list='ANY-BUT-TRAINING')
            with self.assertRaises(ValueError):
                tools.submit_open(['python3', 'program.py'], 0, 'test', '0', 'bad list', evaluation_list='OTHER')
            self.assertTrue((root / 'queue/programs' / (submission['id'] + '.tar')).exists())
            with self.assertRaises(ValueError):
                tools.read_file('../private.txt')

class BestListTests(unittest.TestCase):
    def test_each_evaluation_list_keeps_its_own_best(self):
        from .open_rounds import record_best
        state = {'best': {}}
        for kind, elo, ident in [('PURE NET', 2200, 'p1'), ('ANY-BUT-TRAINING', 2800, 'a1'),
                                 ('PURE NET', 2400, 'p2'), ('ANY-BUT-TRAINING', 2700, 'a2')]:
            record_best(state, {'id': ident, 'commit': ident, 'evaluation_list': kind},
                        '1-CPU', {'estimate': {'elo': elo, 'low': elo - 50, 'high': elo + 50}})
        bests = state['best_by_evaluation_list']
        self.assertEqual(bests['PURE NET']['1-CPU']['id'], 'p2')
        self.assertEqual(bests['ANY-BUT-TRAINING']['1-CPU']['id'], 'a1')


if __name__ == '__main__':
    unittest.main()
