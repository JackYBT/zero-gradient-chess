from common import ROOT,np,dump_load,write_json
from pathlib import Path
import json

def digits(v):
 n,d=float(v).as_integer_ratio();e=-(d.bit_length()-1);sgn=-1 if n<0 else 1;n=abs(n);o=[]
 while n:
  z=0 if n%2==0 else 2-n%4
  if z:o.append((sgn*z,e))
  n=(n-z)//2;e+=1
 assert sum(z*2.**e for z,e in o)==float(v)
 return o

def measure(arrays):
 rows=[]
 for k,a in arrays.items():
  vals=a.ravel();nz=vals[vals!=0];ds=[digits(v) for v in nz];edges=sum(map(len,ds))
  rows.append(dict(name=k,slots=int(a.size),nonzero=int(nz.size),dtype=str(a.dtype),dense_bits=int(a.nbytes*8),sparse_bits=int(nz.size*(a.dtype.itemsize*8+(0 if k in ('spec_value','occ_value') else 32))),native_unit=int(np.sum(np.abs(nz)==1)),csd_edges=edges,csd_bits=edges*9+int(nz.size*64),float_weights=int(nz.size) if a.dtype.kind=='f' else 0))
 return dict(tensors=rows,**{k:sum(r[k] for r in rows) for k in ('slots','nonzero','dense_bits','sparse_bits','native_unit','csd_edges','csd_bits','float_weights')})
x=dict(np.load(ROOT/'baseline/neon/weights.npz'))
# Connection matrices only: biases and original routing tables accounted separately.
neon={k:a for k,a in x.items() if k.startswith('W')}
f,_=dump_load('fable');a,_=dump_load('astra')
# Preserve existing occupancy tying, one address per authored nonzero input edge.
fable=dict(spec_value=f['spec_entries'][:,3].astype('<i2'),occ_value=f['occ_entries'][:,2].astype('<i2'),outMg=f['outMg'],outEg=f['outEg'],outK=f['outK'],psqMg=f['psqMg'],psqEg=f['psqEg'],l2Out=f['l2Out'])
astra={k:a[k] for k in ('psqt','w1','w2','w3')}
r={k:measure(t) for k,t in [('neon',neon),('fable',fable),('astra',astra)]}
r['definition']='Connection matrices only; biases, routing metadata and code excluded. CSD proposed record: uint32 original coordinate + uint32 term-end pointer per nonzero, then 1 sign bit + 8 signed exponent bits per CSD edge. Structural storage budget, not a measured executable or a validated rewrite. Sparse before: original dtype per nonzero + uint32 coordinate, except existing sparse input value vectors whose addresses are already retained. Fable retains preexisting occupancy tying.'
write_json(ROOT/'inventory.json',r)
for k in ('neon','fable','astra'):print(k,{x:y for x,y in r[k].items() if x!='tensors'})
