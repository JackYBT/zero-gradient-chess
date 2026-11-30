from common import ROOT,write_json,sha
from verify import static_eval,Engine
import json,subprocess,re
# Keep the existing integer-specialized float readout products untouched.
p=ROOT/'reduced/neon/purenet_v21.hpp';s=p.read_text();s=re.sub(r'binary_product\((cnt|c),e\.w([01])\)',r'\1 * e.w\2',s);p.write_text(s)
subprocess.run(['c++','-O3','-march=native','-std=c++17','-pthread','engine.cpp','-o','engine'],cwd=ROOT/'reduced/neon',check=True)
fens=(ROOT/'positions-large.fen').read_text().splitlines();search=(ROOT/'positions-search.fen').read_text().splitlines();report={}
for net in ('neon','fable'):
 print('STATIC',net,flush=True)
 before=static_eval(net,'baseline',fens);after=static_eval(net,'reduced',fens)
 bad=[i for i,(a,b) in enumerate(zip(before,after)) if a!=b]
 r=dict(static_positions=len(fens),static_mismatches=len(bad),static_status='FAIL' if bad else 'PASS',engine_sha256=sha(ROOT/'reduced'/net/'engine'))
 report[net]=r
 if bad:
  i=bad[0];write_json(ROOT/f'MISMATCH-{net}.json',dict(fen=fens[i],row=i,before=before[i],after=after[i]));write_json(ROOT/'integer-verification.json',report);continue
 print('STATIC PASS',net,flush=True)
 prior=[];failed=False
 for variant in ('baseline','reduced'):
  engine=Engine(ROOT/variant/net)
  with (ROOT/'checks'/f'{net}-{variant}-search.jsonl').open('w') as out:
   for i,fen in enumerate(search):
    row=engine.position(fen,5);row['row']=i;out.write(json.dumps(row)+'\n');out.flush()
    if variant=='baseline':prior.append(row)
    elif any(prior[i][k]!=row[k] for k in ('bestmove','nodes','depth')):
     write_json(ROOT/f'MISMATCH-{net}.json',dict(fen=fen,row=i,before=prior[i],after=row));failed=True;break
    if (i+1)%100==0:print(net,variant,i+1,flush=True)
  engine.close()
  if failed:break
 r.update(search_status='FAIL' if failed else 'PASS',search_positions=i+1,depth=5)
 write_json(ROOT/'integer-verification.json',report)
print('CHECKS COMPLETE',flush=True)

assert set(report) == {'neon', 'fable'}
assert all(r['static_status'] == 'PASS' and r.get('search_status') == 'PASS' for r in report.values()), report
