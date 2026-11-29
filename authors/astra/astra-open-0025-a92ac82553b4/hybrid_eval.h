// ANY-BUT-TRAINING: authored classical support for the raw-input net.
// Every coefficient below is manually selected. No learned or fitted data.
namespace Hybrid {
// Arrays include structural zeros in the parameter count.
static constexpr int mobilityMG[7]={0,0,5,5,3,1,0};
static constexpr int mobilityEG[7]={0,0,4,5,4,2,0};
static constexpr int mobilityBase[7]={0,0,4,6,7,12,0};
static constexpr int attackWeight[7]={0,0,3,3,4,6,0};
static constexpr int phaseWeight[7]={0,0,1,1,2,4,0};
static constexpr int endMaterial[7]={0,18,-10,5,25,-10,0};
static constexpr int passedMG[8]={0,3,8,18,35,65,115,0};
static constexpr int passedEG[8]={0,8,18,38,70,125,210,0};
static constexpr int shelter[8]={42,0,8,18,30,36,42,42};
static constexpr int storm[8]={0,0,28,17,8,2,0,0};
static constexpr int weakMG[7]={0,5,18,18,28,35,0};
static constexpr int weakEG[7]={0,8,15,15,24,30,0};
static constexpr int pawnThreat[7]={0,0,35,35,55,75,0};
static constexpr int checkWeight[7]={0,0,12,10,16,22,0};
// Named scalar coefficients, all included in the audit count.
static constexpr int phaseMax=24, pairMG=32,pairEG=48;
static constexpr int doubledMG=11,doubledEG=18,isolatedMG=13,isolatedEG=15;
static constexpr int supportMG=3,supportEG=5,backwardMG=10,backwardEG=9;
static constexpr int semiMG=13,semiEG=8,openMG=14,openEG=8;
static constexpr int seventhMG=15,seventhEG=25,badBishopMG=2,badBishopEG=2;
static constexpr int outpostMG=15,outpostEG=9;
static constexpr int kingCenter=13,pawnAdvance=3;
static constexpr int passerOwnKing=3,passerEnemyKing=5,clearPasser=12;
static constexpr int weakKingSquare=3,dangerDivisor=32,dangerLimit=480;
static constexpr int attackerLimit=4,noQueenDivisor=4,checkLimit=2;
static constexpr int kingFileOpen=12,blockedPasserDivisor=2;
static constexpr int tempo=12;
static uint64_t files[8],front[2][64],adjacent[8];
static void init(){
 for(int f=0;f<8;f++){
  files[f]=0x0101010101010101ULL<<f;
  if(f)adjacent[f]|=0x0101010101010101ULL<<(f-1);
  if(f<7)adjacent[f]|=0x0101010101010101ULL<<(f+1);
 }
 for(int c=0;c<2;c++)for(int s=0;s<64;s++)
  for(int r=s/8+(c?-1:1);r>=0&&r<8;r+=c?-1:1)
   front[c][s]|=0xffULL<<(r*8);
}
struct PawnEntry {uint64_t white=0,black=0,passed[2]={},attacks[2]={};int mg=0,eg=0;bool valid=false;};
static thread_local PawnEntry cache[2048];
static const PawnEntry &pawns(const Pos&p){
 uint64_t w=p.bb[1],b=p.bb[9];
 unsigned idx=((w*0x9e3779b97f4a7c15ULL)^(b*0xd6e8feb86659fd93ULL))>>53;
 PawnEntry &e=cache[idx];
 if(e.valid&&e.white==w&&e.black==b)return e;
 e=PawnEntry{};e.valid=true;e.white=w;e.black=b;
 for(int c=0;c<2;c++){
  uint64_t bb=p.bb[8*c+1];while(bb)e.attacks[c]|=pawnBB[c][popSquare(bb)];
 }
 for(int c=0;c<2;c++){
  int mg=0,eg=0,sign=c?-1:1;uint64_t own=p.bb[8*c+1],enemy=p.bb[8*(c^1)+1],bb=own;
  for(int f=0;f<8;f++){
   int n=__builtin_popcountll(own&files[f]);
   if(n>1){mg-=(n-1)*doubledMG;eg-=(n-1)*doubledEG;}
  }
  while(bb){
   int s=popSquare(bb),f=s%8,r=c?7-s/8:s/8,next=s+(c?-8:8);
   bool isolated=!(own&adjacent[f]);
   if(isolated){mg-=isolatedMG;eg-=isolatedEG;}
   bool supported=(e.attacks[c]&(1ULL<<s))!=0;
   bool connected=(own&adjacent[f]&(0xffULL<<(s/8*8)))!=0;
   if(supported||connected){mg+=supportMG*r;eg+=supportEG*r;}
   if(next>=0&&next<64&&!isolated&&!supported&&(e.attacks[c^1]&(1ULL<<next))&&!(own&adjacent[f]&~front[c][s])){
    mg-=backwardMG;eg-=backwardEG;
   }
   if(!(enemy&front[c][s]&(files[f]|adjacent[f]))&&!(own&front[c][s]&files[f]))e.passed[c]|=1ULL<<s;
  }
  e.mg+=sign*mg;e.eg+=sign*eg;
 }
 return e;
}
static int distance(int a,int b){return max(abs(a%8-b%8),abs(a/8-b/8));}
static int eval(const Pos&p){
 const PawnEntry &pe=pawns(p);
 uint64_t occ=p.occ[0]|p.occ[1],maps[2]={},doubles[2]={},byType[2][7]={};
 int mg[2]={},eg[2]={},pressure[2]={},attackers[2]={},phase=0;
 int kings[2]={sq64(p.king[0]),sq64(p.king[1])};
 for(int c=0;c<2;c++){
  byType[c][1]=pe.attacks[c];byType[c][6]=kingBB[kings[c]];
  maps[c]=pe.attacks[c]|byType[c][6];doubles[c]=pe.attacks[c]&byType[c][6];
 }
 for(int c=0;c<2;c++){
  uint64_t ownP=p.bb[8*c+1],enemyP=p.bb[8*(c^1)+1];
  int k=kings[c],ek=kings[c^1];
  uint64_t zone=kingBB[ek]|(1ULL<<ek);
  zone|=c?(zone<<8):(zone>>8);
  uint64_t safe=~(p.occ[c]|pe.attacks[c^1]);
  for(int t=1;t<=6;t++){
   uint64_t pcs=p.bb[8*c+t];int count=__builtin_popcountll(pcs);
   phase+=phaseWeight[t]*count;eg[c]+=endMaterial[t]*count;
   if(t==3&&count>=2){mg[c]+=pairMG;eg[c]+=pairEG;}
   while(pcs){
    int s=popSquare(pcs),r=c?7-s/8:s/8,f=s%8;
    if(t==1){eg[c]+=pawnAdvance*r;continue;}
    if(t==6){
     // Replace the net's king square residual with centralization at the endgame endpoint.
     int fd=min(f,7-f),rd=min(s/8,7-s/8);
     eg[c]+=kingCenter*(fd+rd)-int((c?-1:1)*psqt[feature(8*c+6,sq88(s))]);
     continue;
    }
    uint64_t a=t==2?knightBB[s]:sliderAttack(s,t,occ);
    int mobility=__builtin_popcountll(a&safe)-mobilityBase[t];
    mg[c]+=mobilityMG[t]*mobility;eg[c]+=mobilityEG[t]*mobility;
    byType[c][t]|=a;doubles[c]|=maps[c]&a;maps[c]|=a;
    int hits=__builtin_popcountll(a&zone);
    if(hits){pressure[c]+=attackWeight[t]*hits;attackers[c]++;}
    if(t==4){
     if(!(ownP&files[f])){mg[c]+=semiMG;eg[c]+=semiEG;if(!(enemyP&files[f])){mg[c]+=openMG;eg[c]+=openEG;}}
     if(r==6&&(c?ek/8<=1:ek/8>=6)){mg[c]+=seventhMG;eg[c]+=seventhEG;}
    }
    if(t==3){
     uint64_t colorMask=((s/8+s%8)&1)?0x55aa55aa55aa55aaULL:0xaa55aa55aa55aa55ULL;
     int n=__builtin_popcountll(ownP&colorMask);
     mg[c]-=badBishopMG*n;eg[c]-=badBishopEG*n;
    }
    if((t==2||t==3)&&r>=3&&r<=5&&(pe.attacks[c]&(1ULL<<s))&&!(enemyP&front[c][s]&adjacent[f])){
     mg[c]+=outpostMG;eg[c]+=outpostEG;
    }
   }
  }
  // Pawn shelter and enemy pawn storms use the actual king file, not a fixed region.
  int center=max(1,min(6,k%8));
  for(int f=center-1;f<=center+1;f++){
   uint64_t shield=ownP&files[f]&front[c][k];
   int d=7;
   if(shield){int s=c?63-__builtin_clzll(shield):__builtin_ctzll(shield);d=abs(s/8-k/8);}
   mg[c]-=shelter[d];
   if(!(ownP&files[f]))mg[c]-=kingFileOpen;
   uint64_t attack=enemyP&files[f]&front[c][k];
   if(attack){int s=c?63-__builtin_clzll(attack):__builtin_ctzll(attack);mg[c]-=storm[abs(s/8-k/8)];}
  }
  uint64_t passed=pe.passed[c];
  while(passed){
   int s=popSquare(passed),r=c?7-s/8:s/8,next=s+(c?-8:8);
   if(next<0||next>=64)continue;
   int a=passedMG[r],b=passedEG[r];
   if(occ&(1ULL<<next)){a/=blockedPasserDivisor;b/=blockedPasserDivisor;}
   else {b+=r*(passerEnemyKing*distance(ek,next)-passerOwnKing*distance(k,next));
    if(!(occ&front[c][s]&files[s%8]))b+=clearPasser*r;}
   mg[c]+=a;eg[c]+=b;
  }
 }
 for(int c=0;c<2;c++){
  int ek=kings[c^1];uint64_t zone=kingBB[ek];
  int weak=__builtin_popcountll(zone&maps[c]&~doubles[c^1]);
  int d=(pressure[c]+weakKingSquare*weak)*min(attackerLimit,attackers[c]);
  d=min(dangerLimit,d*d/dangerDivisor);
  if(!p.bb[8*c+5])d/=noQueenDivisor;
  mg[c]+=d;
  uint64_t safe=~p.occ[c]&(~maps[c^1]|(doubles[c]&~doubles[c^1]&~pe.attacks[c^1]));
  for(int t=2;t<=5;t++){
   uint64_t checks=(t==2?knightBB[ek]:sliderAttack(ek,t,occ))&byType[c][t]&safe;
   mg[c]+=checkWeight[t]*min(checkLimit,__builtin_popcountll(checks));
  }
  for(int t=1;t<=5;t++){
   uint64_t victims=p.bb[8*(c^1)+t];
   int weakPieces=__builtin_popcountll(victims&maps[c]&~pe.attacks[c^1]&(~maps[c^1]|doubles[c]));
   mg[c]+=weakMG[t]*weakPieces;eg[c]+=weakEG[t]*weakPieces;
   int pawnHits=__builtin_popcountll(victims&pe.attacks[c]);
   mg[c]+=pawnThreat[t]*pawnHits;eg[c]+=pawnThreat[t]*pawnHits;
  }
 }
 phase=min(phaseMax,phase);
 return ((mg[0]-mg[1]+pe.mg)*phase+(eg[0]-eg[1]+pe.eg)*(phaseMax-phase))/phaseMax+(p.side?-tempo:tempo);
}
} // namespace Hybrid
