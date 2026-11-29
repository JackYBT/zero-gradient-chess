from pathlib import Path
# Authored source edits only: no experiments, fitting, or parameter selection.
p=Path('search_body.inc')
s=p.read_text()
s=s.replace('if(!excluded&&!pv&&!ck&&allowNull&&depth>=3&&ev>=beta&&ply&&abs(beta)<29000){', '''// Do not let static optimism override a recent searched fail-low.
 bool nullContradicted=e.key==p.hash&&e.flag==2&&e.depth>=depth-3&&ts<beta;
 if(!excluded&&!pv&&!ck&&allowNull&&!nullContradicted&&depth>=3&&ev>=beta&&rawEval>=beta-60&&ply&&abs(beta)<29000){''')
s=s.replace('int nd=depth-1+extension,score;', '''int nd=depth-1+extension,score;
  bool badCapture=!quiet&&!promo(m)&&!givesCheck&&m!=tm&&exchange(p,m)<0;''')
s=s.replace('if(depth>=3&&legal>=4&&quiet&&!ck&&!givesCheck){','if(depth>=3&&legal>=4&&(quiet||badCapture)&&!ck&&!givesCheck){')
s=s.replace('red=max(0,min(red,nd-1));', '''// Losing captures get a small reduction, never the quiet-move schedule.
    // Re-search still verifies every result that beats alpha.
    if(!quiet)red=min(red,1);
    red=max(0,min(red,nd-1));''')
s=s.replace('if(score>alpha&&red)score=-search(q,nd,-alpha-1,-alpha,ply+1,true,0,!cutNode);', '''if(score>alpha&&red){
    // A late move that sharply contradicts the current best deserves an
    // extra verification ply. This is a search-result comparison only.
    int verifyDepth=nd;
    if(score>best+80+8*depth&&ply<2*local->rootDepth&&nd>1)verifyDepth++;
    score=-search(q,verifyDepth,-alpha-1,-alpha,ply+1,true,0,!cutNode);
    if(quiet){
     int bonus=min(600,depth*depth*8);
     updateHistory(p,m,ply,score>alpha?bonus:-bonus);
    }
   }''')
p.write_text(s)
p=Path('engine.cpp');s=p.read_text()
s=s.replace('AstraOpen22','AstraOpen23')
s=s.replace('bool ck=check(p);if(!ck&&sparseStalemate(p))return 0;int stand=evaluate(p),best=ck?-31000:stand,bm=0;', '''bool ck=check(p);if(!ck&&sparseStalemate(p))return 0;
 int stand=evaluate(p);
 // Reuse a reliable searched bound rather than pretending the raw network
 // knows more than this node's previous tactical search.
 if(e.key==p.hash&&p.half<90){
  int ts=ttScore(e,ply);
  if(abs(ts)<29000&&(e.flag==0||(e.flag==1&&ts>stand)||(e.flag==2&&ts<stand)))stand=ts;
 }
 int best=ck?-31000:stand,bm=0;''')
s=s.replace('MoveList v;gen(p,v,!ck);sortmoves(p,v,tm,ply);int legal=0;', '''MoveList v;gen(p,v,!ck);int legal=0;
 int scores[256];for(int i=0;i<v.count;i++)scores[i]=order(p,v[i],tm,ply);''')
s=s.replace('  for(int m:v){\n   bool prune=false;', '''  for(int mi=0;mi<v.count;mi++){
   // Incremental selection: a first-capture cutoff need not sort siblings.
   if(!stage){int bestIndex=mi;for(int j=mi+1;j<v.count;j++)if(scores[j]>scores[bestIndex])bestIndex=j;
    swap(v[mi],v[bestIndex]);swap(scores[mi],scores[bestIndex]);}
   int m=v[mi];bool prune=false;''')
p.write_text(s)
