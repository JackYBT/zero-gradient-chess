from common import ROOT,write_json
import subprocess,re,json
write_json(ROOT/'neon-boolean-operations.json', dict(status='INCOMPLETE'))
p=ROOT/'profiles/neon/counts.h';s=p.read_text().replace('edges=0;','edges=0,masks=0;').replace('ip=iv=fp=aa=edges=0;','ip=iv=fp=aa=edges=masks=0;');p.write_text(s)
p=ROOT/'profiles/neon/purenet_v21.hpp';s=p.read_text()
s=s.replace('{ w_by2 |= (w_any & m);','{ ++OB::masks;w_by2 |= (w_any & m);').replace('{ b_by2 |= (b_any & m);','{ ++OB::masks;b_by2 |= (b_any & m);')
s=s.replace('int mc = p_popcnt(piece_mob & safe_bits','++OB::masks;int mc = p_popcnt(piece_mob & safe_bits');p.write_text(s)
p=ROOT/'profiles/neon/engine.cpp';s=p.read_text();old='<<be<<"\\n";';assert old in s;s=s.replace(old,'<<be<<" masks "<<OB::masks<<"\\n";');p.write_text(s)
d=ROOT/'profiles/neon';subprocess.run(['c++','-O3','-march=native','-std=c++17','-pthread','engine.cpp','-o','profile'],cwd=d,check=True)
fens=(ROOT/'positions-large.fen').read_text().splitlines();commands='setoption name Threads value 1\n'+''.join('obreset\nposition fen '+f+'\neval\n' for f in fens)+'quit\n'
r=subprocess.run([str(d/'profile')],cwd=d,input=commands,text=True,capture_output=True,check=True,timeout=300)
(ROOT/'checks/neon-boolean-ops.txt').write_text(r.stdout)
rows=re.findall(r'^eval (-?\d+) ops .* masks (\d+)$',r.stdout,re.M);assert len(rows)==len(fens)
expected=[int(v) for v in re.findall(r'^eval (-?\d+)',(ROOT/'checks/neon-baseline-eval-77723.txt').read_text(),re.M)]
assert [int(v) for v,m in rows]==expected
values=[int(m) for v,m in rows];result=dict(status='PASS',positions=len(values),mean=sum(values)/len(values),min=min(values),max=max(values),definition='Additional Boolean activation intersections: double-attack accumulation and mobility AND safe mask. Excludes affine-threshold bitwise implementation details and fixed routing-mask operations. Preserved, not scalar multiplication instructions.')
write_json(ROOT/'neon-boolean-operations.json',result);print(result)
