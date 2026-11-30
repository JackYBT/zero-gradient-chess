from pathlib import Path
import shutil, subprocess, json, os
from common import ROOT,np,write_json,sha
from verify import static_eval
# Run with bounded numerical threads; see README.md.
# Each original float coefficient is represented by its canonical non-adjacent
# signed digits. Add the shifted binary edges directly to the accumulator.
x=json.loads((ROOT/'dumps/astra/manifest.json').read_text())
w=np.fromfile(ROOT/'dumps/astra/w1.bin','<f4').reshape(16,768)
ps=np.fromfile(ROOT/'dumps/astra/psqt.bin','<f4')
def digits(v):
 n,d=float(v).as_integer_ratio();base=-(d.bit_length()-1);sign=-1 if n<0 else 1;n=abs(n);out=[]
 while n:
  z=0 if n%2==0 else 2-(n%4)
  if z:out.append((sign*z,base))
  n=(n-z)//2;base+=1
 return out
# The initial accumulator is deliberately preserved. Do not sum to reconstruct
# a full-precision weight first: that would only be a storage codec.
lines=['#include <cmath>','static inline void binary_input(float &acc,int f,int unit,int sign){','switch(unit*768+f){']
for unit,row in enumerate([*w,ps]):
 for f,v in enumerate(row):
  terms=digits(v)
  if terms: lines.append('case '+str(unit*768+f)+': '+''.join('acc '+('+=' if z>0 else '-=')+' std::ldexp(float(sign),'+str(e)+');' for z,e in terms)+' break;')
lines+=['default:break;','}}']
(ROOT/'reduced/astra/binary_input.h').write_text('\n'.join(lines))
s=(ROOT/'baseline/astra/engine.cpp').read_text()
s=s.replace('static void inputDelta(Pos &p,int pc,int sq,int sign){','#include "binary_input.h"\nstatic void inputDelta(Pos &p,int pc,int sq,int sign){')
s=s.replace('p.linear+=sign*psqt[f];','binary_input(p.linear,f,16,sign);')
s=s.replace('p.acc[i]+=sign*inputWeights[f][i];','binary_input(p.acc[i],f,i,sign);')
# Both initial position construction and incremental moves must use the same edges.
start=s.index(' // Fuse the raw-input delta')
end=s.index(' q.extra[0]=0;',start)
s=s[:start]+''' q.linear=p.linear;memcpy(q.acc,p.acc,sizeof p.acc);
 inputDelta(q,p.b[f],f,-1);inputDelta(q,p.b[t],t,-1);inputDelta(q,q.b[t],t,1);
 if(type(p.b[f])==1&&t==p.ep&&!p.b[t])inputDelta(q,1+8*(p.side^1),t+(p.side?16:-16),-1);
 if(type(p.b[f])==6&&abs(t-f)==2){int rf=t>f?f+3:f-4,rt=t>f?f+1:f-1;inputDelta(q,4+8*p.side,rf,-1);inputDelta(q,4+8*p.side,rt,1);}
'''+s[end:]
(ROOT/'reduced/astra/engine.cpp').write_text(s)
subprocess.run(['c++','-O3','-march=native','-std=c++17','-pthread','-I'+str(ROOT/'reduced/astra'),str(ROOT/'astra_eval.cpp'),'-o',str(ROOT/'reduced/astra/eval')],check=True)
fens=(ROOT/'positions-large.fen').read_text().splitlines()
# Compare a batch; on the first differing score stop all rewrite work.
a=static_eval('astra','baseline',fens);b=static_eval('astra','reduced',fens)
bad=[i for i,(u,v) in enumerate(zip(a,b)) if u!=v]
if bad:
 i=bad[0];write_json(ROOT/'MISMATCH.json',dict(net='astra',kind='static',row_zero_based=i,fen=fens[i],before=a[i],after=b[i],compared=len(fens),mismatches=len(bad),source_sha256=sha(ROOT/'reduced/astra/engine.cpp')))
 print('STOP: EXACTNESS FAILURE',json.loads((ROOT/'MISMATCH.json').read_text()),flush=True)
else: print('Static PASS; search still required',flush=True)
