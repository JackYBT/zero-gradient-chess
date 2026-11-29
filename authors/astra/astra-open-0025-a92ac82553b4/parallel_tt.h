// Four-way shared transposition storage. XOR verification rejects torn pairs.
struct Entry { uint64_t key=0; int move=0; int16_t score=0; int8_t depth=-2; uint8_t flag=0,age=0; };
struct TTSlot { std::atomic<uint64_t> lock{0}, data{0}; };
static std::unique_ptr<TTSlot[]> tt;
static size_t ttSize=0;
static uint8_t ttGeneration=0;
static void resizeTT(int mb){size_t n=4;while(n*2*sizeof(TTSlot)<=size_t(mb)*1024*1024)n*=2;tt.reset(new TTSlot[n]);ttSize=n;}
static void clearTT(){for(size_t i=0;i<ttSize;i++){tt[i].lock.store(0,std::memory_order_relaxed);tt[i].data.store(0,std::memory_order_relaxed);}}
static Entry unpackTT(size_t i){
 TTSlot &slot=tt[i];uint64_t k=slot.lock.load(std::memory_order_acquire),d=slot.data.load(std::memory_order_relaxed);
 Entry e;if(!d)return e;
 e.key=k^d;e.move=int(d&131071);e.depth=int((d>>17)&255)-2;
 e.score=int16_t((d>>25)&65535);e.flag=(d>>41)&3;e.age=(d>>44)&255;return e;
}
static Entry probeTT(uint64_t hash){
 size_t start=hash&(ttSize-4);
 for(size_t i=start;i<start+4;i++){Entry e=unpackTT(i);if(e.key==hash)return e;}
 return Entry{};
}
static void writeTT(const Entry &e){
 size_t start=e.key&(ttSize-4),target=start;int worst=10000;
 for(size_t i=start;i<start+4;i++){
  Entry old=unpackTT(i);if(!old.key||old.key==e.key){target=i;break;}
  int merit=int(old.depth)-8*int(uint8_t(ttGeneration-old.age))+(old.flag==0?2:0);
  if(merit<worst){worst=merit;target=i;}
 }
 uint64_t d=uint64_t(e.move)|(uint64_t(int(e.depth)+2)<<17)|(uint64_t(uint16_t(e.score))<<25)|(uint64_t(e.flag)<<41)|(1ULL<<43)|(uint64_t(e.age)<<44);
 TTSlot &slot=tt[target];slot.data.store(d,std::memory_order_relaxed);slot.lock.store(e.key^d,std::memory_order_release);
}
struct RootRecord { int move=0,score=-31000; uint64_t work=0; };
struct SearchContext {
 RootRecord roots[256]{}; int rootCount=0; uint64_t rootWork=0;
 std::vector<int16_t> continuation=std::vector<int16_t>(1024*1024);
 int captureHist[16][64][7]{},rootDepth=1;
 int history[2][128][128]{}, killers[128][2]{}, counter[16][128]{};
 uint64_t path[128]{};int prevPiece[128]{},prevTo[128]{},evals[128]{};
 bool evalValid[128]{};
 uint64_t nodes=0;bool aborted=false;int rootBest=0,id=0,doneDepth=0,doneMove=0,doneScore=0;
};
static SearchContext contexts[8];
static thread_local SearchContext *local;
static int numThreads=1;
#define hist (local->history)
#define killers (local->killers)
#define path (local->path)
#define nodes (local->nodes)
#define abortSearch (local->aborted)
#define rootBest (local->rootBest)
