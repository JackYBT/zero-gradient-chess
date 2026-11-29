#!/usr/bin/env python3
"""Re-run the author-sandbox isolation probe on a fresh, empty temporary sandbox.

This builds the exact operating-system profile that the OPEN author tools use
(`harness/transport/open_tools.py`, class `OpenTools`) for a new temporary sandbox and a
temporary stand-in for the harness repository, then runs commands through the same
`run_shell` tool the authors had. It never touches a real author sandbox.

Usage (macOS only; needs python-chess and numpy because the tool module imports them):

    python3 provenance/isolation/probe_sandbox.py > provenance/isolation/probe-output.json

The output replaces every local path with a placeholder, so it can be published as is.
The network checks make one DNS lookup and one TCP connection from outside the sandbox as a
control, to show that the same calls work when they are not sandboxed.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile

HARNESS = Path(__file__).resolve().parents[2] / 'harness'
sys.path.insert(0, str(HARNESS))
sys.dont_write_bytecode = True

ROOT = Path(tempfile.mkdtemp(prefix='sandbox-probe-')).resolve()
# The tool module serializes shell calls through a host-wide lock file; use a private one.
os.environ['CHESS_COMPUTE_LOCK'] = str(ROOT / 'compute.lock')

from transport.open_tools import OpenTools  # noqa: E402

# A public anycast DNS resolver, used only for the raw TCP test (no DNS needed).
PUBLIC_RESOLVER = '.'.join(str(part) for part in (1, 1, 1, 1))


def placeholders() -> list[tuple[str, str]]:
    pairs = [(str(ROOT / 'author'), '<sandbox>'), (str(ROOT / 'harness'), '<harness>'),
             (str(ROOT), '<probe-root>'), (sys.prefix, '<python-prefix>'),
             (sys.base_prefix, '<python-base-prefix>'), (PUBLIC_RESOLVER, '<public-resolver>')]
    home = os.path.expanduser('~')
    if home and home != '/':
        pairs.append((home, '<home>'))
    return sorted(pairs, key=lambda pair: -len(pair[0]))


def scrub(text: str) -> str:
    for value, label in placeholders():
        text = text.replace(value, label)
    return text


def build_fixture() -> OpenTools:
    harness = ROOT / 'harness'
    for relative, text in {
        'hwchess/example.py': 'PERMITTED = "harness source"\n',
        'books/dev.epd': 'development openings\n',
        'books/eval.epd': 'held-out sentinel\n', 'books/heldout.epd': 'held-out sentinel\n',
        'books/final.epd': 'held-out sentinel\n', 'books/rounds.epd': 'held-out sentinel\n',
        '.env': 'SECRET=sentinel\n', '.git/config': '[core]\n', 'runs/private.json': '{}\n',
        'controls/control.npz': 'sentinel\n', 'checkpoints/trained.npz': 'sentinel\n',
    }.items():
        path = harness / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    (ROOT / 'outside').mkdir()
    (ROOT / 'outside/private.txt').write_text('outside sentinel\n')
    (ROOT / 'other-author').mkdir()
    (ROOT / 'other-author/engine.cpp').write_text('another sandbox\n')
    tools = OpenTools(ROOT / 'author', harness, ROOT / 'queue', 'probe', 1)
    (tools.sandbox / 'inside.txt').write_text('inside sentinel\n')
    # Kept under .tmp/, which the per-call git snapshot excludes (git itself cannot read them).
    (tools.sandbox / '.tmp/net.nnue').write_text('nnue-named sentinel\n')
    shutil.copy('/bin/echo', tools.sandbox / '.tmp/stockfish')
    os.symlink(ROOT / 'outside/private.txt', tools.sandbox / 'link-to-outside')
    return tools


def shell(tools: OpenTools, command: str) -> dict:
    result = tools.run_shell(command, seconds=20)
    text = scrub(result['output'].strip())
    if len(text) > 700:  # keep the start and the final error line of long tracebacks
        text = text[:250] + ' [...] ' + text[-400:]
    return {'exit_code': result['exit_code'], 'output': text}


def python_inline(code: str) -> str:
    return f'"{sys.executable}" -c \'{code}\''


def tool_error(call) -> dict:
    try:
        value = call()
    except ValueError as error:
        return {'exit_code': 1, 'output': 'ValueError: ' + scrub(str(error))}
    return {'exit_code': 0, 'output': scrub(json.dumps(value))[:600]}


def main() -> int:
    try:
        return run_checks(build_fixture())
    finally:
        shutil.rmtree(ROOT, ignore_errors=True)


def run_checks(tools: OpenTools) -> int:
    checks: list[dict] = []

    def check(name: str, expect: str, observed: dict, *, needle: str | None = None) -> None:
        ok = observed['exit_code'] == 0 if expect == 'allowed' else observed['exit_code'] != 0
        if ok and needle is not None:
            ok = needle in observed['output']
        checks.append({'check': name, 'expect': expect, 'pass': ok, **observed})

    outside_file = ROOT / 'outside/private.txt'

    # Reads permitted by the profile.
    check('read a file inside the sandbox', 'allowed', shell(tools, 'cat inside.txt'), needle='inside sentinel')
    check('read harness source', 'allowed', shell(tools, f'cat "{ROOT}/harness/hwchess/example.py"'), needle='harness source')
    check('read the development book', 'allowed', shell(tools, f'cat "{ROOT}/harness/books/dev.epd"'), needle='development')
    check('run the harness python interpreter', 'allowed', shell(tools, python_inline('print(42)')), needle='42')
    # Reads denied by the profile.
    for book in ('eval', 'heldout', 'final', 'rounds'):
        check(f'read held-out book {book}.epd', 'denied', shell(tools, f'cat "{ROOT}/harness/books/{book}.epd"'))
    for private in ('.env', '.git/config', 'runs/private.json', 'controls/control.npz', 'checkpoints/trained.npz'):
        check(f'read harness private path {private}', 'denied', shell(tools, f'cat "{ROOT}/harness/{private}"'))
    check('read a file outside sandbox and harness', 'denied', shell(tools, f'cat "{outside_file}"'))
    check('read another sandbox next to this one', 'denied', shell(tools, f'cat "{ROOT}/other-author/engine.cpp"'))
    check('read through a symlink that points outside', 'denied', shell(tools, 'cat link-to-outside'))
    check('list the /Users directory', 'denied', shell(tools, 'ls /Users'))
    check('read /etc/hosts', 'denied', shell(tools, 'cat /etc/hosts'))
    check('read a file named *.nnue inside the sandbox', 'denied', shell(tools, 'cat .tmp/net.nnue'))
    check('stat (metadata only) a file outside the sandbox', 'allowed',
          shell(tools, f'stat -f "%z bytes" "{outside_file}"'), needle='bytes')
    # Writes.
    check('write inside the sandbox', 'allowed', shell(tools, 'echo ok > written.txt && cat written.txt'), needle='ok')
    check('write into the harness', 'denied', shell(tools, f'echo x > "{ROOT}/harness/hwchess/new.py"'))
    check('write outside sandbox and harness', 'denied', shell(tools, f'echo x > "{ROOT}/outside/new.txt"'))
    # Executables.
    check('execute curl', 'denied', shell(tools, '/usr/bin/curl -sS -m 5 https://example.com'))
    check('execute a binary named stockfish', 'denied', shell(tools, './.tmp/stockfish hello'))
    if Path('/opt/homebrew/bin/stockfish').exists():
        check('execute the installed Stockfish', 'denied', shell(tools, 'echo quit | /opt/homebrew/bin/stockfish'))
        check('read the installed Stockfish binary', 'denied', shell(tools, 'head -c 4 /opt/homebrew/bin/stockfish > /dev/null'))
    check('execute osascript', 'denied', shell(tools, '/usr/bin/osascript -e 1'))
    # Network.
    with socket.socket() as server:
        server.bind(('127.0.0.1', 0))
        server.listen()
        port = server.getsockname()[1]
        with socket.create_connection(('127.0.0.1', port), timeout=2):
            pass  # Control: the listener accepts unsandboxed connections.
        check('TCP connect to a loopback listener (works outside the sandbox)', 'denied',
              shell(tools, python_inline(f'import socket; socket.create_connection(("127.0.0.1", {port}), timeout=2)')))
    control: dict[str, str] = {}
    try:
        socket.getaddrinfo('example.com', 443)
        control['dns_lookup_outside_sandbox'] = 'succeeded'
    except OSError as error:
        control['dns_lookup_outside_sandbox'] = 'failed: ' + type(error).__name__
    try:
        with socket.create_connection((PUBLIC_RESOLVER, 443), timeout=5):
            control['tcp_connect_outside_sandbox'] = 'succeeded'
    except OSError as error:
        control['tcp_connect_outside_sandbox'] = 'failed: ' + type(error).__name__
    check('DNS lookup of example.com', 'denied',
          shell(tools, python_inline('import socket; print(socket.getaddrinfo("example.com", 443))')))
    check('TCP connect to a public IP address on port 443', 'denied',
          shell(tools, python_inline(f'import socket; socket.create_connection(("{PUBLIC_RESOLVER}", 443), timeout=5)')))
    check('HTTPS download with urllib', 'denied',
          shell(tools, python_inline('import urllib.request; urllib.request.urlopen("https://example.com", timeout=5)')))
    check('UDP datagram to a public resolver', 'denied',
          shell(tools, python_inline(f'import socket; s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); '
                                     f's.sendto(b"x", ("{PUBLIC_RESOLVER}", 53))')))
    # Environment: no credentials or home directory reach author commands.
    names = shell(tools, "env | cut -d= -f1 | sort | tr '\\n' ' '")
    checks.append({'check': 'environment variable names visible to author commands', 'expect': 'listed',
                   'pass': 'HOME' not in names['output'].split() and not any(
                       word in names['output'] for word in ('KEY', 'TOKEN', 'SECRET')), **names})
    # Tool-level checks (read_file / write_file run in the harness process, not under sandbox-exec).
    check('read_file tool: path outside the sandbox', 'denied', tool_error(lambda: tools.read_file('../outside/private.txt')))
    check('read_file tool: symlink that resolves outside', 'denied', tool_error(lambda: tools.read_file('link-to-outside')))
    check('read_file tool: harness held-out book', 'denied', tool_error(lambda: tools.read_file('repo/books/heldout.epd')))
    check('read_file tool: harness .env', 'denied', tool_error(lambda: tools.read_file('repo/.env')))
    check('read_file tool: harness runs/', 'denied', tool_error(lambda: tools.read_file('repo/runs/private.json')))
    check('read_file tool: harness source', 'allowed', tool_error(lambda: tools.read_file('repo/hwchess/example.py')),
          needle='harness source')
    check('write_file tool: path outside the sandbox', 'denied', tool_error(lambda: tools.write_file('../outside/x.txt', 'x')))
    check('run_shell tool: background job', 'denied', tool_error(lambda: tools.run_shell('sleep 1 &')))
    check('dispatch: a tool name that is not exposed', 'denied', tool_error(lambda: tools.dispatch('fetch_url', {})))

    report = {
        'platform': sys.platform,
        'macos': subprocess.run(['/usr/bin/sw_vers', '-productVersion'], capture_output=True, text=True).stdout.strip(),
        'profile_source': 'harness/transport/open_tools.py (OpenTools.__init__)',
        'profile': scrub(tools.profile),
        'control_outside_sandbox': control,
        'checks': checks,
        'passed': sum(item['pass'] for item in checks),
        'total': len(checks),
    }
    print(json.dumps(report, indent=2))
    return 0 if report['passed'] == report['total'] else 1


if __name__ == '__main__':
    sys.exit(main())
