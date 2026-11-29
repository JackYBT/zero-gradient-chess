"""Predetermined authored source edits; no experiments or parameter tuning."""
from pathlib import Path
p=Path('engine.cpp');s=p.read_text()
a=s.index('static void updateMoveNet(');b=s.index('#ifdef CLASSICAL_BRANCH\nstatic int classicalEval',a)
s=s[:a]+'''static void updateMoveNet(const Pos &p,int m,Pos &q){
 int f=m&127,t=(m>>7)&127;
#ifdef CLASSICAL_BRANCH
 memcpy(q.acc,p.acc,sizeof(p.acc));q.linear=p.linear;memcpy(q.extra,p.extra,sizeof(p.extra));
 inputDelta(q,p.b[f],f,-1);inputDelta(q,p.b[t],t,-1);inputDelta(q,q.b[t],t,1);
 if(type(p.b[f])==1&&t==p.ep&&!p.b[t])inputDelta(q,1+8*(p.side^1),t+(p.side?16:-16),-1);
 if(type(p.b[f])==6&&abs(t-f)==2){int rf=t>f?f+3:f-4,rt=t>f?f+1:f-1;inputDelta(q,4+8*p.side,rf,-1);inputDelta(q,4+8*p.side,rt,1);}
#else
 // Fuse the raw-input delta into one vector pass. This is the same affine
 // accumulator, not an additional chess-dependent evaluation term.
 int src=feature(p.b[f],f),dst=feature(q.b[t],t);
 q.linear=p.linear-psqt[src]+psqt[dst];
 if(p.b[t]){
  int cap=feature(p.b[t],t);q.linear-=psqt[cap];
  for(int i=0;i<16;i++)q.acc[i]=p.acc[i]-inputWeights[src][i]-inputWeights[cap][i]+inputWeights[dst][i];
 }else{
  for(int i=0;i<16;i++)q.acc[i]=p.acc[i]-inputWeights[src][i]+inputWeights[dst][i];
 }
 if(type(p.b[f])==1&&t==p.ep&&!p.b[t])inputDelta(q,1+8*(p.side^1),t+(p.side?16:-16),-1);
 if(type(p.b[f])==6&&abs(t-f)==2){int rf=t>f?f+3:f-4,rt=t>f?f+1:f-1;inputDelta(q,4+8*p.side,rf,-1);inputDelta(q,4+8*p.side,rt,1);}
 q.extra[0]=0;
#endif
}
''' + s[b:]
s=s.replace('prune=exchange(p,m)<0;', 'prune=!exchangeGE(p,m,0);')
s=s.replace('   Pos q;if(!make(p,m,q,false))continue;prefetchTT(q.hash);legal++;', '''   // Non-PV quiet checks must survive the exchange filter. Capturing
   // checks and PV quiet sacrifices retain the previous coverage.
   if(stage&&beta-alpha==1&&!exchangeGE(p,m,0))continue;
   Pos q;if(!make(p,m,q,false))continue;prefetchTT(q.hash);legal++;''')
s=s.replace('AstraOpen15','AstraOpen16')
p.write_text(s)
p=Path('exchange.h');s=p.read_text();s+='''
// Cheap mathematically bounded cases before the full legal swap sequence.
// Search-only: never added to evaluation or passed to the network.
static bool exchangeGE(const Pos &p,int m,int threshold){
 int f=from(m),t=to(m),pc=p.b[f];
 int gain=val[type(p.b[t])];
 if(type(pc)==1&&t==p.ep&&!p.b[t])gain=val[1];
 if(promo(m))gain+=val[promo(m)]-val[1];
 if(gain<threshold)return false;
 int occupant=promo(m)?promo(m):type(pc);
 // On the first/eighth rank a recapturing pawn could itself promote;
 // don't use the simple one-piece lower bound there.
 if((t>>4)>0&&(t>>4)<7&&gain-val[occupant]>=threshold)return true;
 return exchange(p,m)>=threshold;
}
''';p.write_text(s)
p=Path('search_body.inc');s=p.read_text()
s=s.replace('if(exchange(p,m)<threshold-ev)continue;', 'if(!exchangeGE(p,m,threshold-ev))continue;')
s=s.replace('  int hs=quiet?quietHistory(p,m,ply):0;', '''  int hs=quiet?quietHistory(p,m,ply):0;
  // Near-promotion pawn moves are tactically forcing even without check.
  // This only controls search coverage, not the leaf score.
  int relativeRank=p.side?7-(to(m)>>4):(to(m)>>4);
  bool advancedPawn=quiet&&type(p.b[from(m)])==1&&relativeRank>=5;''')
s=s.replace('if(quiet&&m!=killers[ply][0]&&m!=killers[ply][1]){','if(quiet&&!advancedPawn&&m!=killers[ply][0]&&m!=killers[ply][1]){')
s=s.replace('if(depth<=4&&!promo(m)&&exchange(p,m)<(quiet?-65*depth:-100*depth))continue;', 'if(depth<=4&&!promo(m)&&!advancedPawn&&!exchangeGE(p,m,quiet?-65*depth:-100*depth))continue;')
s=s.replace('    if(improving)red--;','    if(improving)red--;\n    if(advancedPawn)red-=2;')
s=s.replace('    if(!abortSearch&&quiet)updateHistory(p,m,ply,score>alpha?min(600,depth*depth*8):-min(300,depth*depth*4));\n','')
p.write_text(s)
