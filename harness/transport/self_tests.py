"""Results-only asynchronous author experiments through the trusted harness."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import time


def _commit(tools, ref: str) -> str:
    if not isinstance(ref, str) or not re.fullmatch(r'(?:[0-9a-fA-F]{7,40}|HEAD)', ref):
        raise ValueError('Use an own commit SHA or HEAD.')
    result = tools._execute(['/usr/bin/git', 'rev-parse', '--verify', ref + '^{commit}'], seconds=15)
    if result['exit_code'] != 0:
        raise ValueError('The requested commit is absent from your own git history.')
    return result['output'].strip()


def _path(root: Path, ident: str) -> Path:
    if not isinstance(ident, str) or not re.fullmatch(r'test-[0-9]+', ident):
        raise ValueError('Use a test_id returned by your own self_test call.')
    path = root / (ident + '.json')
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError('Result leaves the author line.')
    return path


def _positions(tools, root: Path, positions: list[dict]) -> list[dict]:
    own_jobs = set()
    for path in root.glob('test-*.json'):
        own_jobs.update(json.loads(path.read_text()).get('job_ids', []))
    for ref in positions:
        if not isinstance(ref, dict) or set(ref) != {'source', 'game', 'ply'}:
            raise ValueError('A position needs source, game and ply from an own development game.')
        source, game, ply = ref['source'], ref['game'], ref['ply']
        if not isinstance(game, str) or '/' in game or '..' in game or type(ply) is not int or ply < 0:
            raise ValueError('Supply a played game id and nonnegative ply.')
        if source in own_jobs:
            continue
        if not isinstance(source, str) or not re.fullmatch(re.escape(tools.provider) + r'-open-[0-9]+-[0-9a-f]+', source):
            raise ValueError('Use an own entry or own self-test job id, not a free FEN or file path.')
        request_path = tools.queue / (source + '.json')
        if not request_path.is_file():
            raise ValueError('The own entry is unavailable.')
        request = json.loads(request_path.read_text())
        if request.get('provider') != tools.provider or Path(request.get('sandbox', '')).resolve() != tools.sandbox.resolve():
            raise ValueError('The position belongs to a different author line.')
    return positions


def _backends(tools):
    submit = getattr(tools, 'self_test_submit', None)
    read = getattr(tools, 'self_test_read', None)
    if submit is None or read is None:
        try:
            from tools.self_test import submit, read
        except ImportError as error:
            raise ValueError('The harness self-test callback is being installed. Retry after its live notice.') from error
    return submit, read


def self_test(tools, *, action: str, commit_a: str | None = None, commit_b: str | None = None,
              stockfish_rung: int | str | None = None, entry_b: str | None = None,
              games: int = 2, threads: int = 8,
              positions: list[dict] | None = None, test_id: str | None = None, page: int = 0) -> dict:
    session = tools.queue.resolve().parent
    root = session / 'self-test-results' / tools.sandbox.name
    root.mkdir(parents=True, exist_ok=True)
    if type(page) is not int or page < 0:
        raise ValueError('Page must be nonnegative.')
    if action == 'read_results':
        if not test_id:
            raise ValueError('Supply a previous test_id.')
        manifest = json.loads(_path(root, test_id).read_text())
        _, read = _backends(tools)
        jobs = [read(session, tools.provider, ident) for ident in manifest['job_ids']]
        for request, job in zip(manifest['requests'], jobs):
            result = job.get('result', job if job.get('status') in ('done', 'complete') else None)
            if result is not None:
                # The trusted callback checks load when work starts, which may be
                # later than submission. Eight-thread matches always stay remote.
                allowed = ('modal', 'local') if request['threads'] == 1 else ('modal',)
                if result.get('book') != 'dev' or result.get('backend') not in allowed:
                    raise ValueError('Self-test feedback must use development data and eligible compute.')
        payload = {**manifest, 'jobs': jobs}
    else:
        if action not in ('match', 'analyze'):
            raise ValueError('Choose match, analyze or read_results.')
        if type(threads) is not int or not 1 <= threads <= 8:
            raise ValueError('Choose one to eight threads.')
        if action == 'analyze':
            threads = 1  # The harness analysis callback fixes Stockfish analysis to one thread.
        load = os.getloadavg()[0]
        request = {'action': action, 'provider': tools.provider, 'line': tools.sandbox.name,
                   'sandbox': str(tools.sandbox), 'threads': threads, 'book': 'dev',
                   'local_allowed': threads == 1 and load < 10, 'load_1m_before': load,
                   'local_nice': 10, 'local_thread_limit': 1,
                   'local_environment': {name: '1' for name in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS',
                       'MKL_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS', 'NUMEXPR_NUM_THREADS', 'TORCH_NUM_THREADS',
                       'JAX_NUM_THREADS', 'TF_NUM_INTRAOP_THREADS', 'TF_NUM_INTEROP_THREADS')}}
        request['local_environment']['XLA_FLAGS'] = '--xla_cpu_multi_thread_eigen=false intra_op_parallelism_threads=1'
        if action == 'match':
            if type(games) is not int or games < 1:
                raise ValueError('Games must be a positive integer.')
            if not commit_a or sum(value is not None for value in (commit_b, entry_b, stockfish_rung)) != 1:
                raise ValueError('Supply commit_a and exactly one of commit_b, entry_b or stockfish_rung.')
            if entry_b is not None:
                if not isinstance(entry_b, str) or not re.fullmatch(
                        re.escape(tools.provider) + r'-open-[0-9]{4}-[0-9a-f]+', entry_b):
                    raise ValueError('Use one of your own submitted entry ids for entry_b.')
            if stockfish_rung is not None:
                valid = type(stockfish_rung) is int and stockfish_rung > 0
                valid = valid or isinstance(stockfish_rung, str) and bool(re.fullmatch(r'sf:[0-9]{3,4}|sfskill:[0-9]{1,2}(?:@[0-9]{1,7})?', stockfish_rung))
                if not valid:
                    raise ValueError('Use a Stockfish Elo number, sf:Elo, sfskill:level or sfskill:level@nodes.')
            request['commit_a'] = _commit(tools, commit_a)
            if commit_b:
                request['commit_b'] = _commit(tools, commit_b)
            elif entry_b is not None:
                request['entry_b'] = entry_b
            else:
                request['stockfish_rung'] = stockfish_rung
            scheduled = games + games % 2
            requests = []
            for offset in range(0, scheduled, 400):
                requests.append({**request, 'games': min(400, scheduled - offset), 'first_pair': (offset // 2) % 200})
        else:
            if not positions:
                raise ValueError('Choose positions from your own played development games.')
            request['positions'] = _positions(tools, root, positions)
            requests = [{**request, 'positions': request['positions'][i:i + 50]}
                        for i in range(0, len(request['positions']), 50)]
            scheduled = 0
        test_id = 'test-' + str(time.time_ns())
        manifest = {'test_id': test_id, 'book': 'dev', 'action': action, 'line': tools.sandbox.name,
                    'requested_games': games if action == 'match' else 0, 'scheduled_games': scheduled,
                    'requests': requests, 'job_ids': []}
        submit, _ = _backends(tools)
        for request in requests:
            try:
                reply = submit(session, request)
            except Exception as error:
                manifest['submission_error'] = type(error).__name__ + ': ' + str(error)[:500]
                _path(root, test_id).write_text(json.dumps(manifest) + '\n')
                raise ValueError('Self-test submission stopped. Recover submitted jobs with test_id ' + test_id) from error
            ident = reply if isinstance(reply, str) else reply.get('job_id', reply.get('id'))
            if not isinstance(ident, str) or not ident:
                raise ValueError('The harness did not return a self-test job id.')
            manifest['job_ids'].append(ident)
            _path(root, test_id).write_text(json.dumps(manifest) + '\n')
        payload = {**manifest, 'status': 'queued'}
    # Paths and environment are host-side audit context, not author result fields.
    public = {key: value for key, value in payload.items() if key != 'requests'}
    text = json.dumps(public, ensure_ascii=True)
    pages = [text[i:i + 10000] for i in range(0, len(text), 10000)]
    if page >= len(pages):
        raise ValueError('Page outside the self-test result.')
    return {'test_id': test_id, 'book': 'dev', 'page': page, 'pages': len(pages), 'text': pages[page]}
