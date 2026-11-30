"""Recount the exported evidence without original logs or generated tensors."""
from __future__ import annotations
import csv,json,math
from pathlib import Path
r=Path(__file__).resolve().parent
def read(name:str)->dict:return json.loads((r/name).read_text())
def csvrows(name:str)->list[dict]:return list(csv.DictReader((r/name).open()))
def corr(x:list[int],y:list[int])->float:
 n=len(x);sx=sum(x);sy=sum(y);return (n*sum(a*b for a,b in zip(x,y))-sx*sy)/math.sqrt((n*sum(a*a for a in x)-sx*sx)*(n*sum(b*b for b in y)-sy*sy))
budget=read('concept-budget.json')['counts']
assert {name:sum(x['nonzero'] for x in budget if x['network']==name) for name in ['Neon','Fable','Astra']}==dict(Neon=40098,Fable=79099,Astra=13084)
equal=csvrows('equal-material-scores.csv');assert len(equal)==18163
values=dict(zip('pnbrqk',[100,300,300,500,900,0]))
assert all(sum(values.get(c.lower(),0)*(1 if c.isupper() else -1) for c in row['fen'].split()[0])==0 for row in equal)
summary=read('equal-material-summary.json')
for a,b in [('neon','fable'),('neon','astra'),('fable','astra')]:assert abs(corr([int(x[a+'_cp']) for x in equal],[int(x[b+'_cp']) for x in equal])-summary['pearson'][a+'_'+b])<1e-12
rounding=csvrows('rounding-replacement-positions.csv')
for expected in read('rounding-replacement.json')['results']:
 changes=[abs(int(x['replacement_cp'])-int(x['original_cp'])) for x in rounding if x['corpus']==expected['corpus']];assert len(changes)==expected['n'];assert sum(v!=0 for v in changes)==expected['changed'];assert max(changes)==expected['max_abs_cp'];assert abs(sum(changes)/len(changes)-expected['mean_abs_cp'])<1e-12
matches=read('fable-ablations.json')['matches'];games=csvrows('fable-ablation-games.csv')
for m in matches:
 scores=[float(x['baseline_score']) for x in games if x['ablation']==m['ablation']];assert [scores.count(1),scores.count(.5),scores.count(0)]==m['baseline_wdl'];score=sum(scores)/len(scores);assert abs(-400*math.log10(score/(1-score))-m['candidate_minus_baseline_elo'])<1e-12
print('PASS: all budget totals,18163 material/correlation rows,2633 rounding rows,400 historical game outcomes and Elo point estimates. Original CI method is not rerun.')
