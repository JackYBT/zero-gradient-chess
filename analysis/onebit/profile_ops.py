from common import ROOT,write_json
import shutil,subprocess,re,json
head='''#pragma once
#include <cstdint>
namespace OB {inline uint64_t ip=0,iv=0,fp=0,aa=0,edges=0;inline void reset(){ip=iv=fp=aa=edges=0;}}
'''
for net in ('neon','fable'):
 write_json(ROOT/f'operations-{net}.json', dict(status='INCOMPLETE'))
 d=ROOT/'profiles'/net;shutil.copytree(ROOT/'reduced'/net,d,dirs_exist_ok=True);(d/'counts.h').write_text(head)
 p=d/'binary_edges.h';s=p.read_text();s='#include "counts.h"\n'+s
 s=s.replace('unsigned start=0,end=0;','++OB::ip;unsigned start=0,end=0;')
 s=s.replace('for(unsigned i=start;i<end;i++){','OB::edges+=end-start;for(unsigned i=start;i<end;i++){')
 s=s.replace('return binary_product(1,route);','++OB::iv;auto v=binary_product(1,route);--OB::ip;return v;');p.write_text(s)
 source=(d/'engine.cpp').read_text()
 # Commands include a fresh counter boundary before each position construction.
 token='if (!(iss >> cmd)) continue;' if net=='neon' else 'ss >> cmd;'
 assert token in source
 source=source.replace(token,token+' if(cmd=="obreset"){OB::reset();continue;}')
 if net=='fable':
  source=source.replace('int v = (mg * g + eg * (24 - g)) / 24;','OB::aa+=2;int v = (mg * g + eg * (24 - g)) / 24;')
  a=source.index('            Position& p = workers[0]->pos;',source.index('} else if (cmd == "eval")'))
  b=source.index('        } else if (cmd == "speed")',a)
  source=source[:a]+'''auto bi=OB::ip,bv=OB::iv,bf=OB::fp,ba=OB::aa,be=OB::edges;
 int value=workers[0]->pos.evaluate();
 std::cout<<"eval "<<value<<" ops "<<OB::ip<<" "<<OB::iv<<" "<<OB::fp<<" "<<OB::aa<<" "<<OB::edges<<" before "<<bi<<" "<<bv<<" "<<bf<<" "<<ba<<" "<<be<<"\\n";
'''+source[b:]
 else:
  old='std::cout << "eval " << root_pos->evaluate() << std::endl;'
  new='''auto bi=OB::ip,bv=OB::iv,bf=OB::fp,ba=OB::aa,be=OB::edges;int value=root_pos->evaluate();
 std::cout<<"eval "<<value<<" ops "<<OB::ip<<" "<<OB::iv<<" "<<OB::fp<<" "<<OB::aa<<" "<<OB::edges<<" before "<<bi<<" "<<bv<<" "<<bf<<" "<<ba<<" "<<be<<"\\n";'''
  assert old in source;source=source.replace(old,new)
  p=d/'purenet_v21.hpp';s=p.read_text()
  # Counters sit before the original expressions, preserving float operation order.
  for old,n in [('mg_i0 += cnt * e.w0;',2),('mg_i0 += c * e.w0;',2),('mg_i1 += c * e.w0;',2),('mg += w3b_lin_w0[r] * cnt;',2),('mg += t.w0 * uv;',2),('float za = clamp01(g.ba +',2),('h4_mg += g.wmg * za;',3),('float h0 = clamp01(g0.ba +',4),('float h1 = clamp01(g1.ba +',4),('h4_mg  += g0.wmg * h0;',3),('h4_mg1 += g1.wmg * h1;',3),('h4_mg += g0.wmg * h0;',3),('h4_mg += W4_out[0][j] * hj;',3)]:
   assert old in s,old;s=s.replace(old,f'OB::fp+={n};'+old)
  # Single-statement sparse loops need braces to keep counters inside the loop.
  for old in ('dota += anz[k].val * u[anz[k].col];','dotb += bnz[k].val * u[bnz[k].col];'):
   assert old in s;s=s.replace(old,'{++OB::fp;'+old+'}')
  for old in ('float h0 = clamp01','float h1 = clamp01','const float hj = za * zb;'):
   s=s.replace(old,'++OB::aa;'+old)
  s=s.replace('int score_w = static_cast<int>','OB::aa+=3;int score_w = static_cast<int>')
  p.write_text(s)
 (d/'engine.cpp').write_text(source)
 subprocess.run(['c++','-O3','-march=native','-std=c++17','-pthread','engine.cpp','-o','profile'],cwd=d,check=True)
 print('PROFILE BUILT',net,flush=True)
 fens=(ROOT/'positions-large.fen').read_text().splitlines()
 commands='setoption name Threads value 1\n'+''.join('obreset\nposition fen '+f+'\neval\n' for f in fens)+'quit\n'
 run=subprocess.run([str(d/'profile')],cwd=d,input=commands,text=True,capture_output=True,check=True,timeout=600)
 (ROOT/'checks'/f'{net}-ops.txt').write_text(run.stdout)
 rows=re.findall(r'^eval (-?\d+) ops ([\d ]+) before ([\d ]+)$',run.stdout,re.M);assert len(rows)==len(fens),len(rows)
 expected=[int(x) for x in re.findall(r'^eval (-?\d+)',(ROOT/'checks'/f'{net}-baseline-eval-77723.txt').read_text(),re.M)]
 got=[int(x[0]) for x in rows]
 if len(expected)!=len(fens):
  raise RuntimeError(f'{net}: expected {len(fens)} baseline scores, got {len(expected)}')
 if got!=expected:
  i=next(i for i,(a,b) in enumerate(zip(got,expected)) if a!=b)
  write_json(ROOT/f'PROFILE-MISMATCH-{net}.json',dict(row=i,got=got[i],expected=expected[i]))
  raise RuntimeError(f'{net}: profile score mismatch at row {i}')
 cols=('integer_weight_products','integer_weight_additions','retained_weight_products','scalar_activation_products','binary_edge_terms')
 total=[list(map(int,x[1].split())) for x in rows];pre=[list(map(int,x[2].split())) for x in rows]
 def summarize(data):return {k:dict(mean=sum(x[j] for x in data)/len(data),min=min(x[j] for x in data),max=max(x[j] for x in data)) for j,k in enumerate(cols)}
 out=dict(status='PASS',positions=len(rows),full_position_plus_eval=summarize(total),eval_only=summarize([[a-b for a,b in zip(x,y)] for x,y in zip(total,pre)]),note='Source-level scalar operation counts including zero-weight lanes; no machine instruction-count claim. Integer products are replaced by binary terms; integer weighted additions were already additions.')
 write_json(ROOT/f'operations-{net}.json',out);print('PROFILE PASS',net,out['full_position_plus_eval'],flush=True)
