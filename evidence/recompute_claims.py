"""Recompute descriptive claims from generated TRACEMAP/SHRINK data and released sources.
Usage: python recompute_claims.py --audit GENERATED_ANALYSIS --release REPO --output OUT
No training, search or games; numerical libraries are restricted to one thread.
"""
from __future__ import annotations
import argparse,csv,hashlib,importlib.util,json,os
from pathlib import Path
for key in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','VECLIB_MAXIMUM_THREADS'):
    os.environ[key]='1'
import numpy as np

def digest(p: Path) -> str: return hashlib.sha256(p.read_bytes()).hexdigest()
def write(p: Path,v: object) -> None: p.write_text(json.dumps(v,indent=2)+'\n')
def rows(p: Path) -> list[dict]: return list(csv.DictReader(p.open()))
def main() -> None:
    ap=argparse.ArgumentParser();ap.add_argument('--audit',type=Path,required=True);ap.add_argument('--release',type=Path,required=True);ap.add_argument('--output',type=Path,required=True);ap.add_argument('--rounding',action='store_true');a=ap.parse_args();a.output.mkdir(parents=True,exist_ok=True)
    s=a.audit/'shrink'; t=a.audit/'tracemap'; receipts=[]
    def source(p:Path,label:str,operation:str)->None: receipts.append(dict(source_label=label,original_sha256=digest(p),transformation=operation))
    n=dict(np.load(s/'reduced/neon/weights.npz')); source(s/'reduced/neon/weights.npz','reduced Neon tensors','Count nonzero coefficient values by explicit tensor groups; exclude routing.')
    groups={'slider-ray geometry':['W1_ray','b1_ray'],'king perspective':['W1_k','b1_k','W_k_out'],'pawns':['W1_psq','b1_psq','W1_pstruct','b1_pstruct','W_pstruct_out'],'material and phase':['W_lin','b_lin']}
    budget=[dict(network='Neon',family=g,nonzero=sum(int(np.count_nonzero(n[k])) for k in keys)) for g,keys in groups.items()]
    used=set(sum(groups.values(),[]));budget.append(dict(network='Neon',family='later layers',nonzero=sum(int(np.count_nonzero(v)) for k,v in n.items() if k not in used and not k.startswith(('l2_','alias_')))))
    proof=json.loads((s/'structure.json').read_text());source(s/'structure.json','SHRINK structure record','Select duplicate pairs and surviving original Fable unit IDs, retaining numeric IDs only.')
    def dump(name:str)->dict:
        p=s/'dumps'/name; m=json.loads((p/'manifest.json').read_text());source(p/'manifest.json',name+' tensor manifest','Read dtype and shape metadata.')
        out={}
        for e in m['tensors']:
            f=p/(e['name']+'.bin');source(f,name+' '+e['name']+' tensor','Decode raw tensor at recorded dtype and shape.');out[e['name']]=np.fromfile(f,e['dtype']).reshape(e['shape'])
        return out
    f=dump('fable'); fmap={int(r['unit_id_post']):r for r in rows(t/'fable/map.csv') if r['unit_id_post'].lstrip('-').isdigit() and r['tensor_group'].startswith('hidden_unit')};source(t/'fable/map.csv','Fable generated source map','Select unit IDs, concept labels and source line references; no private metadata retained.')
    heads=np.stack([f['outMg'],f['outEg'],*f['outK']]).astype(np.int64)
    for keep,drop in proof['fable']['proof']['duplicate_pairs']: heads[:,keep]+=heads[:,drop]
    fg={}; assignments={}
    for unit in proof['fable']['proof']['representatives']:
        block=fmap[unit]['top_level_block']; cnt=int(np.count_nonzero(f['spec_entries'][f['spec_entries'][:,0]==unit,3])+np.count_nonzero(f['occ_entries'][f['occ_entries'][:,0]==unit,2])+bool(f['nBias'][unit])+np.count_nonzero(heads[:,unit]));fg[block]=fg.get(block,0)+cnt;assignments[unit]=block
    aliases={'line_units':'slider lines','knight_reach':'knight reach','king_shelter':'king safety','king_attack_l2':'king safety','pawn_structure_passers':'pawns','pawn_structure_other':'pawns','bishop_color_pawns':'bishop, rook and outpost terms','bishop_pair':'bishop, rook and outpost terms','rook_files':'bishop, rook and outpost terms','outposts':'bishop, rook and outpost terms'}
    folded={}
    for k,v in fg.items(): folded[aliases[k]]=folded.get(aliases[k],0)+v
    folded['king safety']+=sum(int(np.count_nonzero(f[k])) for k in ['l2Bias','l2Cap','l2Out'])
    folded['material, PSQT, phase and tempo']=sum(int(np.count_nonzero(f[k])) for k in ['psqMg','psqEg','phaseW','tempo'])
    budget += [dict(network='Fable',family=k,nonzero=v) for k,v in folded.items()]
    aa=dump('astra');budget += [dict(network='Astra',family='literal PSQT',nonzero=int(np.count_nonzero(aa['psqt']))),dict(network='Astra',family='trigonometric projections',nonzero=sum(int(np.count_nonzero(v)) for k,v in aa.items() if k!='psqt'))]
    totals={name:sum(x['nonzero'] for x in budget if x['network']==name) for name in ['Neon','Fable','Astra']};assert totals==dict(Neon=40098,Fable=79099,Astra=13084),totals
    for row in budget: row['percent']=100*row['nonzero']/totals[row['network']]
    write(a.output/'concept-budget.json',dict(counts=budget,convention='Source-labelled nonzero coefficients, including biases; Fable occupancy tied, Neon occupancy untied. Routing excluded. No Elo attribution.',fable_original_blocks=fg))
    original=dict(np.load(s/'baseline/neon/weights.npz'));source(s/'baseline/neon/weights.npz','original Neon tensors','Verify equality of duplicated pawn-structure rows and biases.')
    duplicates=[]
    for keep,drop in proof['neon']['proof']['pstruct_merges'][:16]:
        assert np.array_equal(original['W1_pstruct'][:,keep],original['W1_pstruct'][:,drop]);assert original['b1_pstruct'][keep]==original['b1_pstruct'][drop]
        duplicates.append(dict(network='Neon',keep=keep,duplicate=drop,bias=int(original['b1_pstruct'][keep]),nonzero_input_indices=np.flatnonzero(original['W1_pstruct'][:,keep]).tolist(),input_values=original['W1_pstruct'][:,keep][original['W1_pstruct'][:,keep]!=0].tolist()))
    for keep,drop in proof['fable']['proof']['duplicate_pairs']:
        assert np.array_equal(f['W1'][keep],f['W1'][drop]);assert f['nBias'][keep]==f['nBias'][drop]
        duplicates.append(dict(network='Fable',keep=keep,duplicate=drop,keep_concept=fmap[keep]['concept'],duplicate_concept=fmap[drop]['concept'],bias=int(f['nBias'][keep]),nonzero_input_indices=np.flatnonzero(f['W1'][keep]).tolist(),input_values=f['W1'][keep][f['W1'][keep]!=0].tolist()))
    write(a.output/'duplicate-pawn-circuits.json',dict(rows=duplicates,interpretation='Within each network these pairs have identical input rows and biases. Cross-network circuits express the same rank-seven defended-pawn condition; coefficient scales and output weights need not match.'))
    fens=(s/'positions-large.fen').read_text().splitlines();source(s/'positions-large.fen','static corpus FENs','Use unchanged row order; compute orthodox material difference with P=100 N=300 B=300 R=500 Q=900 K=0.')
    ev={}
    for name in ['neon','fable','astra']:
        p=s/f'checks/{name}-baseline-eval-77723.txt';source(p,name+' original static score rows','Parse eval integer in row order, then select material-balanced rows.');ev[name]=np.array([int(line.split()[1] if line.startswith('eval ') else line) for line in p.read_text().splitlines() if line.strip()])
    assert all(len(v)==len(fens)==77723 for v in ev.values())
    values=dict(zip('pnbrqk',[100,300,300,500,900,0]));mat=np.array([sum(values.get(c.lower(),0)*(1 if c.isupper() else -1) for c in fen.split()[0]) for fen in fens]);mask=mat==0
    with (a.output/'equal-material-scores.csv').open('w') as out:
        w=csv.writer(out,lineterminator="\n");w.writerow(['corpus_row_one_based','fen','neon_cp','fable_cp','astra_cp']);w.writerows([i+1,fens[i],*[int(ev[n][i]) for n in ev]] for i in np.flatnonzero(mask))
    corr={f'{x}_{y}':float(np.corrcoef(ev[x][mask],ev[y][mask])[0,1]) for x,y in [('neon','fable'),('neon','astra'),('fable','astra')]}
    signs={}
    for rule,m in [('both_abs_at_least_50',mask&(np.abs(ev['neon'])>=50)&(np.abs(ev['fable'])>=50)),('neon_abs_at_least_50',mask&(np.abs(ev['neon'])>=50)),('either_abs_at_least_50',mask&((np.abs(ev['neon'])>=50)|(np.abs(ev['fable'])>=50)))]:signs[rule]=dict(n=int(m.sum()),agreement=float(np.mean(np.sign(ev['neon'][m])==np.sign(ev['fable'][m]))))
    write(a.output/'equal-material-summary.json',dict(positions=int(mask.sum()),pearson=corr,sign_agreement=signs,caveat='Descriptive correlation within the retained dependent game-position corpus; not causal attribution or an independent-position confidence interval.'))
    if a.rounding:
        gen=a.release/'authors/neon/neon-open-0029-1d9517f37693/make_weights.py';source(gen,'released Neon generator','Import eval_fen_ref unchanged; replace only the 22 zero storm coefficients enumerated by the original generator loop.')
        spec=importlib.util.spec_from_file_location('generator',gen);mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
        patched={k:v.copy() for k,v in original.items()};cells=[]
        for kb in range(8):
            kr,kf=kb//4,4+kb%4
            for file in [x for x in (kf-1,kf,kf+1) if 0<=x<8]:
                index=mod.feat(mod.BP,mod.sq_rf(kr+4,file));assert patched['W1_k'][kb,index,0]==0;patched['W1_k'][kb,index,0]=-1;cells.append([kb,index,0])
        assert len(cells)==22
        corpora={'reconstructed433':(t/'causal/audit_433.fen').read_text().splitlines()}
        source(t/'causal/audit_433.fen','reconstructed static audit FENs','Evaluate unchanged FENs before and after the explicit replacement.')
        books=[]
        for book in sorted((a.release/'harness/books').glob('*.epd')):
            source(book,'released '+book.name,'Take first four FEN fields, append 0 1, deduplicate preserving sorted book order.');books += [' '.join(line.split()[:4])+' 0 1' for line in book.read_text().splitlines() if line.strip()]
        corpora['unique_books']=list(dict.fromkeys(books));assert len(corpora['unique_books'])==2200
        summaries=[]
        with (a.output/'rounding-replacement-positions.csv').open('w') as out:
            w=csv.writer(out,lineterminator="\n");w.writerow(['corpus','row_one_based','fen','original_cp','replacement_cp'])
            for label,fs in corpora.items():
                changes=[]
                for i,fen in enumerate(fs):
                    before=mod.eval_fen_ref(fen,original);after=mod.eval_fen_ref(fen,patched);changes.append(abs(after-before));w.writerow([label,i+1,fen,before,after])
                summaries.append(dict(corpus=label,n=len(fs),changed=int(np.count_nonzero(changes)),mean_abs_cp=float(np.mean(changes)),max_abs_cp=int(max(changes))))
        write(a.output/'rounding-replacement.json',dict(cells=cells,results=summaries,caveat='Replacement -1 is a raw -6cp term, not the intended -3cp; no games or Elo estimate.'))
    write(a.output/'analysis-source-manifest.json',dict(sources=receipts,transform_script_sha256=digest(Path(__file__))))
if __name__=='__main__':main()
