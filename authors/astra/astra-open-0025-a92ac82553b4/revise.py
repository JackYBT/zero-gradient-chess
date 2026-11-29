# Deterministic source construction only; no games, data fitting or parameter search.
from pathlib import Path
old=Path('engine.cpp').read_text()
s=old.replace('#include "network.h"','#ifdef CLASSICAL_BRANCH\n#include "network.h"\n#else\n#include "pure_network.h"\n#endif')
s=s.replace('#include "extra_net.h"','#ifdef CLASSICAL_BRANCH\n#include "extra_net.h"\n#else\nstatic constexpr int ExtraN=1;\nstatic void initExtra(){}\nstatic void updateExtra(short*,int,int){}\nstatic int forwardExtra(const short*){return 0;}\n#endif')
s=s.replace('static void initBase(){','static void initBase(){\n#ifndef CLASSICAL_BRANCH\n initPure();\n#endif\n')
s=s.replace(' int f=m&127,t=(m>>7)&127;',' memcpy(q.acc,p.acc,sizeof(p.acc));q.linear=p.linear;memcpy(q.extra,p.extra,sizeof(p.extra));\n int f=m&127,t=(m>>7)&127;',1)
s=s.replace('Pos&q,bool neural=true){q=p;','Pos&q,bool neural=true){memcpy(&q,&p,offsetof(Pos,acc));')
s=s.replace('static int qsearch(const Pos&p,int alpha,int beta,int ply){','static int qsearch(const Pos&p,int alpha,int beta,int ply,int qdepth=0){')
s=s.replace('if(e.flag==0||(e.flag==1&&s>=beta)||(e.flag==2&&s<=alpha))return s;','if(e.depth>=(qdepth>=0?0:-1)&&(e.flag==0||(e.flag==1&&s>=beta)||(e.flag==2&&s<=alpha)))return s;')
s=s.replace('MoveList v;gen(p,v,!ck);sortmoves(p,v,tm,ply);int legal=0;','MoveList v;gen(p,v,!ck&&qdepth<0);sortmoves(p,v,tm,ply);int legal=0;')
s=s.replace('  bool badExchange=false,deltaPruned=false;','  bool quiet=!capture(p,m)&&!promo(m);\n  if(!ck&&quiet&&qdepth<0)continue;\n  bool badExchange=false,deltaPruned=false;')
s=s.replace('if((badExchange||deltaPruned)&&!check(q))continue;','if(!ck&&quiet&&!check(q))continue;if((badExchange||deltaPruned)&&!check(q))continue;')
s=s.replace('int score=-qsearch(q,-beta,-alpha,ply+1);','int score=-qsearch(q,-beta,-alpha,ply+1,qdepth-1);')
s=s.replace('store(p,0,best,bm,','store(p,qdepth>=0?0:-1,best,bm,')
s=s.replace('static void go(const Pos&p,const string&cmd){prepareSearch(0);','static void go(const Pos&p,const string&cmd){++ttGeneration;prepareSearch(0);')
s=s.replace('if(e.key==p.hash&&depth<e.depth-2)return;','if(e.key==p.hash&&e.age==ttGeneration&&depth<e.depth-2)return;')
s=s.replace('e.key=p.hash;e.depth=', 'e.key=p.hash;e.age=ttGeneration;e.depth=')
s=s.replace('AstraRayOpen8','AstraOpen9')
Path('engine.cpp').write_text(s)
# Retain the authored raw-input skip weights; remove all old hidden detectors
# from the PURE NET build entirely.
skip=Path('network.h').read_text().splitlines()[0]
Path('pure_network.h').write_text('''// PURE NET: dense smooth projections of raw piece/color/square inputs.
// All constants are authored. No detector for a chess relation is constructed.
// The linear residual is inherited from this program's own authored weights.
'''+skip+'''
static float w1[16][768], b1[16], w2[8][16], b2[8], w3[8], b3[1];
static void initPure(){
 const float channel[8][6]={
  {1.0f,0.6f,0.8f,0.3f,0.2f,0.1f},
  {0.6f,1.0f,0.7f,0.4f,0.2f,0.1f},
  {0.8f,0.5f,1.0f,0.5f,0.3f,0.1f},
  {0.5f,0.8f,0.6f,1.0f,0.4f,0.1f},
  {1.0f,0.5f,0.7f,0.4f,0.5f,0.2f},
  {0.7f,0.8f,0.5f,0.6f,0.3f,0.2f},
  {0.8f,0.6f,0.7f,0.3f,0.4f,0.2f},
  {0.6f,0.7f,0.8f,0.5f,0.3f,0.2f}
 };
 const float bias[8]={-2,-1,0,1,-2,-1,0,1};
 const float output[4]={2.0f,1.5f,1.0f,0.75f};
 for(int k=0;k<8;k++)for(int view=0;view<2;view++){
  int u=2*k+view;b1[u]=bias[k];
  for(int c=0;c<2;c++)for(int t=0;t<6;t++)for(int sq=0;sq<64;sq++){
   int rank=view?7-sq/8:sq/8;
   double x=(sq%8-3.5)/3.5,y=(rank-3.5)/3.5;
   // Smooth, overlapping global projections. No board-state branches,
   // move rules, pair conjunctions, attack masks or discrete thresholds.
   double a=1.0+0.30*std::cos((1+k%3)*1.5707963267948966*x)
                 +0.20*std::sin((1+k/3)*1.5707963267948966*y);
   w1[u][(c*6+t)*64+sq]=float(channel[k][t]*a*(c==view?1.0:-0.75));
  }
  w2[2*(k/2)+view][u]=1.0f;
 }
 for(int j=0;j<8;j++)w3[j]=(j%2?-1.0f:1.0f)*output[j/2];
}
''')
