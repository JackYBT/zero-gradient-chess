from pathlib import Path
import subprocess
# Restore the author's measured one-CPU baseline ordering; no external source.
old=subprocess.check_output(['git','show','de4f6eafb937:move_picker.h'],text=True)
old=old.replace('int scores[256]{};bool hashReturned=false;', 'int scores[256];bool hashReturned=false;')
# remove() previously read uninitialized scores while removing the hash move.
old=old.replace('if(i>=0)remove(i);','if(i>=0){moves[i]=moves[--moves.count];}')
Path('move_picker.h').write_text(old)
p=Path('engine.cpp');s=p.read_text()
a=s.index('static void store(');b=s.index('// Generate plausible quiet checks',a)
s=s[:a]+'''static void store(const Pos&p,int depth,int score,int move,int flag,int ply){
 Entry e=probeTT(p.hash);
 if(e.key==p.hash&&e.age==ttGeneration&&depth<e.depth-2)return;
 if(!move&&e.key==p.hash)move=e.move;
 e.key=p.hash;e.age=ttGeneration;e.depth=min(depth,125);
 e.score=score>29000?score+ply:score< -29000?score-ply:score;
 e.move=move;e.flag=flag;writeTT(e);
}
'''+s[b:]
# Restore TT-led root ordering and helper aspiration of the best pure entry.
s=s.replace('int delta=24+8*id,','int delta=40,')
s=s.replace('AstraOpen24','AstraOpen25')
# Safely initialize scratch scores for root remove(), where no ordering scores
# are needed (root ranking uses RootRecord rather than scores[]).
p.write_text(s)
p=Path('move_picker.h');s=p.read_text().replace('if(!ply)gen(p,moves);','if(!ply){gen(p,moves);for(int i=0;i<moves.count;i++)scores[i]=0;}');p.write_text(s)
p=Path('search_body.inc');s=p.read_text();a=s.index(' // Root ordering remains');b=s.index(' int ev=evaluate(p)',a);s=s[:a]+s[b:]
# Keep checking captures in the tactical horizon rather than letting a losing
# nominal exchange suppress a forcing check. Only main-search SEE pruning is
# changed below: quiet moves need the cheap destination attack test before SEE.
# (Checking moves were already protected.)
s=s.replace('if(depth<=4&&!promo(m)&&exchange(p,m)<(quiet?-65*depth:-100*depth))continue;', '''if(depth<=4&&!promo(m)){
    // SEE is expensive. A quiet destination with no enemy attacker cannot
    // lose material in an exchange on that square. This test is search-only.
    bool needSee=!quiet||attacked(q,to(m),q.side);
    if(needSee&&exchange(p,m)<(quiet?-65*depth:-100*depth))continue;
   }''')
p.write_text(s)
