"""Fixed, descriptive ablations only. No search, fitting, selection, or games."""
from __future__ import annotations

import re
import shutil
import subprocess

from common import ROOT, dump_load, np, write_json
from verify import static_eval


def build(source: str, output, include) -> None:
    path=output.with_suffix('.cpp')
    path.write_text(source)
    subprocess.run(['c++','-O3','-march=native','-std=c++17','-pthread','-I'+str(include),str(path),'-o',str(output)],check=True)


def summarize(values: np.ndarray, reference: np.ndarray) -> dict:
    delta=values.astype(np.int64)-reference.astype(np.int64)
    return dict(positions=len(values),changed=int(np.count_nonzero(delta)),mean_abs_cp=float(np.abs(delta).mean()),
                rms_cp=float(np.sqrt(np.mean(delta.astype(float)**2))),max_abs_cp=int(np.abs(delta).max()))


def main() -> None:
    directory=ROOT/'diagnostics'
    directory.mkdir(exist_ok=True)
    positions=(ROOT/'positions-large.fen').read_text().splitlines()
    # Use all 3,400 book rows, with duplicates removed, for intervention ranking.
    # Observed activity is counted on the full 77,723-position corpus.
    ranking=list(dict.fromkeys(' '.join(line.split()[:4]+['0','1']) for p in sorted((ROOT/'books').glob('*.epd')) for line in p.read_text().splitlines() if line.strip()))
    (directory/'ranking.fen').write_text('\n'.join(ranking)+'\n')
    references={name:np.array(static_eval(name,'baseline',ranking)) for name in ('neon','fable','astra')}
    report={name:dict(candidates=[]) for name in references}

    fable,_=dump_load('fable')
    w=fable['W1'].reshape(-1,12,64)
    nonpawns=[1,2,3,4,5,7,8,9,10,11]
    pawn_only=np.flatnonzero(np.any(w!=0,axis=(1,2)) & ~np.any(w[:,nonpawns]!=0,axis=(1,2)))
    source=r'''#define main original_main
#include "engine.cpp"
#undef main
int main(int argc,char**argv){init_tables();init_zobrist();init_net();std::string mode=argc>1?argv[1]:"observe";
if(mode=="smallest")for(auto&v:w1W)for(int j=0;j<8;j++)if(std::abs(v[j])<=2)v[j]=0;
if(mode=="king")for(int i=0;i<NH;i++)outK[0][i]=outK[1][i]=0;
if(mode=="pawn"){int ids[]={PAWN_IDS};for(int i:ids)outMg[i]=outEg[i]=outK[0][i]=outK[1][i]=0;}
std::vector<int> fired(NH);std::string line;Position p;while(std::getline(std::cin,line)){p.set_fen(line);int e=p.evaluate();std::cout<<e<<"\n";if(mode=="observe")for(int i=0;i<NH;i++)if(p.z[i]>0)fired[i]++;}
if(mode=="observe"){FILE*f=fopen("fable-fired.txt","w");for(int n:fired)fprintf(f,"%d\n",n);fclose(f);}return 0;}
'''.replace('PAWN_IDS',','.join(map(str,pawn_only)))
    build(source,directory/'fable-probe',ROOT/'baseline/fable')
    source=r'''#define main original_main
#include "engine.cpp"
#undef main
int main(int argc,char**argv){initBase();initBoardTables();initFastSliders();std::string mode=argc>1?argv[1]:"observe";
if(mode=="smallest")for(auto&row:inputWeights)for(float&w:row)if(std::abs(w)<=0.125f)w=0;
if(mode=="pair")for(auto&row:inputWeights)row[0]=row[1]=0;
if(mode=="pair")b1[0]=b1[1]=0;
int fired[24]{};std::string line;while(std::getline(std::cin,line)){Pos p=fen(line);if(mode=="residual")p.linear=0;std::cout<<evaluate(p)<<"\n";
if(mode=="observe"){float h[16];for(int i=0;i<16;i++){h[i]=std::max(0.f,p.acc[i]+b1[i]);if(h[i]>0)fired[i]++;}for(int j=0;j<8;j++)if(b2[j]+h[4*(j/2)+j%2]+h[4*(j/2)+2+j%2]>0)fired[16+j]++;}}
if(mode=="observe"){FILE*f=fopen("astra-fired.txt","w");for(int n:fired)fprintf(f,"%d\n",n);fclose(f);}return 0;}
'''
    build(source,directory/'astra-probe',ROOT/'baseline/astra')
    for name,modes in [('fable',[('smallest','First-layer weights of magnitude <=2'),('king','Entire nonlinear king-response block'),('pawn','All pawn-only hidden units')]),
                       ('astra',[('smallest','First-layer weights of magnitude <=0.125'),('pair','First mirrored projection pair'),('residual','Entire piece-square residual')])]:
        result=subprocess.run([str(directory/(name+'-probe')),'observe'],cwd=directory,input='\n'.join(positions)+'\n',text=True,capture_output=True,check=True)
        observed=np.fromstring(result.stdout,sep=' ',dtype=np.int32)
        baseline=static_eval(name,'baseline',positions)
        if not np.array_equal(observed,baseline):
            write_json(ROOT/'MISMATCH.json',dict(kind='diagnostic baseline',net=name))
            raise SystemExit('STOP: diagnostic baseline mismatch')
        fired=np.loadtxt(directory/(name+'-fired.txt'),dtype=int)
        if name=='fable':
            live=np.any(np.stack([fable['outMg'],fable['outEg'],*fable['outK']])!=0,axis=0)
            ids=np.flatnonzero((fired==0)&live)
        else:ids=np.flatnonzero(fired==0)
        report[name]['never_fired']=dict(units=ids.tolist(),count=len(ids),observations=len(positions),proof='empirical only')
        report[name]['candidates'].append(dict(name='All observed never-fired units',**summarize(np.array(baseline),np.array(baseline)),note='Exact zero contribution on this corpus; not an all-input proof.'))
        for mode,label in modes:
            result=subprocess.run([str(directory/(name+'-probe')),mode],cwd=directory,input='\n'.join(ranking)+'\n',text=True,capture_output=True,check=True)
            values=np.fromstring(result.stdout,sep=' ',dtype=np.int32)
            assert len(values)==len(ranking)
            report[name]['candidates'].append(dict(name=label,**summarize(values,references[name])))

    # Capture the actual U vector from the original forward path; do not rely on
    # a differently ordered float reference evaluator for intervention scores.
    capture=directory/'neon-capture'
    shutil.copytree(ROOT/'baseline/neon',capture,dirs_exist_ok=True)
    header=(capture/'purenet_v21.hpp').read_text()
    anchor='        // Layer 4: Remaining sparse linear skip + algebraically deduplicated GLU'
    assert header.count(anchor)==1
    header=header.replace(anchor,'        static FILE* capture=fopen("neon-u.bin","wb"); fwrite(u,sizeof(float),U_DIM,capture);\n'+anchor)
    (capture/'purenet_v21.hpp').write_text(header)
    subprocess.run(['c++','-O3','-march=native','-std=c++17','-pthread','engine.cpp','-o','engine'],cwd=capture,check=True)
    commands=''.join('position fen '+f+'\neval\n' for f in positions)+'quit\n'
    result=subprocess.run([str(capture/'engine')],cwd=capture,input=commands,text=True,capture_output=True,check=True)
    values=np.array([int(m.group(1)) for m in re.finditer(r'^eval (-?\d+)',result.stdout,re.M)])
    baseline=np.array(static_eval('neon','baseline',positions))
    if not np.array_equal(values,baseline):
        write_json(ROOT/'MISMATCH.json',dict(kind='diagnostic baseline',net='neon'))
        raise SystemExit('STOP: diagnostic baseline mismatch')
    u=np.fromfile(capture/'neon-u.bin','<f4').reshape(-1,162)
    assert len(u)==len(positions)
    tensors=dict(np.load(ROOT/'baseline/neon/weights.npz'))
    # Unused U slots are deliberately uninitialized in the optimized engine.
    # Only read actual nonzero connections, in the original column order.
    gates=[]
    for weight_key,bias_key in [('W4a','b4a'),('W4b','b4b')]:
        gate=np.empty((len(u),96),dtype=np.float32)
        for j in range(96):
            value=np.full(len(u),tensors[bias_key][j],dtype=np.float32)
            for c in np.flatnonzero(tensors[weight_key][j]):
                assert np.all(np.isfinite(u[:,c])), ('nonfinite used U column',int(c))
                value=np.float32(value+np.float32(u[:,c]*tensors[weight_key][j,c]))
            gate[:,j]=np.clip(value,0,1)
        gates.append(gate)
    a,b=gates
    live=np.any(tensors['W4_out']!=0,axis=0)
    ids=np.flatnonzero(~np.any(a*b>0,axis=0)&live)
    report['neon']['never_fired']=dict(layer='H4 only',units=ids.tolist(),count=len(ids),observations=len(positions),proof='empirical only; other layers not screened')
    variants=[]
    t={k:v.copy() for k,v in tensors.items()}
    t['W4_out'][:,ids]=0
    variants.append(('never_fired','Observed never-fired H4 gates',t))
    for threshold in (0.015625,0.125):
        t={k:v.copy() for k,v in tensors.items()}
        for key,value in t.items():
            if key.startswith('W'): value[(value!=0)&(np.abs(value)<=threshold)]=0
        variants.append(('small_'+str(threshold),'Weights of magnitude <= '+str(threshold),t))
    for mode,label,keys in [('pawn','Entire pawn-structure readout',['W_pstruct_out']),
                            ('king','Entire king-perspective input block',['W1_k','b1_k']),
                            ('h4','All H4 middle/endgame outputs',['W4_out'])]:
        t={k:v.copy() for k,v in tensors.items()}
        for key in keys:
            if mode=='h4':t[key][:2]=0
            else:t[key][:]=0
        variants.append((mode,label,t))
    for mode,label,t in variants:
        folder=directory/('neon-'+mode);folder.mkdir(exist_ok=True)
        np.savez_compressed(folder/'weights.npz',**t)
        samples=positions if mode=='never_fired' else ranking
        commands=''.join('position fen '+f+'\neval\n' for f in samples)+'quit\n'
        result=subprocess.run([str(ROOT/'baseline/neon/engine')],cwd=folder,input=commands,text=True,capture_output=True,check=True)
        values=np.array([int(m.group(1)) for m in re.finditer(r'^eval (-?\d+)',result.stdout,re.M)])
        assert len(values)==len(samples)
        stats=summarize(values,baseline if mode=='never_fired' else references['neon'])
        if mode=='never_fired':assert stats['changed']==0, 'Never-fired candidate failed explicit all-corpus ablation'
        report['neon']['candidates'].append(dict(name=label,**stats))
    for value in report.values():value['candidates'].sort(key=lambda row:row['mean_abs_cp'])
    write_json(ROOT/'lossy-diagnostics.json',report)
    print({k:[(x['name'],round(x['mean_abs_cp'],3)) for x in v['candidates']] for k,v in report.items()},flush=True)


if __name__=='__main__':main()
