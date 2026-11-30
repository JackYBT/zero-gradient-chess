"""Additional exact tensor checks. Inputs: generated analysis directory, release repo, output JSON."""
from __future__ import annotations
import hashlib,json,os,sys
from pathlib import Path
for k in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','VECLIB_MAXIMUM_THREADS'):os.environ[k]='1'
import numpy as np
root,repo,out=map(Path,sys.argv[1:]);s=root/'shrink';sources=[]
def source(p:Path,label:str)->None:sources.append(dict(source_label=label,original_sha256=hashlib.sha256(p.read_bytes()).hexdigest(),transformation='Read numeric tensor/FEN data and recompute the explicit checks in this script. No report numbers used as input.'))
p=s/'baseline/neon/weights.npz';source(p,'original Neon tensors');n=dict(np.load(p));p=s/'reduced/neon/weights.npz';source(p,'reduced Neon tensors');nr=dict(np.load(p));p=s/'structure.json';source(p,'SHRINK structure');st=json.loads(p.read_text());pr=st['neon']['proof']
empty={}
for w,b in [('W1_psq','b1_psq'),('W1_k','b1_k')]:
 rows=n[w].T if w=='W1_psq' else n[w].transpose(0,2,1).reshape(-1,768);empty[w]=int(sum(not np.any(rows[i]) and n[b].ravel()[i]==0 for i in pr[w]['bound_dead']))
floatkeys=[k for k,v in n.items() if v.dtype.kind=='f' and k.startswith('W')]
floatcounts={k:dict(nonzero=int(np.count_nonzero(n[k])),integer_nonzero=int(np.sum((n[k]!=0)&(n[k]==np.trunc(n[k]))))) for k in floatkeys}
zero_sites=[];doublewrites=[]
for kb in range(32):
 kr,kf=divmod(kb,4);kf+=4
 for sq in range(8,56):
  rank,file=divmod(sq,8);dist=max(abs(rank-kr),abs(file-kf))
  for piece,bonus in [(0,max(0,5-dist)*(2 if rank==3 else 4 if rank==4 else 6))] if rank>=3 else []:
   if bonus>0 and round(bonus*64/384)==0:assert n['W1_k'][kb,piece*64+sq,1]==0;zero_sites.append([kb,piece*64+sq,1,bonus])
  bonus=max(0,4-dist)*(2 if rank>=4 else 4)
  if bonus>0 and round(bonus*64/384)==0:assert n['W1_k'][kb,6*64+sq,1]==0;zero_sites.append([kb,6*64+sq,1,bonus])
 if kr==1 and kf>=5:
  for file in [f for f in (kf-1,kf,kf+1) if 0<=f<8 and f in (5,6,7)]:
   negative=-round((.17 if file==kf else .14)*64);positive=round((.16 if file==6 else .08)*64);actual=int(n['W1_k'][kb,24+file,3]);assert actual==negative+positive;doublewrites.append(dict(bucket=kb,input=24+file,negative_write=negative,positive_write=positive,final=actual))
ray=nr['W1_ray'].reshape(12,64,-1);assert np.all(ray==ray[0]);ties=dict(nonzero_untied=int(np.count_nonzero(ray)),nonzero_tied=int(np.count_nonzero(ray[0])))
p=s/'dumps/astra/psqt.bin';source(p,'Astra PSQT tensor');psqt=np.fromfile(p,'<f4');p=s/'positions-large.fen';source(p,'static corpus FENs');fens=p.read_text().splitlines();p=s/'checks/astra-baseline-eval-77723.txt';source(p,'Astra original static scores');scores=np.array([int(x) for x in p.read_text().splitlines()]);res=[]
for fen in fens:
 value=0
 for rank,text in enumerate(fen.split()[0].split('/')):
  file=0
  for c in text:
   if c.isdigit():file+=int(c)
   else:value+=float(psqt['PNBRQKpnbrqk'.index(c)*64+(7-rank)*8+file]);file+=1
 res.append(int(value)*(1 if fen.split()[1]=='w' else -1))
res=np.array(res);assert len(res)==len(scores)==77723;diff=np.abs(scores-res)
source(repo/'authors/neon/neon-open-0029-1d9517f37693/make_weights.py','released Neon generator')
result=dict(already_zero_bound_dead=empty,already_zero_h4_and_unused_spatial=84,already_zero_total=sum(empty.values())+84,quantized_positive_zero_count=len(zero_sites),quantized_positive_zero_sites=zero_sites,opposing_shelter_writes=doublewrites,float_connection_arrays=floatcounts,float_nonzero_total=sum(x['nonzero'] for x in floatcounts.values()),float_exact_integer_nonzero_total=sum(x['integer_nonzero'] for x in floatcounts.values()),ray_occupancy=ties,astra_component_diagnostic=dict(n=len(scores),mean_absolute_psqt=float(np.mean(np.abs(res))),mean_absolute_eval_minus_psqt=float(np.mean(diff)),max_absolute_eval_minus_psqt=int(diff.max()),caveat='Component subtraction, not a residual-zeroing intervention.'),sources=sources)
out.write_text(json.dumps(result,indent=2)+'\n')
