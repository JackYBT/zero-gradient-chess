from pathlib import Path
p=Path('move_picker.h')
s=p.read_text();s=s[:s.index('struct MovePicker {')]+r'''// Generate captures, then direct refutations, and only then quiet siblings.
// Every returned hash/refutation move still passes make() for king safety.
struct MovePicker {
 const Pos &p; MoveList &moves; MoveList bad;
 int ttmove,ply,stage=0,ref=0,returned[3]{},nreturned=0;
 int scores[256]{};
 MovePicker(const Pos &pos,MoveList &list,int tm,int height):p(pos),moves(list),ttmove(tm),ply(height){
  if(!ply)gen(p,moves);
 }
 int remove(int i){int m=moves[i],last=--moves.count;moves[i]=moves[last];scores[i]=scores[last];return m;}
 int bestIndex(){int best=0;for(int i=1;i<moves.count;i++)if(scores[i]>scores[best])best=i;return best;}
 bool duplicate(int m){if(m==ttmove)return true;for(int i=0;i<nreturned;i++)if(m==returned[i])return true;return false;}
 int take(){
  for(;;){
   if(ply==0){
    if(!moves.count)return 0;
    int best=0,bestScore=-2147483647;
    for(int i=0;i<moves.count;i++){
     int m=moves[i],r=rootIndex(m);
     int value=m==ttmove?2000000000:r>=0&&local->roots[r].score>-31000?
      64*local->roots[r].score:order(p,m,0,ply)-3000000;
     if(value>bestScore){bestScore=value;best=i;}
    }
    return remove(best);
   }
   if(stage==0){stage=1;if(pseudoLegal(p,ttmove))return ttmove;ttmove=0;}
   if(stage==1){
    gen(p,moves,true);
    for(int i=0;i<moves.count;i++){
     int m=moves[i];scores[i]=val[type(p.b[to(m)])]*16-val[type(p.b[from(m)])]+val[promo(m)]+captureHistory(p,m);
    }
    stage=2;
   }
   if(stage==2){
    while(moves.count){
     int m=remove(bestIndex());if(m==ttmove)continue;
     if(promo(m)||exchangeGE(p,m,0))return m;
     bad.push_back(m);
    }
    stage=3;
   }
   if(stage==3){
    while(ref<3){
     int m=ref<2?killers[ply][ref]:local->counter[local->prevPiece[ply]][local->prevTo[ply]];
     ref++;
     if(m&&!duplicate(m)&&pseudoLegal(p,m)&&!capture(p,m)&&!promo(m)){
      returned[nreturned++]=m;return m;
     }
    }
    gen(p,moves,false,true);
    for(int i=0;i<moves.count;i++)scores[i]=quietHistory(p,moves[i],ply)+(local->id?int((uint32_t(moves[i])*uint32_t(local->id*17+3))%31)-15:0);
    // Keep losing captures alongside low-history quiets, not blindly last.
    for(int m:bad){scores[moves.count]=-100000+val[type(p.b[to(m)])]*16-val[type(p.b[from(m)])]+val[promo(m)]+captureHistory(p,m);moves.push_back(m);}
    stage=4;
   }
   if(stage==4){
    while(moves.count){int m=remove(bestIndex());if(!duplicate(m))return m;}
    return 0;
   }
  }
 }
};
''';p.write_text(s)
p=Path('engine.cpp');s=p.read_text();start=s.index('static int qsearch(');end=s.index('#include "move_picker.h"',start)
s=s[:start]+r'''static int qsearch(const Pos&p,int alpha,int beta,int ply,int qdepth=0){
 if(expired())return 0;if(ply>=100)return evaluate(p);
 path[ply]=p.hash;if(repetition(p,ply)||deadPosition(p))return 0;
 int orig=alpha,tm=0;Entry e=probeTT(p.hash);
 if(e.key==p.hash){tm=e.move;int s=ttScore(e,ply);if(p.half<90&&e.depth>=(qdepth>=0?0:-1)&&(e.flag==0||(e.flag==1&&s>=beta)||(e.flag==2&&s<=alpha)))return s;}
 bool ck=check(p);
 if(!ck&&sparseStalemate(p))return 0;
 int stand=evaluate(p),best=ck?-31000:stand,bm=0,legal=0;
 if(!ck){if(stand>=beta){store(p,qdepth>=0?0:-1,stand,0,1,ply);return stand;}alpha=max(alpha,stand);}
 auto visit=[&](int m,bool quietStage){
  bool prune=false;
  if(!ck&&!quietStage&&!promo(m)&&to(m)!=p.ep){
   prune=stand+val[type(p.b[to(m)])]+180<alpha;
   if(!prune)prune=!exchangeGE(p,m,0);
   if(prune&&qdepth < -2)return;
  }
  Pos q;if(!make(p,m,q,false))return;prefetchTT(q.hash);legal++;
  if((quietStage||prune)&&!check(q))return;
  updateMoveNet(p,m,q);local->prevPiece[ply+1]=p.b[from(m)];local->prevTo[ply+1]=to(m);
  int score=-qsearch(q,-beta,-alpha,ply+1,qdepth-1);if(abortSearch)return;
  if(score>best){best=score;bm=m;}alpha=max(alpha,score);
 };
 // An eligible hash move may cut off without generating or sorting siblings.
 bool triedHash=false;
 if(pseudoLegal(p,tm)){
  bool quiet=!capture(p,tm)&&!promo(tm);
  if(ck||!quiet||qdepth>=0){triedHash=true;visit(tm,!ck&&quiet);}
 }
 if(abortSearch)return 0;
 if(alpha<beta){
  MoveList v;gen(p,v,!ck);int scores[256];
  for(int i=0;i<v.count;i++){
   int m=v[i];scores[i]=(capture(p,m)||promo(m))?
    1000000+val[type(p.b[to(m)])]*16-val[type(p.b[from(m)])]+val[promo(m)]+captureHistory(p,m):quietHistory(p,m,ply);
  }
  while(v.count&&alpha<beta){
   int at=0;for(int i=1;i<v.count;i++)if(scores[i]>scores[at])at=i;
   int m=v[at],last=--v.count;v[at]=v[last];scores[at]=scores[last];
   if(triedHash&&m==tm)continue;
   visit(m,false);if(abortSearch)return 0;
  }
  if(!ck&&qdepth>=0&&alpha<beta){
   v.count=0;quietCheckCandidates(p,v);
   for(int m:v){if(triedHash&&m==tm)continue;visit(m,true);if(abortSearch)return 0;if(alpha>=beta)break;}
  }
 }
 if(ck&&!legal)return -30000+ply;
 store(p,qdepth>=0?0:-1,best,bm,best>=beta?1:best<=orig?2:0,ply);return best;
}
''' + s[end:]
# Move declaration to precede quiescence hash validation, definition stays in picker.
s=s.replace('static int qsearch(', 'static bool pseudoLegal(const Pos &p,int m);\nstatic int qsearch(',1)
s=s.replace('AstraOpen17','AstraOpen18')
p.write_text(s)
