// ANY-BUT-TRAINING ONLY. Explicit authored mobility and actual king attacks.
// These chess features are deliberately not presented as PURE NET weights.
static constexpr int mobilityWeight[7]={0,0,4,4,2,1,0};
static constexpr int mobilityOrigin[7]={0,0,4,6,7,12,0};
static constexpr int attackWeight[7]={0,0,3,3,4,7,0};
static constexpr int dangerDivisor=20, dangerLimit=260, noQueenDivisor=3;
static constexpr int attackedSquareWeight=2, safeCheckWeight=6;
static constexpr int bishopPairBonus=24;
static int classicalEval(const Pos &p){
 uint64_t occ=p.occ[0]|p.occ[1],pa[2]={},maps[2]={},doubleMaps[2]={};
 int score[2]={},pressure[2]={},attackers[2]={};
 for(int c=0;c<2;c++){
  uint64_t pawns=p.bb[8*c+1];while(pawns)pa[c]|=pawnBB[c][popSquare(pawns)];
  maps[c]=pa[c]|kingBB[sq64(p.king[c])];doubleMaps[c]=pa[c]&kingBB[sq64(p.king[c])];
 }
 for(int c=0;c<2;c++){
  int enemyKing=sq64(p.king[c^1]);uint64_t zone=kingBB[enemyKing]|(1ULL<<enemyKing);
  uint64_t safe=~(p.occ[c]|pa[c^1]);
  for(int t=2;t<=5;t++){
   uint64_t pcs=p.bb[c*8+t];
   if(t==3&&__builtin_popcountll(pcs)>=2)score[c]+=bishopPairBonus;
   while(pcs){
    int s=popSquare(pcs);uint64_t a=t==2?knightBB[s]:sliderAttack(s,t,occ);
    score[c]+=mobilityWeight[t]*(__builtin_popcountll(a&safe)-mobilityOrigin[t]);
    doubleMaps[c]|=maps[c]&a;maps[c]|=a;
    uint64_t hits=a&zone;
    if(hits){pressure[c]+=attackWeight[t]*__builtin_popcountll(hits);attackers[c]++;}
   }
  }
 }
 for(int c=0;c<2;c++){
  int enemyKing=sq64(p.king[c^1]);uint64_t zone=kingBB[enemyKing];
  int weak=__builtin_popcountll(zone&maps[c]&~doubleMaps[c^1]);
  int danger=(pressure[c]+attackedSquareWeight*weak)*min(attackers[c],4);
  if(!p.bb[8*c+5])danger/=noQueenDivisor;
  score[c]+=min(dangerLimit,danger*danger/dangerDivisor);
  // Safe queen/rook checking destinations are a pressure term, not a
  // move selection or a call to another engine.
  if(attackers[c]>=2){
   uint64_t safe=~(p.occ[c]|maps[c^1]);
   uint64_t lines=sliderAttack(enemyKing,4,occ);
   uint64_t majors=p.bb[8*c+4]|p.bb[8*c+5],checks=0;
   while(majors){int s=popSquare(majors);checks|=sliderAttack(s,4,occ)&lines&safe;}
   score[c]+=safeCheckWeight*min(4,__builtin_popcountll(checks));
  }
 }
 return score[0]-score[1];
}
