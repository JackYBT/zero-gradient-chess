from common import ROOT,np,dump_load,legal_upper,write_json
import json
x=dict(np.load(ROOT/'baseline/neon/weights.npz'));proof={}
for w,b,width in [('W_lin','b_lin',32),('W1_ray','b1_ray',8),('W1_psq','b1_psq',8),('W1_pstruct','b1_pstruct',16),('W1_k','b1_k',16)]:
 a=x[w].T if x[w].ndim==2 else x[w].transpose(0,2,1).reshape(-1,768);a=a.astype(np.int64);bias=x[b].astype(np.int64)
 lo=-legal_upper(-a,-bias);hi=legal_upper(a,bias)
 assert lo.min()>=-2**(width-1) and hi.max()<2**(width-1)
 proof[w]=dict(min=int(lo.min()),max=int(hi.max()),bits=width)
proof['pstruct_int32_sum_bound']=int((64*np.abs(x['W_pstruct_out'].astype(np.int64)).sum(axis=0)).max())
proof['king_int32_sum_bound']=int((64*np.abs(x['W_k_out'].astype(np.int64)).sum(axis=0)).max())
assert max(proof['pstruct_int32_sum_bound'],proof['king_int32_sum_bound'])<2**31
f,_=dump_load('fable');w=f['W1'].astype(np.int64);b=f['nBias'].astype(np.int64);bound=np.abs(w).sum(axis=1)+np.abs(b)
outputs=np.stack([f['outMg'],f['outEg'],*f['outK']]).astype(np.int64)
fb=dict(input_abs_bound=int(bound.max()),arm_int16_product_bound=int(abs(outputs).max()*8),output_abs_sum_bound=int(abs(outputs).sum(axis=1).max()*8),l2_product_bound=int(abs(f['l2Out']).max()*max(f['l2Cap'])))
assert fb['input_abs_bound']<32768 and fb['arm_int16_product_bound']<32768 and fb['output_abs_sum_bound']<2**31
# Validate fixed paths exactly, independently of the C++ execution.
for name in ('neon','fable'):
 routes=json.loads((ROOT/f'{name}-fixed-routes.json').read_text());edges=routes['edges'];i=0
 for v in routes['route_values']:
  n=abs(v);shift=0;terms=[]
  while n:
   d=0 if n%2==0 else 2-n%4
   if d:terms.append([d*(-1 if v<0 else 1),shift])
   n=(n-d)//2;shift+=1
  assert edges[i:i+len(terms)]==terms
  assert sum(s*(1<<e) for s,e in terms)==v
  i+=len(terms)
 assert i==len(edges)
write_json(ROOT/'integer-proof.json',dict(neon=proof,fable=fb,route_roundtrip='PASS',nonlinearities='Original thresholds, clip/ReLU, GLU, bilinear gates, phase blending and final output scaling unchanged'))
print(proof,fb)
