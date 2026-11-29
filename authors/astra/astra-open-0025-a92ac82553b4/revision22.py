from pathlib import Path
p=Path('move_picker.h')
s=p.read_text(); s=s[:s.index('struct MovePicker {')]+'''// Captures, refutations and quiets are genuinely separate generation stages.
// A hash/capture/refutation cutoff avoids quiet enumeration and history reads.
struct MovePicker {
 const Pos &p; MoveList &moves; int ttmove,ply,stage=0,ref=0;
 int scores[256]{}; int returned[4]{},returnedCount=0;
 MoveList bad; int badScores[256]{};
 MovePicker(const Pos &pos,MoveList &list,int tm,int height):p(pos),moves(list),ttmove(tm),ply(height){
  if(!ply)gen(p,moves);
 }
 bool seen(int m)const{for(int i=0;i<returnedCount;i++)if(returned[i]==m)return true;return false;}
 int remove(int i){int m=moves[i],last=--moves.count;moves[i]=moves[last];scores[i]=scores[last];return m;}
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
    if(pseudoLegal(p,ttmove)){returned[returnedCount++]=ttmove;return ttmove;}
   }
   if(stage==1){
    gen(p,moves,true);
    int n=0;
    for(int m:moves)if(!seen(m)){moves[n]=m;scores[n++]=order(p,m,0,ply);}
    moves.count=n;stage=2;
   }
   if(stage==2){
    while(moves.count){
     int best=0;for(int i=1;i<moves.count;i++)if(scores[i]>scores[best])best=i;
     if(scores[best]>=900000)return remove(best);
     badScores[bad.count]=scores[best];bad.push_back(remove(best));
    }
    stage=3;
   }
   if(stage==3){
    while(ref<3){
     int m=ref<2?killers[ply][ref]:local->counter[local->prevPiece[ply]][local->prevTo[ply]];
     ref++;
     if(!seen(m)&&pseudoLegal(p,m)&&!capture(p,m)&&!promo(m)){
      returned[returnedCount++]=m;return m;
     }
    }
    stage=4;
   }
   if(stage==4){
    gen(p,moves,false,true);
    int n=0;
    for(int m:moves)if(!seen(m)){moves[n]=m;scores[n++]=order(p,m,0,ply);}
    moves.count=n;stage=5;
   }
   if(stage==5){
    if(moves.count){
     int best=0;for(int i=1;i<moves.count;i++)if(scores[i]>scores[best])best=i;
     return remove(best);
    }
    stage=6;
   }
   if(stage==6){
    if(!bad.count)return 0;
    int best=0;for(int i=1;i<bad.count;i++)if(badScores[i]>badScores[best])best=i;
    int m=bad[best],last=--bad.count;bad[best]=bad[last];badScores[best]=badScores[last];return m;
   }
  }
 }
};
''';p.write_text(s)
p=Path('engine.cpp');s=p.read_text().replace('AstraOpen21','AstraOpen22')
a=s.index('static void quietCheckCandidates(');b=s.index('static bool pseudoLegal',a)
s=s[:a]+'''static void quietCheckCandidates(const Pos &p,MoveList &out){
 uint64_t occ=p.occ[0]|p.occ[1];int side=p.side,off=8*side,k=sq64(p.king[side^1]);
 uint64_t discovered=0;
 for(int ty=3;ty<=5;ty++){
  uint64_t pieces=p.bb[off+ty]&sliderAttack(k,ty,0);
  while(pieces){int sq=popSquare(pieces);uint64_t blockers=betweenBB[k][sq]&occ;
   if(blockers&&!(blockers&(blockers-1))&&(blockers&p.occ[side]))discovered|=blockers;
  }
 }
 // A direct checking pawn destination is a reverse pawn attack of the king.
 uint64_t pawns=p.bb[off+1];
 while(pawns){
  int f64=popSquare(pawns),f=sq88(f64),d=side?-16:16,t=f+d;
  if((t&0x88)||p.b[t]||(t>>4)==(side?0:7))continue;
  uint64_t mask=(discovered&(1ULL<<f64))?~0ULL:pawnBB[side^1][k];
  if(mask&(1ULL<<sq64(t)))out.push_back(move(f,t));
  if((f>>4)==(side?6:1)&&!p.b[t+d]&&(mask&(1ULL<<sq64(t+d))))out.push_back(move(f,t+d));
 }
 for(int ty=2;ty<=6;ty++){
  uint64_t pieces=p.bb[off+ty];
  while(pieces){
   int f=popSquare(pieces);uint64_t vacated=occ&~(1ULL<<f);
   uint64_t targets=(ty==2?knightBB[f]:ty==6?kingBB[f]:sliderAttack(f,ty,occ))&~occ;
   if(!(discovered&(1ULL<<f))){
    uint64_t checking=ty==2?knightBB[k]:ty==6?kingBB[k]:sliderAttack(k,ty,vacated);
    targets&=checking;
   }
   while(targets)out.push_back(move(sq88(f),sq88(popSquare(targets))));
  }
 }
 // Castling may give a rook check. Restrict this rare branch to actual rights;
 // make() and check() perform the final legality/check tests as before.
 if(p.castle&(side?12:3)){
  int base=side?112:0,f=base+4,mask=side?4:1;
  if(p.king[side]==f&&!attacked(p,f,side^1)){
   if((p.castle&mask)&&p.b[base+7]==off+4&&!p.b[base+5]&&!p.b[base+6]&&!attacked(p,base+5,side^1)&&!attacked(p,base+6,side^1))out.push_back(move(f,base+6));
   if((p.castle&(mask*2))&&p.b[base]==off+4&&!p.b[base+1]&&!p.b[base+2]&&!p.b[base+3]&&!attacked(p,base+3,side^1)&&!attacked(p,base+2,side^1))out.push_back(move(f,base+2));
  }
 }
}
'''+s[b:]
# TT prefetch overlaps the subsequent accumulator work with memory latency.
s=s.replace('updateMoveNet(p,m,q);local->prevPiece[ply+1]', 'prefetchTT(q.hash);updateMoveNet(p,m,q);local->prevPiece[ply+1]')
p.write_text(s)
p=Path('search_body.inc');s=p.read_text().replace('if(!excluded&&m==tm&&ply&&depth>=7', 'if(!excluded&&m==tm&&ply&&ply<2*local->rootDepth&&depth>=7')
s=s.replace('  updateMoveNet(p,m,q);','  prefetchTT(q.hash);updateMoveNet(p,m,q);')
p.write_text(s)
