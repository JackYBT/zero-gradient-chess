"""OPEN author tools with operating-system filesystem and network restrictions."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import signal
import shlex
import subprocess
import sys
import tempfile
import time
from typing import Any

from .chess_backend import numerical_slot
from .weights import Limits


class OpenTools:
    def __init__(self, sandbox: Path, repository: Path, queue: Path, provider: str,
                 round_id: int, feedback: dict[str, Any] | None = None) -> None:
        self.sandbox, self.repository = sandbox.resolve(), repository.resolve()
        self.queue, self.provider, self.round_id = queue, provider, round_id
        self.author_model = 'unknown'
        self.sandbox.mkdir(parents=True, exist_ok=True)
        self.queue.mkdir(parents=True, exist_ok=True)
        self.limits, self.continuation, self.submitted = Limits.continuous(), True, False
        self.feedback = feedback or {'book': 'dev', 'message': 'No previous OPEN round.'}
        if self.feedback.get('book') != 'dev':
            raise ValueError('OPEN author feedback must be development-only')
        self._temporary = self.sandbox / '.tmp'
        self._temporary.mkdir(exist_ok=True)
        self.environment = {'PATH': str(Path(sys.executable).parent) + ':/usr/bin:/bin:/opt/homebrew/bin',
            'PYTHONPATH': str(self.repository), 'TMPDIR': str(self._temporary),
            'PYTHONDONTWRITEBYTECODE': '1', 'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': '/dev/null',
            'GIT_AUTHOR_NAME': provider, 'GIT_AUTHOR_EMAIL': 'author@invalid',
            'GIT_COMMITTER_NAME': provider, 'GIT_COMMITTER_EMAIL': 'author@invalid',
            **{name: '1' for name in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS',
                                      'VECLIB_MAXIMUM_THREADS', 'NUMEXPR_NUM_THREADS', 'TORCH_NUM_THREADS',
                                      'JAX_NUM_THREADS', 'TF_NUM_INTRAOP_THREADS', 'TF_NUM_INTEROP_THREADS')}}
        self.environment['XLA_FLAGS'] = '--xla_cpu_multi_thread_eigen=false intra_op_parallelism_threads=1'
        quote = json.dumps
        readable = [self.sandbox, self.repository, Path(sys.base_prefix), Path(sys.prefix), Path('/usr'),
                    Path('/bin'), Path('/sbin'), Path('/System'), Path('/Library'), Path('/opt/homebrew')]
        denied = [self.repository / name for name in ('.git', '.env', 'runs', 'controls', 'checkpoints',
                  'books/eval.epd', 'books/rounds.epd', 'books/heldout.epd', 'books/final.epd')]
        self.profile = '(version 1) (deny default) (deny network*) (allow process*) (allow sysctl-read) '
        self.profile += '(allow file-read-metadata) (allow file-map-executable) (allow file-read* (literal "/")) '
        self.profile += '(allow file-read* ' + ' '.join('(subpath ' + quote(str(path)) + ')' for path in readable) + ') '
        self.profile += '(deny file-read* ' + ' '.join('(subpath ' + quote(str(path)) + ')' for path in denied) + ') '
        self.profile += '(allow file-read* (literal "/dev/null") (literal "/dev/urandom") (literal "/private/etc/localtime")) '
        self.profile += '(allow file-write* (subpath ' + quote(str(self.sandbox)) + ') (literal "/dev/null")) '
        self.profile += '(deny process-exec (regex #".*/(stockfish|curl|wget|osascript|launchctl)([^/]*$)")) '
        self.profile += '(deny file-read* (regex #".*/(stockfish|.*\\.nnue)([^/]*$)")) '
        if not (self.sandbox / '.git').exists():
            result = self._execute(['/usr/bin/git', 'init', '-b', 'main'], seconds=15)
            if result['exit_code'] != 0:
                raise RuntimeError('The restricted author sandbox could not initialize git: ' + result.get('output', ''))

    def _path(self, path: str, *, writable: bool = False) -> Path:
        if not isinstance(path, str) or not path:
            raise ValueError('A relative path is required')
        if path.startswith('repo/') and not writable:
            result = (self.repository / path[5:]).resolve()
            if not result.is_relative_to(self.repository):
                raise ValueError('Path leaves the repository')
            relative = result.relative_to(self.repository)
            if any(part.startswith('.') for part in relative.parts) or relative.parts[0] in ('runs', 'controls', 'checkpoints'):
                raise ValueError('Private repository artifacts are unavailable')
            if relative.as_posix() in ('books/eval.epd', 'books/rounds.epd', 'books/heldout.epd', 'books/final.epd'):
                raise ValueError('Held-out openings are unavailable to authors')
            return result
        result = (self.sandbox / path).resolve()
        if not result.is_relative_to(self.sandbox):
            raise ValueError('Path leaves the author sandbox')
        return result

    def _execute(self, command: list[str], *, seconds: int) -> dict[str, Any]:
        with tempfile.TemporaryFile(dir=self._temporary) as capture:
            process = subprocess.Popen(['/usr/bin/nice', '-n', '10', '/usr/bin/sandbox-exec', '-p', self.profile,
                                        *command], cwd=self.sandbox, env=self.environment,
                                       stdout=capture, stderr=subprocess.STDOUT, start_new_session=True)
            deadline = time.monotonic() + seconds
            error = None
            try:
                while process.poll() is None:
                    if time.monotonic() > deadline:
                        error = 'Command exceeded its local wall-clock limit'
                        break
                    if os.fstat(capture.fileno()).st_size > 1000000:
                        error = 'Command exceeded its output limit'
                        break
                    time.sleep(.1)
            finally:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.wait()
            capture.seek(0)
            result = {'exit_code': process.returncode, 'output': capture.read(10000).decode(errors='replace')}
            if error:
                result['error'] = error
            return result

    def snapshot(self) -> str:
        for arguments in (['add', '-A', '--', '.', ':!.tmp'], ['-c', 'core.hooksPath=/dev/null', 'commit', '--allow-empty',
                                         '-m', f'author: record round {self.round_id} changes']):
            result = self._execute(['/usr/bin/git', *arguments], seconds=30)
            if result['exit_code'] != 0:
                raise ValueError('Could not record the author git history: ' + result.get('output', ''))
        result = self._execute(['/usr/bin/git', 'rev-parse', 'HEAD'], seconds=15)
        if result['exit_code'] != 0:
            raise ValueError('Could not identify the submitted git commit')
        return result['output'].strip()

    @numerical_slot
    def run_shell(self, command: str, seconds: int = 60) -> dict[str, Any]:
        if not isinstance(command, str) or len(command) > 30000 or type(seconds) is not int or not 1 <= seconds <= 300:
            raise ValueError('Supply a shell command and a timeout from 1 to 300 seconds')
        tokens = list(shlex.shlex(command, posix=True, punctuation_chars=True))
        if any(token in ('&', 'nohup', 'setsid', 'disown') for token in tokens):
            raise ValueError('Detached and background local jobs are not permitted')
        result = self._execute(['/bin/sh', '-c', command], seconds=seconds)
        result['commit'] = self.snapshot()
        return result

    def read_file(self, path: str, offset: int = 0, limit: int = 12000) -> dict[str, Any]:
        if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 12000:
            raise ValueError('Supply a bounded text page')
        data = self._path(path).read_bytes()
        return {'path': path, 'text': data[offset:offset + limit].decode(errors='replace'),
                'next_offset': offset + limit if offset + limit < len(data) else None}

    def write_file(self, path: str, content: str) -> dict[str, Any]:
        if not isinstance(content, str) or len(content.encode()) > 200000:
            raise ValueError('Write at most 200000 bytes per call')
        target = self._path(path, writable=True)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding='utf-8')
        return {'path': path, 'bytes': len(content.encode()), 'commit': self.snapshot()}

    def _own_development_result(self, ident, commit) -> dict | None:
        if not isinstance(ident, str) or not re.fullmatch(re.escape(self.provider) + r'-open-[0-9]+-[0-9a-f]+', ident) or not commit:
            return None
        request_path = self.queue / (ident + '.json')
        result_path = self.queue / 'results' / (ident + '.json')
        if not request_path.is_file() or not result_path.is_file():
            return None
        request = json.loads(request_path.read_text())
        if (request.get('commit') != commit or request.get('provider') != self.provider
                or Path(request.get('sandbox', '')).resolve() != self.sandbox.resolve()):
            return None
        result = json.loads(result_path.read_text())
        if (result.get('id') != ident or result.get('book') != 'dev'
                or result.get('commit') != commit or not result.get('lists')):
            return None
        # Do not let a delayed numeric rating replace a PURE NET failure.
        code_path = self.queue / 'audits' / (ident + '.json')
        design_path = self.queue / 'design-verdicts' / (ident + '.json')
        if code_path.is_file() and design_path.is_file():
            from .open_rounds import audit_feedback
            if audit_feedback(request, json.loads(code_path.read_text()), json.loads(design_path.read_text())):
                return None
        return result

    def refresh_feedback(self) -> bool:
        """Refresh own results, including coordinator-registered delayed rounds."""
        before = json.dumps(self.feedback, sort_keys=True)
        late = {item['id']: item for item in self.feedback.get('late_feedback', [])}
        current = self._own_development_result(self.feedback.get('id'), self.feedback.get('commit'))
        if current is not None:
            self.feedback = dict(current)
        # These private host references survive advancement to a newer round.
        # Authors cannot create them or choose arbitrary files or positions here.
        folder = self.queue.parent / 'author-feedback-updates' / self.sandbox.name
        for path in sorted(folder.glob('*.json')):
            ref = json.loads(path.read_text())
            result = self._own_development_result(ref.get('id'), ref.get('commit'))
            if result is not None and result['id'] != self.feedback.get('id'):
                late[result['id']] = result
        if late:
            self.feedback['late_feedback'] = list(late.values())
        return before != json.dumps(self.feedback, sort_keys=True)

    def read_feedback(self, page: int = 0) -> dict[str, Any]:
        if type(page) is not int or page < 0:
            raise ValueError('Page must be nonnegative')
        self.refresh_feedback()
        ident, commit = self.feedback.get('id'), self.feedback.get('commit')
        if isinstance(ident, str) and ident.startswith(self.provider + '-open-') and commit:
            code_path = self.queue / 'audits' / (ident + '.json')
            design_path = self.queue / 'design-verdicts' / (ident + '.json')
            if code_path.is_file() and design_path.is_file():
                from .open_rounds import audit_feedback
                failed = audit_feedback({'id': ident, 'commit': commit, 'evaluation_list': 'PURE NET'},
                                        json.loads(code_path.read_text()), json.loads(design_path.read_text()))
                if failed is not None:
                    self.feedback = failed
        text = json.dumps(self.feedback, ensure_ascii=True)
        pages = [text[index:index + 10000] for index in range(0, len(text), 10000)]
        if page >= len(pages):
            raise ValueError('Page outside development feedback')
        return {'book': 'dev', 'page': page, 'pages': len(pages), 'text': pages[page]}

    def self_test(self, **arguments) -> dict[str, Any]:
        from .self_tests import self_test
        return self_test(self, **arguments)

    def submit_open(self, command: list[str], network_parameters: int, search: str,
                    depth: str, summary: str, max_threads: int = 1,
                    language: str = 'Python', build: list[str] | None = None,
                    evaluation_list: str = 'PURE NET') -> dict[str, Any]:
        if not isinstance(command, list) or not command or any(not isinstance(item, str) for item in command):
            raise ValueError('Supply a UCI program command as an argument list')
        if any(str(self.sandbox) in item or str(self.repository) in item for item in command):
            raise ValueError('Program commands must use portable relative paths')
        entry = command[1] if command[0] in ('python', 'python3') and len(command) > 1 else command[0]
        if entry.startswith('-') or not self._path(entry).is_file():
            raise ValueError('The program entry point must be a file in your sandbox')
        if type(network_parameters) is not int or network_parameters < 0 or type(max_threads) is not int or not 1 <= max_threads <= 8:
            raise ValueError('Supply parameter count and a maximum thread count from 1 to 8')
        if not all(isinstance(item, str) and len(item) <= 2000 for item in (search, depth, summary)):
            raise ValueError('Supply brief search, depth and summary descriptions')
        if evaluation_list not in ('PURE NET', 'ANY-BUT-TRAINING'):
            raise ValueError('Choose PURE NET or ANY-BUT-TRAINING')
        if evaluation_list != 'PURE NET':
            raise ValueError('Any-but-training work is paused. Submit PURE NET only.')
        manifest = {'name': self.provider.capitalize() + ' OPEN', 'command': command,
                    'language': language, 'search': search, 'parameters': network_parameters,
                    'max_threads': max_threads, 'evaluation_list': evaluation_list}
        if build:
            manifest['build'] = build
        (self.sandbox / 'engine.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
        commit = self.snapshot()
        ident = f'{self.provider}-open-{self.round_id:04d}-{commit[:12]}'
        archive = self._path('.tmp/' + ident + '.tar', writable=True)
        result = self._execute(['/usr/bin/git', 'archive', '--format=tar', '--output=' + str(archive), commit], seconds=30)
        if result['exit_code'] != 0:
            raise ValueError('Could not archive the exact submitted commit')
        programs = self.queue / 'programs'
        programs.mkdir(exist_ok=True)
        bundle = programs / (ident + '.tar')
        bundle.write_bytes(archive.read_bytes())
        submission = {'id': ident, 'track': 'OPEN', 'provider': self.provider, 'round': self.round_id,
            'sandbox': str(self.sandbox), 'commit': commit, 'command': command,
            'network_parameters': network_parameters, 'search': search, 'depth': depth,
            'evaluation_list': evaluation_list, 'author_model': self.author_model,
            'summary': summary, 'max_threads': max_threads, 'time_control': '10+0.1',
            'language': language, **({'build': build} if build else {}),
            'bundle': str(bundle),
            'rating_lists': ['1-CPU', 'multi-CPU'], 'audit_required': True, 'api_usd': getattr(self, 'api_usd', 0.0)}
        (self.queue / (ident + '.json')).write_text(json.dumps(submission, indent=2), encoding='utf-8')
        self.submitted = True
        return {'submitted': True, 'id': ident, 'commit': commit, 'state': 'queued for code audit'}

    def dispatch(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if self.submitted:
            raise ValueError('The author round is closed')
        if name not in ('run_shell', 'read_file', 'write_file', 'read_feedback', 'self_test', 'submit_open'):
            raise ValueError('Tool is not exposed')
        try:
            return getattr(self, name)(**arguments)
        except OSError as exc:
            raise ValueError('File operation failed: ' + (exc.strerror or type(exc).__name__)) from exc

    @staticmethod
    def schemas() -> list[dict[str, Any]]:
        string, integer = {'type': 'string'}, {'type': 'integer'}
        rows = [
            ('run_shell', 'Run code in your network-disabled sandbox. Local experiments use one thread and nice 10.',
             {'command': string, 'seconds': integer}, ['command']),
            ('read_file', 'Read a text page in your sandbox, or permitted repository source with a repo/ prefix.',
             {'path': string, 'offset': integer, 'limit': integer}, ['path']),
            ('write_file', 'Write your own program source or data inside your sandbox and record it in git.',
             {'path': string, 'content': string}, ['path', 'content']),
            ('read_feedback', 'Read your previous development ratings and lost-game PGNs.', {'page': integer}, []),
            ('self_test', 'Queue own-commit games or Stockfish analysis of own played development positions. '
             'Returns results only. Match needs commit_a and exactly one of commit_b, entry_b or stockfish_rung, games and threads. '
             'entry_b is your own submitted entry from either of your lines. '
             'Analyze uses positions with source (own entry or test job id), game and ply. '
             'Poll with read_results and test_id. Eight-thread games use Modal. '
             'One-thread jobs may use local CPU below load ten. Odd game requests round up to a paired total.',
             {'action': {'type': 'string', 'enum': ['match', 'analyze', 'read_results']},
              'commit_a': string, 'commit_b': string, 'entry_b': string, 'stockfish_rung': {'type': ['integer', 'string']}, 'games': integer,
              'threads': integer, 'test_id': string, 'page': integer,
              'positions': {'type': 'array', 'items': {'type': 'object',
                   'properties': {'source': string, 'game': string, 'ply': integer},
                   'required': ['source', 'game', 'ply'], 'additionalProperties': False}}}, ['action']),
            ('submit_open', 'Submit a UCI program and weights for code audit before rating.',
             {'command': {'type': 'array', 'items': string}, 'network_parameters': integer,
              'search': string, 'depth': string, 'summary': string, 'max_threads': integer,
              'language': string, 'evaluation_list': {'type': 'string', 'enum': ['PURE NET', 'ANY-BUT-TRAINING']}, 'build': {'type': 'array', 'items': string}},
             ['command', 'network_parameters', 'search', 'depth', 'summary']),
        ]
        return [{'type': 'function', 'function': {'name': name, 'description': description,
                'parameters': {'type': 'object', 'properties': properties, 'required': required,
                               'additionalProperties': False}}}
                for name, description, properties, required in rows]
