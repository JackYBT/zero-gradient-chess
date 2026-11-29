// Authored bitboard move-generation tables; never used by evaluation.
static uint64_t betweenBB[64][64];
static uint64_t knightBB[64], kingBB[64], pawnBB[2][64], raysBB[64][8];
static int sq64(int s){return (s>>4)*8+(s&7);}
static int sq88(int s){return (s/8)*16+s%8;}
static int popSquare(uint64_t &b){int s=__builtin_ctzll(b);b&=b-1;return s;}
static void initBoardTables(){
 const int dx[8]={1,-1,0,0,-1,1,1,-1};
 const int dy[8]={0,0,1,-1,1,1,-1,-1};
 for(int s=0;s<64;s++){
  int x=s%8,y=s/8;
  for(int t=0;t<64;t++){
   int a=abs(t%8-x),b=abs(t/8-y);
   if(t!=s && (a==0||b==0||a==b)){
    int df=(t%8>x)-(t%8<x),dr=(t/8>y)-(t/8<y);
    for(int f=x+df,r=y+dr;r*8+f!=t;f+=df,r+=dr)betweenBB[s][t]|=1ULL<<(r*8+f);
   }
   if(a*b==2)knightBB[s]|=1ULL<<t;
   if(max(a,b)==1)kingBB[s]|=1ULL<<t;
   if(a==1&&t/8-y==1)pawnBB[0][s]|=1ULL<<t;
   if(a==1&&t/8-y==-1)pawnBB[1][s]|=1ULL<<t;
  }
  for(int d=0;d<8;d++)for(int f=x+dx[d],r=y+dy[d];f>=0&&f<8&&r>=0&&r<8;f+=dx[d],r+=dy[d])raysBB[s][d]|=1ULL<<(r*8+f);
 }
}
static uint64_t rayAttack(int s,int d,uint64_t occ){
 uint64_t ray=raysBB[s][d],block=ray&occ;
 if(block){int b=(d==0||d==2||d==4||d==5)?__builtin_ctzll(block):63-__builtin_clzll(block);ray^=raysBB[b][d];}
 return ray;
}
#include "fast_sliders.h"
static uint64_t sliderAttack(int s,int type,uint64_t occ){
 #ifdef HAS_TARGET_PEXT
 if(usePext)return pextSliders(s,type,occ);
#endif
 uint64_t a=0;int lo=type==3?4:0,hi=type==4?4:8;
 for(int d=lo;d<hi;d++)a|=rayAttack(s,d,occ);
 return a;
}
