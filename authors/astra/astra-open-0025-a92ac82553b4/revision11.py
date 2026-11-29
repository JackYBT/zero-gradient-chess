from pathlib import Path
# Source edits only: no games, fitting, parameter search or measurements.
p=Path('engine.cpp');s=p.read_text()
s=s.replace('AstraOpen10','AstraOpen11')
s=s.replace('static int order(','''static int &captureHistory(const Pos &p,int m){
 return local->captureHist[p.b[from(m)]][sq64(to(m))][type(p.b[to(m)])];
}
static void updateCaptureHistory(const Pos &p,int m,int bonus){
 int &h=captureHistory(p,m);h+=bonus-h*abs(bonus)/16384;
}
static int order(''')
s=s.replace(']+val[promo(m)];if(promo(m))',']+val[promo(m)]+captureHistory(p,m);if(promo(m))')
# Filter quiet checking candidates using move geometry. This is only move
# generation: no such quantities are inputs to static evaluation.
mark='static int qsearch('
pos=s.index(mark)
s=s[:pos]+'''// Generate plausible quiet checks without making every quiet move.
// Direct checks use an occupancy with the source vacated; discovered checks
// retain every move of the sole friendly blocker. Legality is still tested.
static void quietCheckCandidates(const Pos &p,MoveList &out){
 MoveList all;gen(p,all);
 uint64_t occ=p.occ[0]|p.occ[1];int k=sq64(p.king[p.side^1]);
 uint64_t discovered=0;
 for(int ty=3;ty<=5;ty++){
  uint64_t pieces=p.bb[8*p.side+ty];
  uint64_t rays=sliderAttack(k,ty,0);
  pieces&=rays;
  while(pieces){int sq=popSquare(pieces);uint64_t blockers=betweenBB[k][sq]&occ;
   if(blockers&&!(blockers&(blockers-1))&&(blockers&p.occ[p.side]))discovered|=blockers;
  }
 }
 for(int m:all){
  if(capture(p,m)||promo(m))continue;
  int f=sq64(from(m)),t=sq64(to(m)),ty=type(p.b[from(m)]);
  uint64_t bit=1ULL<<t;
  bool possible=(discovered&(1ULL<<f))!=0;
  if(ty==1)possible|=(pawnBB[p.side^1][k]&bit)!=0;
  else if(ty==2)possible|=(knightBB[k]&bit)!=0;
  else if(ty==6)possible|=abs(to(m)-from(m))==2;
  else possible|=(sliderAttack(k,ty,occ&~(1ULL<<f))&bit)!=0;
  if(possible)out.push_back(m);
 }
}
''' +s[pos:]
s=s.replace('MoveList all;gen(p,all);v.count=0;\n   // No quiet-history sorting in quiescence: these checks are considered\n   // only after tactical moves fail to establish a cutoff.\n   for(int m:all)if(!capture(p,m)&&!promo(m))v.push_back(m);','v.count=0;quietCheckCandidates(p,v);')
s=s.replace('''   if(!ck&&!stage&&!promo(m)&&to(m)!=p.ep){
    if(stand+val[type(p.b[to(m)])]+180<alpha)continue;
    if(val[type(p.b[to(m)])]<val[type(p.b[from(m)])]&&exchange(p,m)<0)continue;
   }
   Pos q;if(!make(p,m,q,false))continue;legal++;
   if(stage&&!check(q))continue;''','''   bool prune=false;
   if(!ck&&!stage&&!promo(m)&&to(m)!=p.ep){
    prune=stand+val[type(p.b[to(m)])]+180<alpha;
    if(!prune&&val[type(p.b[to(m)])]<val[type(p.b[from(m)])])prune=exchange(p,m)<0;
    if(prune&&qdepth < -2)continue;
   }
   Pos q;if(!make(p,m,q,false))continue;legal++;
   if((stage||prune)&&!check(q))continue;''')
# Store stand-pat fail highs: avoid repeated neural work in transpositions.
s=s.replace('if(stand>=beta)return stand;','if(stand>=beta){store(p,qdepth>=0?0:-1,stand,0,1,ply);return stand;}')
s=s.replace('if(e.depth>=(qdepth>=0?0:-1)&&','if(p.half<90&&e.depth>=(qdepth>=0?0:-1)&&')
s=s.replace('local->doneMove=0;nodes=0;','local->doneMove=0;local->rootDepth=1;nodes=0;')
s=s.replace('int score=0;\n  while(true)', 'local->rootDepth=d;int score=0;\n  while(true)')
s=s.replace('int score=0;\n while(true)', 'local->rootDepth=d;int score=0;\n while(true)')
# Aging search histories, not evaluation parameters.
s=s.replace('memset(killers,0,sizeof(killers));','for(auto &a:local->captureHist)for(auto &b:a)for(int &h:b)h/=2;\n memset(killers,0,sizeof(killers));')
p.write_text(s)
p=Path('parallel_tt.h');s=p.read_text().replace('int history[2][128][128]{}','int captureHist[16][64][7]{},rootDepth=1;\n int history[2][128][128]{}');p.write_text(s)
p=Path('search_body.inc');s=p.read_text()
s=s.replace('if(ck)depth++;','if(ck&&ply<2*local->rootDepth)depth++;')
s=s.replace('if(!excluded&&ply&&!pv&&e.depth>=depth','if(!excluded&&ply&&!pv&&p.half<90&&e.depth>=depth')
s=s.replace('MoveList quiets;','MoveList quiets,captures;')
s=s.replace('''   if(quiet){
    if(ply)''','''   if(!quiet){
    int bonus=min(1200,depth*depth*20);
    updateCaptureHistory(p,m,bonus);
    for(int x:captures)updateCaptureHistory(p,x,-bonus/2);
   }
   if(quiet){
    if(ply)''')
s=s.replace('if(quiet)quiets.push_back(m);','if(quiet)quiets.push_back(m);else captures.push_back(m);')
p.write_text(s)
