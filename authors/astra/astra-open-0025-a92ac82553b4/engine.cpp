#include <algorithm>
#include <atomic>
#include <thread>
#include <array>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <iostream>
#include <memory>
#include <sstream>
#include <string>
#include <vector>
#ifdef CLASSICAL_BRANCH
#include "network.h"
#else
#include "pure_network.h"
#endif
using namespace std;
#ifdef CLASSICAL_BRANCH
#include "extra_net.h"
#else
static constexpr int ExtraN=1;
static void initExtra(){}
static void updateExtra(short*,int,int){}
static int forwardExtra(const short*){return 0;}
#endif
#include "board_tables.h"
using U64=uint64_t;
static U64 keys[16][128], castleKeys[16], epKeys[128], sideKey;
static int val[7]={0,100,320,335,500,950,20000}; // search ordering only
static int color(int p){return p>>3;} static int type(int p){return p&7;}
struct Pos { uint64_t bb[16]{}, occ[2]{}; int8_t b[128]{}; mutable int checked=-1; mutable bool pinsReady=false; mutable uint64_t pins=0; int side=0,castle=0,ep=-1,half=0,king[2]={4,116}; U64 hash=0; float acc[16]{},linear=0; short extra[ExtraN]{}; };
static int feature(int p,int s){return (color(p)*6+type(p)-1)*64+(s>>4)*8+(s&7);}
struct BaseEdge { int unit; float weight; };
static vector<BaseEdge> baseEdges[768];
#ifndef CLASSICAL_BRANCH
alignas(64) static float inputWeights[768][16];
#endif
static void initBase(){
#ifndef CLASSICAL_BRANCH
 initPure();
#endif
for(int f=0;f<768;f++)for(int i=0;i<16;i++){
#ifdef CLASSICAL_BRANCH
 if(w1[i][f]!=0)baseEdges[f].push_back({i,w1[i][f]});
#else
 inputWeights[f][i]=w1[i][f];
#endif
}}
static void inputDelta(Pos &p,int pc,int sq,int sign){
 if(!pc)return;int f=feature(pc,sq);p.linear+=sign*psqt[f];updateExtra(p.extra,f,sign);
 #ifdef CLASSICAL_BRANCH
 for(const auto&e:baseEdges[f])p.acc[e.unit]+=sign*e.weight;
#else
 for(int i=0;i<16;i++)p.acc[i]+=sign*inputWeights[f][i];
#endif
}
static void change(Pos &p,int s,int pc,bool neural=true){
 int old=p.b[s];uint64_t bit=1ULL<<sq64(s);
 if(old){if(neural)inputDelta(p,old,s,-1);p.hash^=keys[old][s];p.bb[old]^=bit;p.occ[color(old)]^=bit;}
 p.b[s]=pc;
 if(pc){if(neural)inputDelta(p,pc,s,1);p.hash^=keys[pc][s];p.bb[pc]^=bit;p.occ[color(pc)]^=bit;if(type(pc)==6)p.king[color(pc)]=s;}
}
static void updateMoveNet(const Pos &p,int m,Pos &q){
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
#ifdef CLASSICAL_BRANCH
static int classicalEval(const Pos &p);
#endif
#ifdef HYBRID_BRANCH
#include "hybrid_eval.h"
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
#ifdef HYBRID_BRANCH
 out+=Hybrid::eval(p);
#endif
 return int(p.side?-out:out);
}
static bool attacked(const Pos&p,int s,int c){
 int t=sq64(s),off=8*c;
 if((pawnBB[c^1][t]&p.bb[off+1])||(knightBB[t]&p.bb[off+2])||(kingBB[t]&p.bb[off+6]))return true;
 uint64_t occ=p.occ[0]|p.occ[1];
 return (sliderAttack(t,3,occ)&(p.bb[off+3]|p.bb[off+5]))||(sliderAttack(t,4,occ)&(p.bb[off+4]|p.bb[off+5]));
}
static bool check(const Pos&p){if(p.checked<0)p.checked=attacked(p,p.king[p.side],p.side^1);return p.checked;}
// A legality cache only, never supplied to either evaluator. Remove friendly
// blockers to find enemy sliders, then retain rays with exactly one blocker.
static uint64_t pinnedPieces(const Pos &p){
 if(p.pinsReady)return p.pins;
 p.pinsReady=true;p.pins=0;
 int k=sq64(p.king[p.side]),off=8*(p.side^1);
 uint64_t own=p.occ[p.side],enemy=p.occ[p.side^1];
 uint64_t sliders=(sliderAttack(k,3,enemy)&(p.bb[off+3]|p.bb[off+5]))|
                  (sliderAttack(k,4,enemy)&(p.bb[off+4]|p.bb[off+5]));
 while(sliders){int s=popSquare(sliders);uint64_t b=betweenBB[k][s]&own;
  if(b&&!(b&(b-1)))p.pins|=b;
 }
 return p.pins;
}

#ifdef CLASSICAL_BRANCH
#include "classical_eval.h"
#endif
static int move(int f,int t,int pr=0){return f|(t<<7)|(pr<<14);}static int from(int m){return m&127;}static int to(int m){return(m>>7)&127;}static int promo(int m){return(m>>14)&7;}
static bool capture(const Pos&p,int m){return p.b[to(m)]||(type(p.b[from(m)])==1&&to(m)==p.ep);}
// Fixed-capacity lists avoid allocation in recursive move generation.
struct MoveList {
 int data[256], count=0;
 void push_back(int m){data[count++]=m;}
 int* begin(){return data;} int* end(){return data+count;}
 const int* begin()const{return data;} const int* end()const{return data+count;}
 size_t size()const{return count;} int& operator[](size_t i){return data[i];}
};
static void gen(const Pos&p,MoveList&v,bool caps=false,bool quietsOnly=false){
 int side=p.side,off=side*8;uint64_t occ=p.occ[0]|p.occ[1],enemy=p.occ[side^1]&~p.bb[(side^1)*8+6];
 uint64_t pawns=p.bb[off+1];
 while(pawns){int s64=popSquare(pawns),s=sq88(s64),d=side?-16:16,t=s+d;
  bool prom=(s64/8)==(side?1:6);
  if(!(t&0x88)&&!p.b[t]){if(prom){if(!quietsOnly)for(int r=5;r>=2;r--)v.push_back(move(s,t,r));}
   else if(!caps){v.push_back(move(s,t));if(s64/8==(side?6:1)&&!p.b[t+d])v.push_back(move(s,t+d));}}
  uint64_t targets=quietsOnly?0:pawnBB[side][s64]&(enemy|(p.ep>=0?(1ULL<<sq64(p.ep)):0ULL));
  while(targets){t=sq88(popSquare(targets));if(prom){for(int r=5;r>=2;r--)v.push_back(move(s,t,r));}else v.push_back(move(s,t));}
 }
 for(int ty=2;ty<=6;ty++){
  uint64_t pieces=p.bb[off+ty];while(pieces){int s64=popSquare(pieces),s=sq88(s64);
   uint64_t a=ty==2?knightBB[s64]:ty==6?kingBB[s64]:sliderAttack(s64,ty,occ);
   a&=quietsOnly?~occ:caps?enemy:~(p.occ[side]|p.bb[(side^1)*8+6]);
   while(a)v.push_back(move(s,sq88(popSquare(a))));
  }
 }
 if(!caps){int base=side?112:0,mask=side?4:1,s=base+4;
  if(p.king[side]==s&&!attacked(p,s,side^1)){
   if((p.castle&mask)&&p.b[base+7]==4+off&&!p.b[base+5]&&!p.b[base+6]&&!attacked(p,base+5,side^1)&&!attacked(p,base+6,side^1))v.push_back(move(s,base+6));
   if((p.castle&(mask*2))&&p.b[base]==4+off&&!p.b[base+1]&&!p.b[base+2]&&!p.b[base+3]&&!attacked(p,base+3,side^1)&&!attacked(p,base+2,side^1))v.push_back(move(s,base+2));
  }
 }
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

}
static bool make(const Pos&p,int m,Pos&q,bool neural=true){memcpy(&q,&p,offsetof(Pos,acc));int f=from(m),t=to(m),pc=p.b[f],capt=p.b[t],ty=type(pc);q.hash^=castleKeys[q.castle];if(q.ep>=0)q.hash^=epKeys[q.ep];q.ep=-1;q.half++;if(capt||ty==1)q.half=0;change(q,f,0,false);if(ty==1&&t==p.ep&&!capt)change(q,t+(p.side?16:-16),0,false);change(q,t,promo(m)?promo(m)+p.side*8:pc,false);if(ty==6&&abs(t-f)==2){int rf=t>f?f+3:f-4,rt=t>f?f+1:f-1;change(q,rf,0,false);change(q,rt,4+8*p.side,false);}if(ty==1&&abs(t-f)==32)q.ep=(f+t)/2;if(ty==6)q.castle&=p.side?3:12;for(int s:{f,t}){if(s==0)q.castle&=~2;if(s==7)q.castle&=~1;if(s==112)q.castle&=~8;if(s==119)q.castle&=~4;}q.hash^=castleKeys[q.castle];if(q.ep>=0)q.hash^=epKeys[q.ep];q.side^=1;q.checked=-1;q.pinsReady=false;q.hash^=sideKey;
// Unpinned nonking moves cannot expose their king. En passant removes a
// second square and must always undergo the full legality test.
bool fullTest=ty==6||(ty==1&&t==p.ep&&!capt)||check(p)||(pinnedPieces(p)&(1ULL<<sq64(f)));
if(fullTest&&attacked(q,q.king[p.side],q.side))return false;if(neural)updateMoveNet(p,m,q);return true;}
static Pos fen(const string&str){Pos p;istringstream in(str);string board,side,cs,ep;in>>board>>side>>cs>>ep>>p.half;int s=112;for(char c:board){if(c=='/'){s-=24;continue;}if(c>='1'&&c<='8'){s+=c-'0';continue;}string names=" PNBRQK";int pc=names.find(toupper(c));if(islower(c))pc+=8;change(p,s++,pc);}p.side=side=="b";for(char c:cs){if(c=='K')p.castle|=1;if(c=='Q')p.castle|=2;if(c=='k')p.castle|=4;if(c=='q')p.castle|=8;}if(ep!="-"&&ep.size()==2)p.ep=(ep[1]-'1')*16+ep[0]-'a';p.hash^=castleKeys[p.castle];if(p.ep>=0)p.hash^=epKeys[p.ep];if(p.side)p.hash^=sideKey;return p;}
static string text(int m){if(!m)return "0000";string s;for(int x:{from(m),to(m)}){s+=char('a'+(x&7));s+=char('1'+(x>>4));}if(promo(m))s+="  nbrq"[promo(m)];return s;}

#include "exchange.h"
#include "parallel_tt.h"
static vector<U64>past;
static atomic<bool> stopRequested{false};
static chrono::steady_clock::time_point deadline;
static bool expired(){if((++nodes&1023)==0&&(stopRequested.load(memory_order_relaxed)||chrono::steady_clock::now()>=deadline))abortSearch=true;return abortSearch;}
static bool repetition(const Pos&p,int ply){if(p.half>=100)return true;for(int i=ply-2;i>=0&&ply-i<=p.half;i-=2)if(path[i]==p.hash)return true;int cnt=0;for(int i=int(past.size())-2;i>=0&&ply+int(past.size())-1-i<=p.half;i--)if(past[i]==p.hash&&++cnt>=2)return true;return false;}
// Exact sufficient dead-position cases under the rules, not evaluation.
static bool deadPosition(const Pos &p){
 if(p.bb[1]|p.bb[9]|p.bb[4]|p.bb[12]|p.bb[5]|p.bb[13])return false;
 uint64_t bishops=p.bb[3]|p.bb[11],knights=p.bb[2]|p.bb[10];
 uint64_t minors=bishops|knights;
 if(!(minors&(minors-1)))return true;
 if(knights)return false;
 constexpr uint64_t dark=0xAA55AA55AA55AA55ULL;
 return !(bishops&dark)||!(bishops&~dark);
}
// Probe for an actual stalemate in sparse endings before using stand pat.
// These tests return only a rule-terminal result; no positional score.
static bool sparseStalemate(const Pos &p){
 if(__builtin_popcountll(p.occ[p.side])>3)return false;
 // Try king destinations without generating all other piece moves.
 int king=p.king[p.side];
 uint64_t targets=kingBB[sq64(king)]&~(p.occ[p.side]|p.bb[8*(p.side^1)+6]);
 while(targets){Pos q;if(make(p,move(king,sq88(popSquare(targets))),q,false))return false;}
 MoveList v;gen(p,v);
 for(int m:v){Pos q;if(make(p,m,q,false))return false;}
 return true;
}
#include "history.h"
static int &captureHistory(const Pos &p,int m){
 return local->captureHist[p.b[from(m)]][sq64(to(m))][type(p.b[to(m)])];
}
static void updateCaptureHistory(const Pos &p,int m,int bonus){
 int &h=captureHistory(p,m);h+=bonus-h*abs(bonus)/16384;
}
static int rootIndex(int m){for(int i=0;i<local->rootCount;i++)if(local->roots[i].move==m)return i;return -1;}
static void initRoot(const Pos &p){
 local->rootCount=0;local->rootWork=0;
 MoveList moves;gen(p,moves);for(int m:moves){Pos q;if(make(p,m,q,false))local->roots[local->rootCount++]={m,-31000,0};}
}
static int order(const Pos&p,int m,int tm,int ply){if(m==tm)return 2000000;if(capture(p,m))return ((val[type(p.b[to(m)])]<val[type(p.b[from(m)])]&&exchange(p,m)<0)?-100000:1000000)+val[type(p.b[to(m)])]*16-val[type(p.b[from(m)])]+val[promo(m)]+captureHistory(p,m);if(promo(m))return 900000+val[promo(m)];if(m==killers[ply][0])return 800000;if(m==killers[ply][1])return 799999;if(ply&&m==local->counter[local->prevPiece[ply]][local->prevTo[ply]])return 700000;return quietHistory(p,m,ply)+(local->id?int((uint32_t(m)*uint32_t(local->id*17+3))%31)-15:0);}
static void sortmoves(const Pos&p,MoveList&v,int tm,int ply){pair<int,int> a[256];int n=0;for(int m:v)a[n++]={order(p,m,tm,ply),m};sort(a,a+n,[](const auto&a,const auto&b){return a.first>b.first;});for(size_t i=0;i<v.size();i++)v[i]=a[i].second;}
static void prefetchTT(uint64_t hash){
#if defined(__GNUC__) || defined(__clang__)
 __builtin_prefetch(&tt[hash&(ttSize-4)],0,1);
#endif
}
static int ttScore(const Entry&e,int ply){int s=e.score;return s>29000?s-ply:s< -29000?s+ply:s;}
static void store(const Pos&p,int depth,int score,int move,int flag,int ply){
 Entry e=probeTT(p.hash);
 if(e.key==p.hash&&e.age==ttGeneration&&depth<e.depth-2)return;
 if(!move&&e.key==p.hash)move=e.move;
 e.key=p.hash;e.age=ttGeneration;e.depth=min(depth,125);
 e.score=score>29000?score+ply:score< -29000?score-ply:score;
 e.move=move;e.flag=flag;writeTT(e);
}
// Generate plausible quiet checks without making every quiet move.
// Direct checks use an occupancy with the source vacated; discovered checks
// retain every move of the sole friendly blocker. Legality is still tested.
static void quietCheckCandidates(const Pos &p,MoveList &out){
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
static bool pseudoLegal(const Pos &p,int m);
static int qsearch(const Pos&p,int alpha,int beta,int ply,int qdepth=0){
 if(expired())return 0;if(ply>=100)return evaluate(p);
 path[ply]=p.hash;if(repetition(p,ply)||deadPosition(p))return 0;
 int orig=alpha,tm=0;Entry e=probeTT(p.hash);
 if(e.key==p.hash){tm=e.move;int s=ttScore(e,ply);if(p.half<90&&e.depth>=(qdepth>=0?0:-1)&&(e.flag==0||(e.flag==1&&s>=beta)||(e.flag==2&&s<=alpha)))return s;}
 bool ck=check(p);if(!ck&&sparseStalemate(p))return 0;
 int stand=evaluate(p);
 int best=ck?-31000:stand,bm=0;
 if(!ck){if(stand>=beta){store(p,qdepth>=0?0:-1,stand,0,1,ply);return stand;}alpha=max(alpha,stand);}
 MoveList v;gen(p,v,!ck);int legal=0;
 int scores[256];for(int i=0;i<v.count;i++)scores[i]=order(p,v[i],tm,ply);
 for(int stage=0;stage<2;stage++){
  if(stage){
   if(ck||qdepth<0||alpha>=beta)break;
   v.count=0;quietCheckCandidates(p,v);
  }
  for(int mi=0;mi<v.count;mi++){
   // Incremental selection: a first-capture cutoff need not sort siblings.
   if(!stage){int bestIndex=mi;for(int j=mi+1;j<v.count;j++)if(scores[j]>scores[bestIndex])bestIndex=j;
    swap(v[mi],v[bestIndex]);swap(scores[mi],scores[bestIndex]);}
   int m=v[mi];bool prune=false;
   if(!ck&&!stage&&!promo(m)&&to(m)!=p.ep){
    prune=stand+val[type(p.b[to(m)])]+180<alpha;
    if(!prune&&val[type(p.b[to(m)])]<val[type(p.b[from(m)])])prune=exchange(p,m)<0;
    if(prune&&qdepth < -2)continue;
   }
   Pos q;if(!make(p,m,q,false))continue;legal++;
   if((stage||prune)&&!check(q))continue;
   prefetchTT(q.hash);updateMoveNet(p,m,q);local->prevPiece[ply+1]=p.b[from(m)];local->prevTo[ply+1]=to(m);
   int score=-qsearch(q,-beta,-alpha,ply+1,qdepth-1);if(abortSearch)return 0;
   if(score>best){best=score;bm=m;}alpha=max(alpha,score);if(alpha>=beta)break;
  }
 }

 if(ck&&!legal)return -30000+ply;
 store(p,qdepth>=0?0:-1,best,bm,best>=beta?1:best<=orig?2:0,ply);return best;
}
#include "move_picker.h"
#include "search_body.inc"
static void prepareSearch(int id){
 local=&contexts[id];local->id=id;local->doneDepth=0;local->doneMove=0;local->rootDepth=1;nodes=0;abortSearch=false;rootBest=0;
 for(auto &a:hist)for(auto &b:a)for(int &h:b)h/=2;
 for(auto &a:local->captureHist)for(auto &b:a)for(int &h:b)h/=2;
 memset(killers,0,sizeof(killers));
 memset(local->prevPiece,0,sizeof(local->prevPiece));
}
static void helperSearch(Pos p,int id,int maxDepth){
 prepareSearch(id);initRoot(p);int last=0;
 for(int d=1;d<=maxDepth&&!stopRequested.load(memory_order_relaxed);d++){
  int delta=40,a=d>=4?last-delta:-31000,b=d>=4?last+delta:31000;
  if(d>=5&&(d+id)%4==0)continue;
  local->rootDepth=d;int score=0;
  while(true){score=search(p,d,a,b,0);if(abortSearch)break;
   if(score<=a&&a>-31000)a=max(-31000,min(a-delta,score-delta));
   else if(score>=b&&b<31000)b=min(31000,max(b+delta,score+delta));
   else break;delta=min(16000,delta*2);
  }
  if(abortSearch)break;last=score;local->doneDepth=d;local->doneScore=score;local->doneMove=rootBest;
 }
}
static void go(const Pos&p,const string&cmd){++ttGeneration;prepareSearch(0);istringstream in(cmd);string x;int wt=1000,bt=1000,wi=0,bi=0,mt=0,moves=0,maxDepth=60;bool unbounded=false,timed=false;while(in>>x){if(x=="infinite")unbounded=true;else if(x=="wtime"){in>>wt;timed=true;}else if(x=="btime"){in>>bt;timed=true;}else if(x=="winc")in>>wi;else if(x=="binc")in>>bi;else if(x=="movetime")in>>mt;else if(x=="movestogo")in>>moves;else if(x=="depth"){in>>maxDepth;unbounded=true;}}
int time=p.side?bt:wt,inc=p.side?bi:wi;int soft=mt?max(1,mt-5):max(1,min(time/5,time/(moves?moves:28)+inc*3/4));int hard=mt?soft:max(1,min(time-25,soft*3));if(unbounded&&!timed&&!mt){soft=86400000;hard=soft;}maxDepth=max(1,min(90,maxDepth));auto start=chrono::steady_clock::now();deadline=start+chrono::milliseconds(hard);nodes=0;abortSearch=false;rootBest=0;MoveList v;gen(p,v);for(int m:v){Pos q;if(make(p,m,q)){rootBest=m;break;}}int completed=rootBest,last=0,stable=0;
initRoot(p);
// A forced root move does not need an entire timed search allocation.
if(local->rootCount==0 || (local->rootCount==1&&timed&&!mt&&!unbounded)){
 cout<<"bestmove "<<text(local->rootCount?local->roots[0].move:0)<<endl;return;
}
vector<thread> helpers;for(int id=1;id<numThreads;id++)helpers.emplace_back(helperSearch,p,id,maxDepth);
for(int d=1;d<=maxDepth;d++){
 int delta=40,a=d>=4?last-delta:-31000,b=d>=4?last+delta:31000;
 local->rootDepth=d;int score=0;
 while(true){
  score=search(p,d,a,b,0);
  if(abortSearch)break;
  if(score<=a && a>-31000){
   a=max(-31000,min(a-delta,score-delta));
  }else if(score>=b && b<31000){
   b=min(31000,max(b+delta,score+delta));
  }else break;
  delta=min(16000,delta*2);
 }
 if(abortSearch)break;
 stable=(completed==rootBest)?stable+1:0;
 int swing=abs(score-last);
 completed=rootBest;last=score;local->doneDepth=d;local->doneScore=score;local->doneMove=completed;
 auto elapsed=chrono::duration_cast<chrono::milliseconds>(chrono::steady_clock::now()-start).count();
 cout<<"info depth "<<d<<" score cp "<<score<<" nodes "<<nodes<<" time "<<elapsed<<" pv "<<text(completed)<<endl;
 // Root instability may use more of the existing hard budget. Fixed
 // movetime remains a fixed deadline, independent of these decisions.
 int target=soft;
 if(!mt && d>=5){
  if(stable<2 || swing>60)target=soft*3/2;
  else if(stable>=4 && swing<20){
   int i=rootIndex(completed);
   double share=i>=0&&local->rootWork?double(local->roots[i].work)/local->rootWork:0.0;
   target=int(soft*max(0.65,min(1.2,1.35-share)));
  }
 }
 if(elapsed>=target||abs(score)>29000)break;
}
stopRequested=true;for(auto &t:helpers)t.join();
// Only completed aspiration iterations vote. Ignore substantially shallower
// results, and cap the influence of an optimistic score. Depth alone is not
// sufficient evidence to replace a move supported by several workers.
int selected=0,maxDone=0,minScore=31000;
for(int id=0;id<numThreads;id++)if(contexts[id].doneMove)
 maxDone=max(maxDone,contexts[id].doneDepth);
for(int id=0;id<numThreads;id++)if(contexts[id].doneMove&&contexts[id].doneDepth>=maxDone-2)
 minScore=min(minScore,contexts[id].doneScore);
long long bestVote=-1;
for(int id=0;id<numThreads;id++){
 const auto &candidate=contexts[id];
 if(!candidate.doneMove||candidate.doneDepth<maxDone-2)continue;
 long long votes=0;
 for(int j=0;j<numThreads;j++){
  const auto &v=contexts[j];
  if(v.doneMove!=candidate.doneMove||v.doneDepth<maxDone-2)continue;
  votes+=1LL*(v.doneDepth+1)*(v.doneDepth+1)*(32+min(96,max(0,v.doneScore-minScore)));
 }
 if(votes>bestVote||(votes==bestVote&&candidate.doneDepth>contexts[selected].doneDepth)){
  bestVote=votes;selected=id;
 }
}
if(contexts[selected].doneMove){
 completed=contexts[selected].doneMove;
 if(selected)cout<<"info depth "<<contexts[selected].doneDepth<<" score cp "<<contexts[selected].doneScore<<" pv "<<text(completed)<<endl;
}
cout<<"bestmove "<<text(completed)<<endl;}

int main(){thread worker;resizeTT(64);local=&contexts[0];initExtra();initBase();initBoardTables();initFastSliders();initReductions();
#ifdef HYBRID_BRANCH
Hybrid::init();
#endif
U64 seed=0x4d595df4d0f33173ULL;auto rnd=[&](){seed+=0x9e3779b97f4a7c15ULL;U64 z=seed;z=(z^(z>>30))*0xbf58476d1ce4e5b9ULL;z=(z^(z>>27))*0x94d049bb133111ebULL;return z^(z>>31);};for(auto &a:keys)for(auto &k:a)k=rnd();for(auto&k:castleKeys)k=rnd();for(auto&k:epKeys)k=rnd();sideKey=rnd();string start="rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";Pos p=fen(start);string line;while(getline(cin,line)){istringstream in(line);string cmd;in>>cmd;
if(cmd=="stop"){stopRequested=true;if(worker.joinable())worker.join();continue;}
if(cmd=="quit"){stopRequested=true;if(worker.joinable())worker.join();break;}
if(cmd=="position"||cmd=="ucinewgame"||cmd=="setoption"||cmd=="go"){if(worker.joinable())worker.join();}
if(cmd=="uci")cout<<"id name AstraOpen25\nid author OpenChess\noption name Hash type spin default 64 min 1 max 512\noption name Threads type spin default 1 min 1 max 8\nuciok"<<endl;else if(cmd=="isready")cout<<"readyok"<<endl;else if(cmd=="ucinewgame"){clearTT();for(auto &c:contexts)c=SearchContext{};past.clear();}else if(cmd=="setoption"){string word,name;int size=16;while(in>>word){if(word=="name")in>>name;if(word=="value")in>>size;}if(name=="Hash"){resizeTT(max(1,min(512,size)));}else if(name=="Threads")numThreads=max(1,min(8,size));}else if(cmd=="position"){string word;in>>word;if(word=="startpos"){p=fen(start);in>>word;}else if(word=="fen"){string fs,t;for(int i=0;i<6&&in>>t;i++)fs+=t+" ";p=fen(fs);in>>word;}past.clear();past.push_back(p.hash);if(word=="moves")while(in>>word){MoveList v;gen(p,v);for(int m:v)if(text(m)==word){Pos q;if(make(p,m,q)){p=q;past.push_back(p.hash);}break;}}}else if(cmd=="go"){stopRequested=false;worker=thread([p,line](){go(p,line);});}}
stopRequested=true;if(worker.joinable())worker.join();}
