// Search heuristics only: these values never enter neural evaluation.
static int reductions[101][256];
static int16_t &continuationEntry(const Pos&p,int m,int ply,int back=1){
 int at=ply-back+1;
 int prev=local->prevPiece[at]*64+sq64(local->prevTo[at]);
 int now=p.b[from(m)]*64+sq64(to(m));
 return local->continuation[prev*1024+now];
}
static int quietHistory(const Pos&p,int m,int ply){
 int h=hist[p.side][from(m)][to(m)];
 for(int back:{1,2,4})if(ply>=back&&local->prevPiece[ply-back+1])
  h+=continuationEntry(p,m,ply,back)/(back==1?1:back);
 return h;
}
static void updateHistory(const Pos&p,int m,int ply,int bonus){
 int &h=hist[p.side][from(m)][to(m)];h+=bonus-h*abs(bonus)/16384;
 for(int back:{1,2,4})if(ply>=back&&local->prevPiece[ply-back+1]){
  int16_t &c=continuationEntry(p,m,ply,back);int b=bonus/(back==1?2:back+1);
  c+=b-int(c)*abs(b)/8192;
 }
}
static void initReductions(){
 for(int d=1;d<=100;d++)for(int m=1;m<256;m++)
  reductions[d][m]=int(0.65+log(double(d))*log(double(m))/2.4);
}
