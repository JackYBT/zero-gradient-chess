"""Offline equality verification; stop on the first score/move/node mismatch."""
from __future__ import annotations

import json
import os
import re
import selectors
import subprocess
import time

import chess

from common import ROOT, sha, write_json
from regen.regen import FIXED_FENS


def make_positions() -> list[str]:
    books = {}
    for path in sorted((ROOT / 'books').glob('*.epd')):
        books[path.name] = [' '.join(line.split()[:4] + ['0', '1']) for line in path.read_text().splitlines() if line.strip()]
    games, sources = [], []
    release = ROOT.parents[1]
    for name in ('neon', 'fable', 'astra'):
        entry = next((release/'authors'/name).iterdir())
        for path in sorted((entry/'rating-games').rglob('games.jsonl')):
            sources.append(dict(path=str(path.relative_to(release)), sha256=sha(path)))
            for line in path.read_text().splitlines():
                game = json.loads(line)
                board = chess.Board(game['fen'])
                for move in game['moves']:
                    games.append(board.fen())
                    board.push_uci(move)
                games.append(board.fen())
    unique = list(dict.fromkeys([*FIXED_FENS, *[f for v in books.values() for f in v], *games]))
    assert len(unique) >= 10000
    for fen in unique:
        assert chess.Board(fen).is_valid(), fen
    (ROOT/'positions-large.fen').write_text('\n'.join(unique)+'\n')
    search = books['heldout.epd']
    assert len(search) == len(set(search)) == 1000
    assert all(not chess.Board(f).is_game_over() for f in search)
    (ROOT/'positions-search.fen').write_text('\n'.join(search)+'\n')
    write_json(ROOT/'positions.json', dict(books={k:len(v) for k,v in books.items()}, game_rows=len(games),
               unique_total=len(unique), game_sources=sources, large_sha256=sha(ROOT/'positions-large.fen'),
               search_sha256=sha(ROOT/'positions-search.fen'),
               book_sources=[dict(path='harness/books/'+path.name,sha256=sha(path)) for path in sorted((ROOT/'books').glob('*.epd'))],
               audit433='Exact historical list not located; separately reconstructed suite is recorded in audit433-verification.json'))
    if os.environ.get('CHESS_ANALYSIS_QUICK') == '1':
        unique = unique[:64]
        (ROOT/'positions-large.fen').write_text('\n'.join(unique)+'\n')
        (ROOT/'positions-search.fen').write_text('\n'.join(search[:8])+'\n')
    return unique


def compile_astra_eval() -> None:
    source = '''#define main original_main
#include "engine.cpp"
#undef main
int main(){initBase();initBoardTables();initFastSliders();std::string line;while(std::getline(std::cin,line)){Pos p=fen(line);std::cout<<evaluate(p)<<"\\n";}return 0;}
'''
    (ROOT/'astra_eval.cpp').write_text(source)
    for variant in ('baseline', 'reduced'):
        directory = ROOT/variant/'astra'
        subprocess.run(['c++','-O3','-march=native','-std=c++17','-pthread','-I'+str(directory),str(ROOT/'astra_eval.cpp'),'-o',str(directory/'eval')],check=True)


def static_eval(name: str, variant: str, positions: list[str]) -> list[int]:
    directory = ROOT/variant/name
    if name == 'astra':
        command, text = [str(directory/'eval')], '\n'.join(positions)+'\n'
    else:
        command = [str(directory/'engine')]
        text = 'setoption name Threads value 1\n' + ''.join('position fen '+f+'\neval\n' for f in positions)+'quit\n'
    run = subprocess.run(command, cwd=directory, input=text, text=True, capture_output=True, check=True, timeout=300)
    (ROOT/'checks'/f'{name}-{variant}-eval-{len(positions)}.txt').write_text(run.stdout)
    if name=='astra':
        values = [int(x) for x in run.stdout.splitlines()]
    else:
        values = [int(m.group(1)) for m in re.finditer(r'^eval (-?\d+)', run.stdout, re.M)]
        if name=='fable':
            pairs = re.findall(r'^eval (-?\d+) scratch (-?\d+)', run.stdout, re.M)
            assert all(a==b for a,b in pairs), 'Fable incremental vs scratch mismatch'
    assert len(values)==len(positions), (name,variant,len(values),len(positions),run.stderr[:1000])
    return values


class Engine:
    def __init__(self, directory):
        self.proc = subprocess.Popen([str(directory/'engine')],cwd=directory,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL,text=True,bufsize=1)
        self.send('uci')
        self.read_until('uciok')
        self.send('setoption name Threads value 1\nsetoption name Hash value 16\nisready')
        self.read_until('readyok')

    def send(self, command: str) -> None:
        self.proc.stdin.write(command+'\n')
        self.proc.stdin.flush()

    def read_until(self, prefix: str) -> list[str]:
        lines = []
        # Every go has finite depth. The outer command supervisor owns timeout.
        while True:
            line = self.proc.stdout.readline()
            if not line:
                raise RuntimeError('Engine exited before '+prefix)
            lines.append(line.strip())
            if line.startswith(prefix):
                return lines

    def position(self, fen: str, depth: int) -> dict:
        self.send('ucinewgame\nposition fen '+fen+'\nisready')
        self.read_until('readyok')
        started = time.perf_counter()
        self.send(f'go depth {depth}')
        lines = self.read_until('bestmove')
        elapsed = time.perf_counter()-started
        infos = [line for line in lines if ' nodes ' in line]
        assert infos, lines
        info = infos[-1]
        nodes = int(re.search(r'\bnodes (\d+)',info)[1])
        got_depth = int(re.search(r'\bdepth (\d+)',info)[1])
        assert got_depth == depth, (depth, lines)
        best = lines[-1].split()[1]
        assert chess.Move.from_uci(best) in chess.Board(fen).legal_moves
        return dict(bestmove=best, nodes=nodes, depth=got_depth, seconds=elapsed, final_info=info)

    def close(self) -> None:
        self.send('quit')
        self.proc.wait(timeout=15)


def main() -> None:
    (ROOT/'checks').mkdir(exist_ok=True)
    positions = make_positions()
    print('static positions',len(positions),flush=True)
    compile_astra_eval()
    report = {}
    for name in ('neon','fable','astra'):
        first = static_eval(name,'baseline',positions)
        second = static_eval(name,'reduced',positions)
        bad = [i for i,(a,b) in enumerate(zip(first,second)) if a!=b]
        report[name] = dict(static_positions=len(positions),static_mismatches=len(bad),static_status='FAIL' if bad else 'PASS')
        write_json(ROOT/'verification.json',report)
        if bad:
            i=bad[0]
            write_json(ROOT/'MISMATCH.json',dict(net=name,kind='static',row=i,fen=positions[i],before=first[i],after=second[i]))
            raise SystemExit('STOP: static mismatch '+name)
        print(name,'static PASS',flush=True)
    search = (ROOT/'positions-search.fen').read_text().splitlines()
    depth=5
    for name in ('neon','fable','astra'):
        rows = {}
        for variant in ('baseline','reduced'):
            engine=Engine(ROOT/variant/name)
            rows[variant]=[]
            path=ROOT/'checks'/f'{name}-{variant}-search.jsonl'
            with path.open('w') as handle:
                for i,fen in enumerate(search):
                    row=engine.position(fen,depth)
                    row['row']=i
                    handle.write(json.dumps(row)+'\n')
                    handle.flush()
                    rows[variant].append(row)
                    if variant=='reduced':
                        before=rows['baseline'][i]
                        if any(before[k]!=row[k] for k in ('bestmove','nodes','depth')):
                            write_json(ROOT/'MISMATCH.json',dict(net=name,kind='search',row=i,fen=fen,before=before,after=row))
                            engine.close()
                            raise SystemExit('STOP: search mismatch '+name)
                    if (i+1)%100==0: print(name,variant,'search',i+1,flush=True)
            engine.close()
        report[name].update(search_status='PASS',search_positions=len(search),depth=depth,search_mismatches=0)
        for variant, data in rows.items():
            nodes=sum(r['nodes'] for r in data)
            seconds=sum(r['seconds'] for r in data)
            report[name][variant+'_performance']=dict(nodes=nodes,seconds=seconds,nps=nodes/seconds)
        write_json(ROOT/'verification.json',report)
    print('ALL EQUIVALENCE CHECKS PASS',flush=True)


if __name__=='__main__':
    main()
