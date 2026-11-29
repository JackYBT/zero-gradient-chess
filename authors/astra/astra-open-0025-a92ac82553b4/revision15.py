from pathlib import Path
# Predetermined edits only. No matches, measurement, tuning, or weight changes.
p=Path('engine.cpp')
s=p.read_text().replace('AstraOpen14','AstraOpen15')
s=s.replace('static void gen(const Pos&p,MoveList&v,bool caps=false){','static void gen(const Pos&p,MoveList&v,bool caps=false,bool quietsOnly=false){')
s=s.replace('if(prom){for(int r=5;r>=2;r--)v.push_back(move(s,t,r));}', 'if(prom){if(!quietsOnly)for(int r=5;r>=2;r--)v.push_back(move(s,t,r));}',1)
s=s.replace('uint64_t targets=pawnBB[side][s64]&', 'uint64_t targets=quietsOnly?0:pawnBB[side][s64]&')
s=s.replace('a&=caps?enemy:~(p.occ[side]|p.bb[(side^1)*8+6]);','a&=quietsOnly?~occ:caps?enemy:~(p.occ[side]|p.bb[(side^1)*8+6]);')
# Quiet checks use their own generator, not an all-moves list.
s=s.replace('MoveList all;gen(p,all);','MoveList all;gen(p,all,false,true);')
# Search-only TT prefetch, after a child's hash is available.
s=s.replace('static int ttScore(const Entry&e,int ply)', 'static void prefetchTT(uint64_t hash){\n#if defined(__GNUC__) || defined(__clang__)\n __builtin_prefetch(&tt[hash&(ttSize-4)],0,1);\n#endif\n}\nstatic int ttScore(const Entry&e,int ply)')
s=s.replace('Pos q;if(!make(p,m,q,false))continue;legal++;','Pos q;if(!make(p,m,q,false))continue;prefetchTT(q.hash);legal++;')
p.write_text(s)
p=Path('move_picker.h');s=p.read_text();s=s[:s.index('struct MovePicker {')]+'''// Captures, refutations, and quiets are generated in separate stages.
// Deferred losing captures remain available after the refutations.
struct MovePicker {
 const Pos &p; MoveList &moves; int ttmove,ply,stage=0,ref=0;
 int scores[256]{},returned[4]{},returnedCount=0;
 MovePicker(const Pos &pos,MoveList &list,int tm,int height):p(pos),moves(list),ttmove(tm),ply(height){
  if(!ply)gen(p,moves);
 }
 int remove(int i){
  int m=moves[i],last=--moves.count;
  moves[i]=moves[last];scores[i]=scores[last];return m;
 }
 bool wasReturned(int m){for(int i=0;i<returnedCount;i++)if(returned[i]==m)return true;return false;}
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
    for(int i=0;i<moves.count;){
     if(wasReturned(moves[i])){remove(i);continue;}
     scores[i]=order(p,moves[i],0,ply);i++;
    }
    stage=2;
   }
   if(stage==2){
    if(moves.count){
     int best=0;for(int i=1;i<moves.count;i++)if(scores[i]>scores[best])best=i;
     if(scores[best]>=900000)return remove(best);
    }
    stage=3;
   }
   if(stage==3){
    while(ref<3){
     int m=ref<2?killers[ply][ref]:local->counter[local->prevPiece[ply]][local->prevTo[ply]];
     ref++;
     if(!wasReturned(m)&&pseudoLegal(p,m)&&!capture(p,m)&&!promo(m)){
      returned[returnedCount++]=m;return m;
     }
    }
    // Generate separately because check-evasion filtering can compact a list.
    MoveList quiets;gen(p,quiets,false,true);
    for(int m:quiets)if(!wasReturned(m)){
     scores[moves.count]=order(p,m,0,ply);moves.push_back(m);
    }
    stage=4;
   }
   if(stage==4){
    if(!moves.count)return 0;
    int best=0;for(int i=1;i<moves.count;i++)if(scores[i]>scores[best])best=i;
    return remove(best);
   }
  }
 }
};
''';p.write_text(s)
# On reduced quiet fail-lows, reinforce history proportionally to the evidence.
# This is a search ordering update only, not a static-evaluation correction.
p=Path('search_body.inc');s=p.read_text()
s=s.replace('Pos q;if(!make(p,m,q,false))continue;\n  legal++;','Pos q;if(!make(p,m,q,false))continue;prefetchTT(q.hash);\n  legal++;')
s=s.replace('if(legal==1)score=-search', 'if(legal==1)score=-search')
s=s.replace('if(score>alpha&&red)score=-search(q,nd,-alpha-1,-alpha,ply+1,true,0,!cutNode);', '''if(score>alpha&&red){
    score=-search(q,nd,-alpha-1,-alpha,ply+1,true,0,!cutNode);
    if(!abortSearch&&quiet)updateHistory(p,m,ply,score>alpha?min(600,depth*depth*8):-min(300,depth*depth*4));
   }''')
p.write_text(s)
