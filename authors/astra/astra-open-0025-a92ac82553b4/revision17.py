from pathlib import Path
import subprocess
# Restore this author's best one-CPU search policy, not external engine code.
for name in ('search_body.inc','move_picker.h'):
    Path(name).write_text(subprocess.check_output(['git','show','de4f6ea:'+name],text=True))
p=Path('search_body.inc');s=p.read_text()
s=s.replace('if(depth<9)return score;', '''// Verify null fail-highs earlier in sparse nonpawn endings.
    uint64_t nonpawns=p.bb[8*p.side+2]|p.bb[8*p.side+3]|p.bb[8*p.side+4]|p.bb[8*p.side+5];
    bool sparse=(nonpawns&(nonpawns-1))==0;
    if(depth<9&&(!sparse||depth<6))return score;''')
s=s.replace('if(ply&&repetition(p,ply))return 0;', 'if(ply&&(repetition(p,ply)||deadPosition(p)))return 0;')
s=s.replace('Pos q;if(!make(p,m,q,false))continue;', 'Pos q;if(!make(p,m,q,false))continue;prefetchTT(q.hash);')
p.write_text(s)
p=Path('engine.cpp');s=p.read_text()
a=s.index('   // Non-PV quiet checks must survive')
b=s.index('   Pos q;',a)
s=s[:a]+s[b:]
s=s.replace('prune=!exchangeGE(p,m,0);','prune=exchange(p,m)<0;')
s=s.replace('if(repetition(p,ply))return 0;','if(repetition(p,ply)||deadPosition(p))return 0;')
# Rule-based terminal handling is separate from the unchanged network.
idx=s.index('#include "history.h"')
s=s[:idx]+'''// Exact sufficient dead-position cases under the rules, not evaluation.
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
 MoveList v;gen(p,v);
 // Kings first: finding one legal move is sufficient to rule out stalemate.
 for(int pass=0;pass<2;pass++)for(int m:v){
  if((type(p.b[from(m)])==6)!=(pass==0))continue;
  Pos q;if(make(p,m,q,false))return false;
 }
 return true;
}
''' +s[idx:]
s=s.replace('bool ck=check(p);int stand=evaluate(p),best=ck?-31000:stand,bm=0;', '''bool ck=check(p);
 if(!ck&&sparseStalemate(p))return 0;
 int stand=evaluate(p),best=ck?-31000:stand,bm=0;''')
s=s.replace('AstraOpen16','AstraOpen17')
p.write_text(s)
