"""Deterministic source patch, not a tuning or experiment script."""
from pathlib import Path
p=Path('engine.cpp')
s=p.read_text()
s=s.replace('mutable int checked=-1;', 'mutable int checked=-1; mutable bool pinsReady=false; mutable uint64_t pins=0;')
needle='static bool check(const Pos&p){if(p.checked<0)p.checked=attacked(p,p.king[p.side],p.side^1);return p.checked;}'
s=s.replace(needle,needle+'''
// A legality cache only, never supplied to either evaluator. Remove friendly
// blockers to find enemy sliders, then retain rays with exactly one blocker.
static uint64_t pinnedPieces(const Pos &p){
 if(p.pinsReady)return p.pins;
 p.pinsReady=true;p.pins=0;
 int k=sq64(p.king[p.side]),off=8*(p.side^1);
 uint64_t own=p.occ[p.side],enemy=p.occ[p.side^1];
 uint64_t sliders=(sliderAttack(k,3,enemy)&(p.bb[off+3]|p.bb[off+5]))|
                  (sliderAttack(k,4,enemy)&(p.bb[off+4]|p.bb[off+5]));
 while(sliders){int s=popSquare(sliders);uint64_t b=betweenBB[k][s]&own;
  if(b&&!(b&(b-1)))p.pins|=b;
 }
 return p.pins;
}
''')
s=s.replace('q.side^=1;q.checked=-1;q.hash^=sideKey;if(attacked(q,q.king[p.side],q.side))return false;', '''q.side^=1;q.checked=-1;q.pinsReady=false;q.hash^=sideKey;
// Unpinned nonking moves cannot expose their king. En passant removes a
// second square and must always undergo the full legality test.
bool fullTest=ty==6||(ty==1&&t==p.ep&&!capt)||check(p)||(pinnedPieces(p)&(1ULL<<sq64(f)));
if(fullTest&&attacked(q,q.king[p.side],q.side))return false;''')
s=s.replace('AstraOpen11','AstraOpen12')
p.write_text(s)
p=Path('search_body.inc');s=p.read_text()
s=s.replace('q.side^=1;q.checked=-1;q.hash^=sideKey;', 'q.side^=1;q.checked=-1;q.pinsReady=false;q.hash^=sideKey;')
s=s.replace('bool improving=ply>=2&&!ck&&ev>local->evals[ply-2];', '''bool improving=ply>=2&&!ck&&ev>local->evals[ply-2];
 // A searched TT bound can tighten the value used for pruning. The raw
 // neural value above remains the improving-history value.
 if(!excluded&&e.key==p.hash&&abs(ts)<29000&&p.half<90){
  if(e.flag==0||(e.flag==1&&ts>ev)||(e.flag==2&&ts<ev))ev=ts;
 }''')
s=s.replace(' if(!excluded&&depth>=5&&!tm&&!ck)depth--;', ''' // Capture-only probabilistic cutoff. A static exchange is only a filter:
 // both quiescence and a reduced legal search must confirm the high bound.
 if(!excluded&&!pv&&!ck&&ply&&depth>=5&&abs(beta)<28000){
  int threshold=beta+190;
  bool contradicted=e.key==p.hash&&e.depth>=depth-3&&e.flag!=1&&ts<threshold;
  if(!contradicted){
   MoveList caps;gen(p,caps,true);sortmoves(p,caps,tm,ply);
   int tried=0;
   for(int m:caps){
    if(exchange(p,m)<threshold-ev)continue;
    Pos q;if(!make(p,m,q))continue;
    local->prevPiece[ply+1]=p.b[from(m)];local->prevTo[ply+1]=to(m);
    int score=-qsearch(q,-threshold,-threshold+1,ply+1);
    if(abortSearch)return 0;
    if(score>=threshold)score=-search(q,depth-4,-threshold,-threshold+1,ply+1);
    if(abortSearch)return 0;
    if(score>=threshold){store(p,depth-3,score,m,1,ply);return score;}
    if(++tried>=3)break;
   }
  }
 }
 if(!excluded&&depth>=5&&!tm&&!ck)depth--;''')
p.write_text(s)
