from __future__ import annotations

import json
import statistics

from common import ROOT, write_json
from verify import Engine


def main() -> None:
    fens = (ROOT/'positions-search.fen').read_text().splitlines()[:100]
    report = {}
    for name in ('neon', 'fable', 'astra'):
        reference, passes = None, []
        for repeat, variant in enumerate(('baseline','reduced','reduced','baseline')):
            engine = Engine(ROOT/variant/name)
            rows=[]
            for i, fen in enumerate(fens):
                row=engine.position(fen,8)
                rows.append(row)
                if reference is not None:
                    before=reference[i]
                    if any(before[k]!=row[k] for k in ('bestmove','nodes','depth')):
                        write_json(ROOT/'MISMATCH.json',dict(net=name,kind='benchmark',row=i,fen=fen,before=before,after=row))
                        engine.close()
                        raise SystemExit('STOP: benchmark mismatch '+name)
            engine.close()
            if reference is None: reference=rows
            seconds=sum(r['seconds'] for r in rows)
            nodes=sum(r['nodes'] for r in rows)
            passes.append(dict(variant=variant,seconds=seconds,nodes=nodes,nps=nodes/seconds))
            write_json(ROOT/'checks'/f'{name}-benchmark-{repeat}.json',rows)
            print(name,repeat,variant,round(nodes/seconds),'nps',flush=True)
        report[name]=dict(depth=8,positions=100,order='baseline, reduced, reduced, baseline',passes=passes)
        for variant in ('baseline','reduced'):
            rates=[p['nps'] for p in passes if p['variant']==variant]
            report[name][variant]=dict(nps=statistics.mean(rates),low=min(rates),high=max(rates))
        report[name]['speed_ratio']=report[name]['reduced']['nps']/report[name]['baseline']['nps']
        write_json(ROOT/'benchmark.json',report)
    print('BENCHMARK PASS',flush=True)


if __name__=='__main__':main()
