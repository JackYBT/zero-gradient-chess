// Hash-first lazy generation: most cut nodes need not enumerate siblings.
// Pseudolegal validation concerns chess rules only, never evaluation.
static bool pseudoLegal(const Pos &p,int m){
 if(!m||(m>>17))return false;
 int f=from(m),t=to(m),pr=promo(m);
 if((f|t)&0x88)return false;
 int pc=p.b[f],victim=p.b[t],ty=type(pc);
 if(!pc||color(pc)!=p.side||f==t)return false;
 if(victim&&(color(victim)==p.side||type(victim)==6))return false;
 if(ty!=1&&pr)return false;
 uint64_t bit=1ULL<<sq64(t),occ=p.occ[0]|p.occ[1];
 if(ty==1){
  bool last=(t>>4)==(p.side?0:7);
  if(last?(pr<2||pr>5):pr!=0)return false;
  int d=p.side?-16:16;
  if(t==f+d)return !victim;
  if(t==f+2*d)return (f>>4)==(p.side?6:1)&&!victim&&!p.b[f+d];
  return (pawnBB[p.side][sq64(f)]&bit)&&(victim||t==p.ep);
 }
 if(ty==2)return (knightBB[sq64(f)]&bit)!=0;
 if(ty==6){
  if(kingBB[sq64(f)]&bit)return true;
  if(abs(t-f)!=2)return false;
  MoveList v;gen(p,v);for(int x:v)if(x==m)return true;return false;
 }
 return (sliderAttack(sq64(f),ty,occ)&bit)!=0;
}
struct MovePicker {
 const Pos &p; MoveList &moves; int ttmove,ply,stage=0,ref=0;
 int scores[256];bool hashReturned=false;
 MovePicker(const Pos &pos,MoveList &list,int tm,int height):p(pos),moves(list),ttmove(tm),ply(height){
  if(!ply){gen(p,moves);for(int i=0;i<moves.count;i++)scores[i]=0;}
 }
 int remove(int i){
  int m=moves[i],last=--moves.count;
  moves[i]=moves[last];scores[i]=scores[last];return m;
 }
 int find(int m){for(int i=0;i<moves.count;i++)if(moves[i]==m)return i;return -1;}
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
   if(stage==0){
    stage=1;
    if(pseudoLegal(p,ttmove)){hashReturned=true;return ttmove;}
   }
   if(stage==1){
    gen(p,moves);
    if(hashReturned){int i=find(ttmove);if(i>=0){moves[i]=moves[--moves.count];}}
    for(int i=0;i<moves.count;i++)scores[i]=(capture(p,moves[i])||promo(moves[i]))?order(p,moves[i],0,ply):-2000000;
    stage=2;
   }
   if(!moves.count)return 0;
   if(stage==2){
    int best=0;for(int i=1;i<moves.count;i++)if(scores[i]>scores[best])best=i;
    if(scores[best]>=900000)return remove(best);
    stage=3;
   }
   if(stage==3){
    while(ref<3){
     int m=ref<2?killers[ply][ref]:ply?local->counter[local->prevPiece[ply]][local->prevTo[ply]]:0;
     ref++;int i=find(m);
     if(i>=0&&!capture(p,m)&&!promo(m))return remove(i);
    }
    for(int i=0;i<moves.count;i++)if(scores[i]==-2000000)scores[i]=order(p,moves[i],0,ply);
    stage=4;
   }
   if(stage==4){
    int best=0;for(int i=1;i<moves.count;i++)if(scores[i]>scores[best])best=i;
    return remove(best);
   }
  }
 }
};
