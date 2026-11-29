static int search(const Pos&p,int depth,int alpha,int beta,int ply,bool allowNull=true,int excluded=0,bool cutNode=false){
 if(depth<=0)return qsearch(p,alpha,beta,ply);
 if(expired())return 0;
 if(ply>=100)return evaluate(p);
 path[ply]=p.hash;
 if(ply&&(repetition(p,ply)||deadPosition(p)))return 0;
 if(ply){alpha=max(alpha,-30000+ply);beta=min(beta,29999-ply);if(alpha>=beta)return alpha;}
 bool ck=check(p),pv=beta-alpha>1;
 if(ck&&ply<2*local->rootDepth)depth++;
 int orig=alpha,tm=0,ts=0;
 Entry e=probeTT(p.hash);
 if(e.key==p.hash){
  tm=e.move;ts=ttScore(e,ply);
  if(!excluded&&ply&&!pv&&p.half<90&&e.depth>=depth&&(e.flag==0||(e.flag==1&&ts>=beta)||(e.flag==2&&ts<=alpha))){
   if(ts>=beta&&pseudoLegal(p,tm)&&!capture(p,tm)&&!promo(tm))
    updateHistory(p,tm,ply,min(900,depth*depth*12));
   return ts;
  }
 }
 int ev=evaluate(p);local->evals[ply]=ev;local->evalValid[ply]=!ck;
 bool improving=ply>=2&&!ck&&local->evalValid[ply-2]&&ev>local->evals[ply-2];
 // A searched TT bound can tighten the value used for pruning. The raw
 // neural value above remains the improving-history value.
 if(!excluded&&e.key==p.hash&&abs(ts)<29000&&p.half<90){
  if(e.flag==0||(e.flag==1&&ts>ev)||(e.flag==2&&ts<ev))ev=ts;
 }
 if(!excluded&&!pv&&!ck&&ply&&depth<=5&&ev-(improving?90:110)*depth>=beta&&abs(beta)<29000)return ev;
 if(!excluded&&!pv&&!ck&&allowNull&&depth>=3&&ev>=beta&&ply&&abs(beta)<29000){
  bool material=(p.bb[8*p.side+2]|p.bb[8*p.side+3]|p.bb[8*p.side+4]|p.bb[8*p.side+5])!=0;
  if(material){
   Pos q=p;q.side^=1;q.checked=-1;q.pinsReady=false;q.hash^=sideKey;
   if(q.ep>=0)q.hash^=epKeys[q.ep];q.ep=-1;q.half=0;
   local->prevPiece[ply+1]=0;
   int reduction=3+depth/5+min(2,max(0,(ev-beta)/200));
   int score=-search(q,depth-reduction,-beta,-beta+1,ply+1,false,0,true);
   if(abortSearch)return 0;
   if(score>=beta&&score<29000){
    if(depth<9)return score;
    int verify=search(p,depth-reduction,beta-1,beta,ply,false);
    if(abortSearch)return 0;
    if(verify>=beta)return score;
   }
  }
 }
 // Capture-only probabilistic cutoff. A static exchange is only a filter:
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
    if(score>=threshold)score=-search(q,depth-4,-threshold,-threshold+1,ply+1,true,0,true);
    if(abortSearch)return 0;
    if(score>=threshold){store(p,depth-3,score,m,1,ply);return score;}
    if(++tried>=3)break;
   }
  }
 }
 if(!excluded&&depth>=5&&!tm&&!ck)depth--;
 MoveList v;MovePicker picker(p,v,tm,ply);
 int legal=0,best=-31000,bm=0;MoveList quiets,captures;
 for(int m;(m=picker.take());){
  if(m==excluded)continue;
  Pos q;if(!make(p,m,q,false))continue;
  legal++;bool quiet=!capture(p,m)&&!promo(m),givesCheck=check(q);
  int hs=quiet?quietHistory(p,m,ply):0;
  if(ply&&!pv&&!ck&&!givesCheck&&best> -29000&&m!=tm){
   if(quiet&&m!=killers[ply][0]&&m!=killers[ply][1]){
    if(depth<=4&&legal>3+depth*depth+(improving?depth:0))continue;
    if(depth<=2&&ev+110*depth+80<=alpha&&hs<4000)continue;
   }
   if(depth<=4&&!promo(m)){
    // SEE is expensive. A quiet destination with no enemy attacker cannot
    // lose material in an exchange on that square. This test is search-only.
    bool needSee=!quiet||attacked(q,to(m),q.side);
    if(needSee&&exchange(p,m)<(quiet?-65*depth:-100*depth))continue;
   }
  }
  int extension=0;
  if(!excluded&&m==tm&&ply&&ply<2*local->rootDepth&&depth>=7&&!ck&&e.depth>=depth-3&&e.flag!=2&&abs(ts)<29000){
   int sb=ts-2*depth;
   int score=search(p,(depth-1)/2,sb-1,sb,ply,false,m);
   if(abortSearch)return 0;
   if(score<sb){
    extension=1;
    if(!pv&&score<sb-24&&ply<2*local->rootDepth)extension=2;
   }else if(sb>=beta&&!pv)return sb;
   else if(!pv&&cutNode&&ts>=beta)extension=-1;
   local->evals[ply]=evaluate(p);local->evalValid[ply]=!ck;
  }
  int nd=depth-1+extension,score;
  uint64_t workStart=nodes;int moveAlpha=alpha;
  prefetchTT(q.hash);updateMoveNet(p,m,q);
  local->prevPiece[ply+1]=p.b[from(m)];local->prevTo[ply+1]=to(m);
  if(legal==1)score=-search(q,nd,-beta,-alpha,ply+1,true,0,!pv&&!cutNode);
  else{
   int red=0;
   if(depth>=3&&legal>=4&&quiet&&!ck&&!givesCheck){
    red=reductions[min(depth,100)][min(legal,255)];
    if(!pv&&depth>=5)red++;
    if(pv)red--;
    if(improving)red--;
    if(cutNode)red++;
    if(m==killers[ply][0]||m==killers[ply][1])red--;
    red-=max(-2,min(2,hs/5000));
    red=max(0,min(red,nd-1));
   }
   score=-search(q,nd-red,-alpha-1,-alpha,ply+1,true,0,true);
   if(score>alpha&&red)score=-search(q,nd,-alpha-1,-alpha,ply+1,true,0,!cutNode);
   if(score>alpha&&score<beta)score=-search(q,nd,-beta,-alpha,ply+1);
  }
  if(abortSearch)return 0;
  if(ply==0){
   int ri=rootIndex(m);uint64_t spent=nodes-workStart;
   local->rootWork+=spent;
   if(ri>=0){local->roots[ri].work+=spent;local->roots[ri].score=score>moveAlpha?score:min(score,moveAlpha);}
  }
  if(score>best){best=score;bm=m;}
  if(score>alpha){alpha=score;if(ply==0)rootBest=m;}
  if(alpha>=beta){
   if(!quiet){
    int bonus=min(1200,depth*depth*20);
    updateCaptureHistory(p,m,bonus);
    for(int x:captures)updateCaptureHistory(p,x,-bonus/2);
   }
   if(quiet){
    if(ply)local->counter[local->prevPiece[ply]][local->prevTo[ply]]=m;
    killers[ply][1]=killers[ply][0];killers[ply][0]=m;
    int bonus=min(1600,depth*depth*24);
    updateHistory(p,m,ply,bonus);
    for(int x:quiets)updateHistory(p,x,ply,-bonus/2);
   }
   break;
  }
  if(quiet)quiets.push_back(m);else captures.push_back(m);
 }
 if(!legal)return excluded?orig:ck?-30000+ply:0;
 if(!excluded)store(p,depth,best,bm,best>=beta?1:best<=orig?2:0,ply);
 return best;
}
