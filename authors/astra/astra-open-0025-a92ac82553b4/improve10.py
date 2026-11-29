from pathlib import Path
p=Path('engine.cpp')
s=p.read_text()
s=s.replace('static vector<BaseEdge> baseEdges[768];','static vector<BaseEdge> baseEdges[768];\n#ifndef CLASSICAL_BRANCH\nalignas(64) static float inputWeights[768][16];\n#endif')
s=s.replace('for(int f=0;f<768;f++)for(int i=0;i<16;i++)if(w1[i][f]!=0)baseEdges[f].push_back({i,w1[i][f]});}', '''for(int f=0;f<768;f++)for(int i=0;i<16;i++){
#ifdef CLASSICAL_BRANCH
 if(w1[i][f]!=0)baseEdges[f].push_back({i,w1[i][f]});
#else
 inputWeights[f][i]=w1[i][f];
#endif
}}''')
s=s.replace('for(const auto&e:baseEdges[f])p.acc[e.unit]+=sign*e.weight;','''#ifdef CLASSICAL_BRANCH
 for(const auto&e:baseEdges[f])p.acc[e.unit]+=sign*e.weight;
#else
 for(int i=0;i<16;i++)p.acc[i]+=sign*inputWeights[f][i];
#endif''')
a=s.index('static int evaluate(');b=s.index('static bool attacked',a)
s=s[:a]+'''#ifdef CLASSICAL_BRANCH
static int classicalEval(const Pos &p);
#endif
static int evaluate(const Pos &p){
 float h[16];for(int i=0;i<16;i++)h[i]=max(0.f,p.acc[i]+b1[i]);
 float out=p.linear+b3[0]+forwardExtra(p.extra);
#ifdef CLASSICAL_BRANCH
 for(int j=0;j<8;j++){float v=b2[j];for(int i=0;i<16;i++)v+=w2[j][i]*h[i];out+=max(0.f,v)*w3[j];}
 out+=classicalEval(p);
#else
 // Exact specialization of this build's sparse second affine layer.
 for(int j=0;j<8;j++)out+=max(0.f,b2[j]+h[4*(j/2)+j%2]+h[4*(j/2)+2+j%2])*w3[j];
#endif
 return int(p.side?-out:out);
}
''' +s[b:]
s=s.replace('static int move(int f', '''#ifdef CLASSICAL_BRANCH
#include "classical_eval.h"
#endif
static int move(int f''')
# Restrict pseudo-legal evasions before expensive scoring and copies.
a=s.index('\n}\nstatic bool make(',s.index('static void gen('))
s=s[:a]+'''
 if(check(p)){
  int k=sq64(p.king[side]);
  uint64_t attackers=(pawnBB[side][k]&p.bb[8*(side^1)+1])|
   (knightBB[k]&p.bb[8*(side^1)+2])|
   (sliderAttack(k,3,occ)&(p.bb[8*(side^1)+3]|p.bb[8*(side^1)+5]))|
   (sliderAttack(k,4,occ)&(p.bb[8*(side^1)+4]|p.bb[8*(side^1)+5]));
  uint64_t allowed=0;
  if(attackers && !(attackers&(attackers-1))){int c=__builtin_ctzll(attackers);allowed=attackers|betweenBB[k][c];}
  int n=0;
  for(int m:v)if(type(p.b[from(m)])==6 || (allowed&(1ULL<<sq64(to(m)))) || (type(p.b[from(m)])==1&&to(m)==p.ep))v.data[n++]=m;
  v.count=n;
 }
''' +s[a:]
# Qsearch: use captures first; quiet checks only after captures fail.
a=s.index(' MoveList v;gen(p,v,!ck&&qdepth<0)');b=s.index('\n if(ck&&!legal)',a)
s=s[:a]+''' MoveList v;gen(p,v,!ck);sortmoves(p,v,tm,ply);int legal=0;
 for(int stage=0;stage<2;stage++){
  if(stage){
   if(ck||qdepth<0||alpha>=beta)break;
   MoveList all;gen(p,all);v.count=0;
   // No quiet-history sorting in quiescence: these checks are considered
   // only after tactical moves fail to establish a cutoff.
   for(int m:all)if(!capture(p,m)&&!promo(m))v.push_back(m);
  }
  for(int m:v){
   if(!ck&&!stage&&!promo(m)&&to(m)!=p.ep){
    if(stand+val[type(p.b[to(m)])]+180<alpha)continue;
    if(val[type(p.b[to(m)])]<val[type(p.b[from(m)])]&&exchange(p,m)<0)continue;
   }
   Pos q;if(!make(p,m,q,false))continue;legal++;
   if(stage&&!check(q))continue;
   updateMoveNet(p,m,q);local->prevPiece[ply+1]=p.b[from(m)];local->prevTo[ply+1]=to(m);
   int score=-qsearch(q,-beta,-alpha,ply+1,qdepth-1);if(abortSearch)return 0;
   if(score>best){best=score;bm=m;}alpha=max(alpha,score);if(alpha>=beta)break;
  }
 }
''' +s[b:]
s=s.replace('AstraOpen9','AstraOpen10')
p.write_text(s)
# Simple deterministic geometry, not evaluation data.
p=Path('board_tables.h');s=p.read_text().replace('static uint64_t knightBB','static uint64_t betweenBB[64][64];\nstatic uint64_t knightBB')
s=s.replace('int a=abs(t%8-x),b=abs(t/8-y);','''int a=abs(t%8-x),b=abs(t/8-y);
   if(t!=s && (a==0||b==0||a==b)){
    int df=(t%8>x)-(t%8<x),dr=(t/8>y)-(t/8<y);
    for(int f=x+df,r=y+dr;r*8+f!=t;f+=df,r+=dr)betweenBB[s][t]|=1ULL<<(r*8+f);
   }''')
p.write_text(s)
