from pathlib import Path
p=Path('search_body.inc');s=p.read_text()
s=s.replace('if(!excluded&&ply&&!pv&&p.half<90&&e.depth>=depth&&(e.flag==0||(e.flag==1&&ts>=beta)||(e.flag==2&&ts<=alpha)))return ts;', '''if(!excluded&&ply&&!pv&&p.half<90&&e.depth>=depth&&(e.flag==0||(e.flag==1&&ts>=beta)||(e.flag==2&&ts<=alpha))){
   if(ts>=beta&&pseudoLegal(p,tm)&&!capture(p,tm)&&!promo(tm))
    updateHistory(p,tm,ply,min(900,depth*depth*12));
   return ts;
  }''')
s=s.replace('MoveList v;gen(p,v);MovePicker picker(p,v,tm,ply);','MoveList v;MovePicker picker(p,v,tm,ply);')
s=s.replace('if(score<sb)extension=1;\n   else if(sb>=beta&&!pv)return sb;', '''if(score<sb){
    extension=1;
    if(!pv&&score<sb-24&&ply<2*local->rootDepth)extension=2;
   }else if(sb>=beta&&!pv)return sb;
   else if(!pv&&cutNode&&ts>=beta)extension=-1;''')
s=s.replace('if(!pv&&depth>=5)red++;','if(!pv&&depth>=5)red++;\n    if(pv)red--;')
p.write_text(s)
p=Path('engine.cpp');s=p.read_text()
start=s.index('int selected=0;\nfor(int id=1;id<numThreads;id++)')
end=s.index('cout<<"bestmove "',start)
s=s[:start]+'''// Only completed aspiration iterations vote. Ignore substantially shallower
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
''' + s[end:]
s=s.replace('AstraOpen13','AstraOpen14')
p.write_text(s)
