"""Verify the public process-evidence projection without private raw logs."""
import hashlib
import json
import pathlib
import re

root = pathlib.Path(__file__).resolve().parent
blob = (root / 'process.json').read_bytes()
d = json.loads(blob)
sources = {s['source_id']: s for s in d['sources']}
assert len(sources) == len(d['sources'])
assert all(re.fullmatch('[0-9a-f]{64}', s['sha256']) for s in sources.values())
rows = d['feedback_missing']
assert len(rows) == 47
assert {r['round'] for r in rows} == set(range(6, 18))
assert all(r['result_design_audit_occurrences'] == 0 for r in rows)
counts = d['author_job_counts']
assert counts['author_jobs'] == 1295
assert sum(r['submitted'] for r in counts['by_author'].values()) == 1295
matches = d['match_request_sizes']
for author, summary in matches['summary'].items():
    selected = [r for r in matches['records'] if r['author'] == author]
    assert len(selected) == summary['request_count']
    assert len(selected) == counts['by_author'][author]['match']
    assert abs(sum(r['requested_games'] for r in selected) / len(selected)
               - summary['mean_requested_games']) < 1e-12
for r in d['feedback_repair']:
    if r['event'] == 'structured_feedback':
        assert all(a['pure_net_verdict'] == 'FAIL' and a['has_pure_net_reason']
                   for a in r['audit_records'])
def check_refs(obj):
    if isinstance(obj, dict):
        if 'source_id' in obj:
            assert obj['source_id'] in sources
        for v in obj.values():
            check_refs(v)
    elif isinstance(obj, list):
        for v in obj:
            check_refs(v)
check_refs(d)
for pattern in [r'/[A-Z][a-z]+/[^ /]+/',
                r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}', r'(?i)api[_-]?key\s*[:=]']:
    assert not re.search(pattern, blob.decode()), pattern
print(json.dumps({'status': 'PASS', 'feedback_results': len(rows),
                  'author_jobs': counts['author_jobs'],
                  'process_sha256': hashlib.sha256(blob).hexdigest(),
                  'limit': 'Checks projection arithmetic, references and selected privacy patterns; '
                           'does not independently authenticate undistributed original logs.'}, indent=2))
