"""Export whitelisted predecessor-match evidence; never copies PGN identity fields.
Usage: python extract_fable_ablations.py --input RESULT A_SOURCE B_SOURCE (repeat) --output OUT
"""
from __future__ import annotations
import argparse,csv,difflib,hashlib,json,math,re
from pathlib import Path

def digest(p:Path)->str:return hashlib.sha256(p.read_bytes()).hexdigest()
def main()->None:
    ap=argparse.ArgumentParser();ap.add_argument('--input',nargs=3,action='append',required=True);ap.add_argument('--output',type=Path,required=True);a=ap.parse_args();a.output.mkdir(parents=True,exist_ok=True)
    output=[]; games=[];sources=[]
    labels={'1,2,3,4,5,6,7':'all-hidden','4,5':'king-safety','1':'slider-and-knight-reach','2':'pawn-structure'}
    for raw,src_a,src_b in a.input:
        p,pa,pb=map(Path,[raw,src_a,src_b]);d=json.loads(p.read_text());aa=pa.read_text();bb=pb.read_text();sections=re.search(r'^#define ABL_SECS (.*)$',bb,re.M).group(1);label=labels[sections]
        patch=''.join(difflib.unified_diff(aa.splitlines(True),bb.splitlines(True),fromfile='predecessor/engine.cpp',tofile='ablated/engine.cpp',n=2));(a.output/(label+'.patch')).write_text(patch)
        counts={1.0:0,0.5:0,0.0:0}
        for i,game in enumerate(d['games']):
            tags=dict(re.findall(r'^\[(\w+) "(.*)"\]$',game['pgn'],re.M));white_base=d['commit_a'][:12] in tags['White'];white_score={'1-0':1.0,'1/2-1/2':0.5,'0-1':0.0}[tags['Result']];score=white_score if white_base else 1-white_score;counts[score]+=1
            games.append(dict(ablation=label,game=i+1,pair=tags['Pair'],baseline_color='white' if white_base else 'black',initial_fen=tags['FEN'],baseline_score=score,plies=tags.get('PlyCount',''),termination=tags.get('Termination','')))
        assert [counts[1],counts[.5],counts[0]]==[d['wins'],d['draws'],d['losses']]
        score=(d['wins']+.5*d['draws'])/d['games_played'];point=400*math.log10(score/(1-score));assert abs(point-d['elo_difference'])<1e-10
        output.append(dict(ablation=label,baseline_commit=d['commit_a'],candidate_commit=d['opponent'].split()[-1],games=d['games_played'],baseline_wdl=[d['wins'],d['draws'],d['losses']],candidate_wdl=[d['losses'],d['draws'],d['wins']],candidate_minus_baseline_elo=-point,candidate_minus_baseline_ci95=[-d['elo_difference_ci95'][1],-d['elo_difference_ci95'][0]],threads=d['threads'],time_control=d['time_control'],opening_pairs='development book pairs 0 through 49',player_failures=d['player_failures'],opponent_failures=d['opponent_failures'],sections_zeroed=sections,intervention='Set outMg,outEg,outK0,outK1 to zero for tagged first-layer units before order_blocks; retain units and other computation.',patch=label+'.patch'))
        for path,kind in [(p,'original match JSON'),(pa,'baseline source'),(pb,'candidate source')]:sources.append(dict(source_label=label+' '+kind,original_sha256=digest(path),transformation='Whitelist scalar summary; derive game outcomes from identity only without exporting identity strings; preserve result intervals and reverse both sign and endpoint order for candidate-minus-baseline. Source excerpt is a unified diff with generic paths.'))
    (a.output/'fable-ablations.json').write_text(json.dumps(dict(matches=output,sources=sources,caveat='Historical predecessor tests, not final released Fable. No match rerun; per-game outcomes recounted. Confidence intervals extracted unchanged except direction; not recomputed. Broad overlapping intervals prohibit precise relative-importance claims.',extractor_sha256=digest(Path(__file__))),indent=2)+'\n')
    with (a.output/'fable-ablation-games.csv').open('w') as f:
        w=csv.DictWriter(f,fieldnames=list(games[0]),lineterminator="\n");w.writeheader();w.writerows(games)
if __name__=='__main__':main()
