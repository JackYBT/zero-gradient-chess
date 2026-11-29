from pathlib import Path
# Deterministic source edits only. No experiments, fitting, or parameter search.
p=Path('parallel_tt.h');s=p.read_text();s=s.replace('struct SearchContext {','struct RootRecord { int move=0,score=-31000; uint64_t work=0; };\nstruct SearchContext {\n RootRecord roots[256]{}; int rootCount=0; uint64_t rootWork=0;')
p.write_text(s)
p=Path('history.h');s=p.read_text();s=s.replace('int m,int ply){\n int prev=local->prevPiece[ply]*64+sq64(local->prevTo[ply]);','int m,int ply,int back=1){\n int at=ply-back+1;\n int prev=local->prevPiece[at]*64+sq64(local->prevTo[at]);',1)
s=s.replace('if(ply&&local->prevPiece[ply])h+=continuationEntry(p,m,ply);','for(int back:{1,2,4})if(ply>=back&&local->prevPiece[ply-back+1])\n  h+=continuationEntry(p,m,ply,back)/(back==1?1:back);')
s=s.replace('if(ply&&local->prevPiece[ply]){\n  int16_t &c=continuationEntry(p,m,ply);int b=bonus/2;', 'for(int back:{1,2,4})if(ply>=back&&local->prevPiece[ply-back+1]){\n  int16_t &c=continuationEntry(p,m,ply,back);int b=bonus/(back==1?2:back+1);')
p.write_text(s)
p=Path('engine.cpp');s=p.read_text();s=s.replace('static int order(const Pos&p,int m,int tm,int ply){if(m==tm)return 2000000;','''static int rootIndex(int m){for(int i=0;i<local->rootCount;i++)if(local->roots[i].move==m)return i;return -1;}
static void initRoot(const Pos &p){
 local->rootCount=0;local->rootWork=0;
 MoveList moves;gen(p,moves);for(int m:moves){Pos q;if(make(p,m,q,false))local->roots[local->rootCount++]={m,-31000,0};}
}
static int order(const Pos&p,int m,int tm,int ply){if(m==tm)return 2000000;''')
s=s.replace('prepareSearch(id);int last=0;', 'prepareSearch(id);initRoot(p);int last=0;')
s=s.replace('vector<thread> helpers;for(int id=1;', 'initRoot(p);\nvector<thread> helpers;for(int id=1;')
s=s.replace('if(!mt && d>=5 && (stable<2 || swing>60))target=soft*3/2;', '''if(!mt && d>=5){
  if(stable<2 || swing>60)target=soft*3/2;
  else if(stable>=4 && swing<20){
   int i=rootIndex(completed);
   double share=i>=0&&local->rootWork?double(local->roots[i].work)/local->rootWork:0.0;
   target=int(soft*max(0.65,min(1.2,1.35-share)));
  }
 }''')
s=s.replace('AstraOpen12','AstraOpen13')
p.write_text(s)
p=Path('move_picker.h');s=p.read_text();s=s.replace('while(moves.count){','''while(moves.count){
   if(ply==0){
    int best=0,bestScore=-2147483647;
    for(int i=0;i<moves.count;i++){
     int m=moves[i],r=rootIndex(m);
     int value=m==ttmove?2000000000:r>=0&&local->roots[r].score>-31000?
      64*local->roots[r].score:order(p,m,0,ply)-3000000;
     if(value>bestScore){bestScore=value;best=i;}
    }
    return remove(best);
   }''',1)
p.write_text(s)
p=Path('search_body.inc');s=p.read_text();s=s.replace('bool allowNull=true,int excluded=0)', 'bool allowNull=true,int excluded=0,bool cutNode=false)')
s=s.replace('ply+1,false);','ply+1,false,0,true);')
s=s.replace('ply+1);\n    if(abortSearch)return 0;\n    if(score>=threshold)', 'ply+1,true,0,true);\n    if(abortSearch)return 0;\n    if(score>=threshold)')
s=s.replace('int nd=depth-1+extension,score;', 'int nd=depth-1+extension,score;\n  uint64_t workStart=nodes;int moveAlpha=alpha;')
s=s.replace('if(hs>3500||m==killers[ply][0]||m==killers[ply][1])red--;\n    if(hs< -3500)red++;', '''if(cutNode)red++;
    if(m==killers[ply][0]||m==killers[ply][1])red--;
    red-=max(-2,min(2,hs/5000));''')
s=s.replace('score=-search(q,nd-red,-alpha-1,-alpha,ply+1);', 'score=-search(q,nd-red,-alpha-1,-alpha,ply+1,true,0,true);')
s=s.replace('if(score>alpha&&red)score=-search(q,nd,-alpha-1,-alpha,ply+1);', 'if(score>alpha&&red)score=-search(q,nd,-alpha-1,-alpha,ply+1,true,0,!cutNode);')
s=s.replace('if(abortSearch)return 0;\n  if(score>best)', '''if(abortSearch)return 0;
  if(ply==0){
   int ri=rootIndex(m);uint64_t spent=nodes-workStart;
   local->rootWork+=spent;
   if(ri>=0){local->roots[ri].work+=spent;local->roots[ri].score=score>moveAlpha?score:min(score,moveAlpha);}
  }
  if(score>best)''')
p.write_text(s)

# Keep the quiescence signature separate from the principal search.
p=Path("search_body.inc");s=p.read_text().replace("qsearch(q,-threshold,-threshold+1,ply+1,true,0,true)","qsearch(q,-threshold,-threshold+1,ply+1)").replace("if(legal==1)score=-search(q,nd,-beta,-alpha,ply+1);","if(legal==1)score=-search(q,nd,-beta,-alpha,ply+1,true,0,!pv&&!cutNode);");p.write_text(s)
