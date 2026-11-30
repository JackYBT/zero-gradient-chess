from common import ROOT,np,dump_load,write_json
import subprocess
for net in ('neon','fable'):
 t=dict(np.load(ROOT/'baseline/neon/weights.npz')) if net=='neon' else dump_load('fable')[0]
 values={0}
 if net=='fable':
  t={**{k:t[k] for k in ('outMg','outEg','outK','psqMg','psqEg','phaseW','l2Out')},'spec_value':t['spec_entries'][:,-1],'occ_value':t['occ_entries'][:,-1]}
 for k,a in t.items():
  if net=='neon' and not k.startswith('W'):continue
  for v in np.unique(a):
   if float(v).is_integer():values.add(int(v))
 edges=[];cases=[]
 for w in sorted(values):
  n=abs(w);e=0;start=len(edges)
  while n:
   z=0 if n%2==0 else 2-n%4
   if z:edges.append((z*(-1 if w<0 else 1),e))
   n=(n-z)//2;e+=1
  cases.append(f'case {w}: start={start};end={len(edges)};break;')
 header='''#pragma once
#include <cstdint>
#include <cstdlib>
struct BinaryEdge{int8_t sign;uint8_t shift;};
static constexpr BinaryEdge binary_edges[]={'''+','.join('{'+str(s)+','+str(e)+'}' for s,e in edges)+'''};
static inline int64_t binary_product(int64_t x,int64_t route){
 unsigned start=0,end=0;switch(route){'''+''.join(cases)+'''
 default:std::abort();}
 bool neg=x<0;uint64_t magnitude=neg?uint64_t(-x):uint64_t(x);int64_t sum=0;
 for(unsigned i=start;i<end;i++){auto edge=binary_edges[i];int64_t term=int64_t(magnitude<<edge.shift);sum+=edge.sign>0?term:-term;}
 return neg?-sum:sum;
}
static inline int64_t binary_value(int64_t route){return binary_product(1,route);}
'''
 (ROOT/'reduced'/net/'binary_edges.h').write_text(header)
 write_json(ROOT/f'{net}-fixed-routes.json',dict(route_count=len(values),edge_count=len(edges),edges=edges,route_values=sorted(values),note='Original integer labels select fixed signed shift paths; labels are retained routing metadata. No general multiply or digit extraction in forward path.'))
 subprocess.run(['c++','-O3','-march=native','-std=c++17','-pthread','engine.cpp','-o','engine'],cwd=ROOT/'reduced'/net,check=True)
 print('BUILT FIXED ROUTES',net,flush=True)
