// Hand-specified sparse clipped-ReLU network on 768 raw piece-square bits.
// All geometry below is used only to construct constant weights at startup.
// No position-dependent features, tuning, training, or external weights.
static constexpr int ExtraN=562;
struct ExtraEdge { short unit, weight; };
static std::vector<ExtraEdge> extraEdges[768];
static short extraBias[ExtraN],extraOut[ExtraN],extraCap[ExtraN];
static int extraCount=0;
static int extraUnit(int bias,int out,int cap){int i=extraCount++;extraBias[i]=bias;extraOut[i]=out;extraCap[i]=cap;return i;}
static void extraWeight(int u,int c,int t,int sq,int w){extraEdges[(c*6+t-1)*64+sq].push_back({short(u),short(w)});}
static void initExtra(){
 for(int c=0;c<2;c++){
  int sign=c?-1:1;
  for(int f=0;f<8;f++){
   int u=extraUnit(-1,-12*sign,8);
   for(int r=0;r<8;r++)extraWeight(u,c,1,r*8+f,1);
   u=extraUnit(0,-10*sign,1);
   for(int r=0;r<8;r++)for(int g=0;g<8;g++){
    if(g==f)extraWeight(u,c,1,r*8+g,1);
    if(abs(g-f)==1)extraWeight(u,c,1,r*8+g,-8);
   }
  }
  // Constant raw-input connectivity: two clipped units for each file.
  // No file occupancy is computed during inference.
  for(int f=0;f<8;f++)for(int layer=0;layer<2;layer++){
   int u=extraUnit(0,sign*(layer?8:12),2);
   for(int r=0;r<8;r++){
    extraWeight(u,c,4,r*8+f,1);
    extraWeight(u,c,1,r*8+f,-16);
    if(layer)extraWeight(u,c^1,1,r*8+f,-16);
   }
  }
  const int bonus[8]={0,0,8,16,30,55,90,0};
  for(int r=2;r<=6;r++)for(int f=0;f<8;f++){
   int u=extraUnit(0,sign*bonus[r],1);
   extraWeight(u,c,1,(c?7-r:r)*8+f,1);
   for(int rr=r+1;rr<8;rr++){
    int ar=c?7-rr:rr;
    for(int g=0;g<8;g++)if(abs(g-f)<=1)extraWeight(u,c^1,1,ar*8+g,-1);
    // A pawn behind another friendly pawn must not get the same bonus.
    extraWeight(u,c,1,ar*8+f,-1);
   }
  }
  for(int group=0;group<3;group++){
   int lo=group==0?0:group==1?3:5;
   int hi=group==0?2:group==1?4:7;
   int center=group==0?1:group==1?4:6;
   for(int f=center-1;f<=center+1;f++){
    int u=extraUnit(-2,-18*sign,2);
    for(int r=0;r<=1;r++)for(int g=lo;g<=hi;g++)extraWeight(u,c,6,(c?7-r:r)*8+g,2);
    for(int sq=0;sq<64;sq++)extraWeight(u,c^1,5,sq,2);
    extraWeight(u,c,1,(c?6:1)*8+f,-2);
    extraWeight(u,c,1,(c?5:2)*8+f,-1);
   }
  }
  // Two thresholds per 2x2 king region. These are fixed raw-input
  // matrices, not an attack map: no occupancy or rays are examined.
  for(int kr=0;kr<4;kr++)for(int kf=0;kf<4;kf++){
   for(int layer=0;layer<2;layer++){
    int u=extraUnit(-512-(layer?20:10),-sign*(layer?4:3),32);
    for(int dr=0;dr<2;dr++)for(int df=0;df<2;df++)
     extraWeight(u,c,6,(2*kr+dr)*8+2*kf+df,512);
    for(int sq=0;sq<64;sq++){
     int r=sq/8,f=sq%8;
     int dx=std::max(0,std::max(2*kf-f,f-(2*kf+1)));
     int dy=std::max(0,std::max(2*kr-r,r-(2*kr+1)));
     int d=std::max(dx,dy);
     for(int t=1;t<=5;t++){
      int w=t==5?4*std::max(0,3-d):t==4?2*std::max(0,2-d):t==1?2*std::max(0,1-d):2*std::max(0,2-d);
      if(w)extraWeight(u,c^1,t,sq,w);
     }
    }
   }
  }


  // Pawn/king conjunctions: constant rows over raw pawn, king, rook,
  // and queen bits. The negative major-piece columns gate these units
  // toward low-material positions; no phase or distances at inference.
  for(int r=1;r<=6;r++)for(int f=0;f<8;f++)for(int enemy=0;enemy<2;enemy++){
   int u=extraUnit(-128,sign*(enemy?-1:1),28);
   extraWeight(u,c,1,(c?7-r:r)*8+f,128);
   int target=c?6-r:r+1;
   for(int sq=0;sq<64;sq++){
    int distance=std::max(abs(sq/8-target),abs(sq%8-f));
    extraWeight(u,c^enemy,6,sq,4*(7-distance));
    for(int side=0;side<2;side++){
     extraWeight(u,side,5,sq,-64);
     extraWeight(u,side,4,sq,-16);
    }
   }
  }
  // A clipped conjunction of a pawn bit with neighboring pawn bits.
  // More advanced connected pawns receive larger output coefficients.
  const int support[8]={0,5,7,10,14,20,28,0};
  for(int r=1;r<=6;r++)for(int f=0;f<8;f++){
   int u=extraUnit(-4,sign*support[r],1);
   extraWeight(u,c,1,(c?7-r:r)*8+f,4);
   for(int df : {-1,1})if(f+df>=0&&f+df<8){
    extraWeight(u,c,1,(c?7-r:r)*8+f+df,1);
    extraWeight(u,c,1,(c?8-r:r-1)*8+f+df,1);
   }
  }
  // Occupied forward squares suppress excessive sixth/seventh-rank
  // optimism. These remain literal two-input clipped neural units.
  const int blocked[8]={0,0,0,0,12,24,48,0};
  for(int r=4;r<=6;r++)for(int f=0;f<8;f++){
   int u=extraUnit(-1,-sign*blocked[r],1);
   extraWeight(u,c,1,(c?7-r:r)*8+f,1);
   for(int t=1;t<=6;t++)extraWeight(u,c^1,t,(c?6-r:r+1)*8+f,1);
  }

 }
 if(extraCount!=ExtraN)std::abort();
}
static void updateExtra(short *acc,int f,int sign){for(const auto&e:extraEdges[f])acc[e.unit]+=sign*e.weight;}
static int forwardExtra(const short *acc){int out=0;for(int i=0;i<ExtraN;i++)out+=extraOut[i]*std::min(int(extraCap[i]),std::max(0,int(acc[i])+extraBias[i]));return out;}
