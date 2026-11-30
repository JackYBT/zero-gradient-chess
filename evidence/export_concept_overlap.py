"""Export an explicit semantic crosswalk from the generated concept annotation CSVs.
Usage: python export_concept_overlap.py TRACEMAP_DIRECTORY OUTPUT_JSON
The crosswalk is reviewer classification, not inferred numerical equivalence.
"""
from __future__ import annotations
import csv,hashlib,json,re,sys
from pathlib import Path
root=Path(sys.argv[1]);out=Path(sys.argv[2])
patterns={
 'line_units':'ray attack',
 'knight_reach':'Knight attack & mobility',
 'pawn_structure_passers':'Passed Pawns|Own passed pawn',
 'pawn_structure_other':'Isolated|Doubled|Backward|Defended',
 'bishop_color_pawns':'Exact Bad Bishop',
 'bishop_pair':'Bishop Pair',
 'king_shelter':'Shelter|Storm|Open.*[Kk]ing|k_open',
 'king_attack_l2':'attacking enemy king ring|[Qq]uadratic|King Danger',
 'rook_files':'Rook on semi-open file|Rook on open file',
 'outposts':'Knight on exact outpost|Bishop on exact outpost',
 'phase_and_tempo':'[Pp]hase|Tempo',
 'psqt_material':'[Mm]aterial|[Pp]iece.*[Ss]quare|PSQT'}
def read(name:str)->list[dict]:return list(csv.DictReader((root/name/'concepts.csv').open()))
f,n=read('fable'),read('neon')
def excerpt(r:dict)->dict:return {k:r[k] for k in ['top_level_block','concept','source_lines']}
rows=[]
for block,pattern in patterns.items():
 ff=[excerpt(r) for r in f if r['top_level_block']==block];nn=[excerpt(r) for r in n if re.search(pattern,r['concept'])];assert ff and nn,(block,len(ff),len(nn));rows.append(dict(fable_block=block,fable_annotation=ff,neon_annotation=nn,selection_regex=pattern))
sources=[dict(source_label=name+' concept annotations',original_sha256=hashlib.sha256((root/name/'concepts.csv').read_bytes()).hexdigest(),transformation='Select top_level_block, concept, source_lines fields using the explicit crosswalk and regexes; no report claims copied.') for name in ['neon','fable']]
out.write_text(json.dumps(dict(crosswalk=rows,sources=sources,caveat='All twelve source-labelled Fable families have related Neon annotations. This is semantic categorization, not identical whole-block computations, independent discovery, or causal Elo attribution.'),indent=2)+'\n')
