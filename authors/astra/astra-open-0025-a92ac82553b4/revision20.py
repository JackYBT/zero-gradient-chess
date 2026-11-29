# Manual revision script. No experiments, tuning, fitting or weight search.
from pathlib import Path
import subprocess

def old(name):
    return subprocess.check_output(['git','show','de4f6eafb93706a195b95c4824b42059adb082c3:'+name],text=True)

# Return to the best supplied one-CPU search policy and its move ordering.
for name in ['search_body.inc','move_picker.h','exchange.h']:
    Path(name).write_text(old(name))
p=Path('engine.cpp')
s=p.read_text()
base=old('engine.cpp')
a=base.index('static int qsearch(')
b=base.index('#include "move_picker.h"',a)
start=s.index('static int qsearch(')
end=s.index('#include "move_picker.h"',start)
s=s[:start]+base[a:b]+s[end:]
s=s.replace('if(repetition(p,ply))return 0;', 'if(repetition(p,ply)||deadPosition(p))return 0;')
s=s.replace('bool ck=check(p);int stand=evaluate(p)', 'bool ck=check(p);if(!ck&&sparseStalemate(p))return 0;int stand=evaluate(p)')
# The restored picker uses the original full SEE interface.
s=s.replace('!exchangeGE(p,m,0)','exchange(p,m)<0')
# Retain deeper and exact same-position results over shallow bounds across
# root searches, rather than discarding them as soon as the age changes.
start=s.index('static void store(')
end=s.index('// Generate plausible quiet checks',start)
s=s[:start]+'''static void store(const Pos&p,int depth,int score,int move,int flag,int ply){
 Entry e=probeTT(p.hash);
 if(e.key==p.hash){
  int age=int(uint8_t(ttGeneration-e.age));
  // A prior exact result has a modest retention advantage. An incoming
  // exact result can still replace it at nearly comparable depth.
  int protectedDepth=int(e.depth)+(e.flag==0?2:0)-2*min(age,8);
  if(flag!=0 && depth+2<protectedDepth)return;
  if(flag==0 && depth+4<protectedDepth)return;
  if(!move)move=e.move;
 }
 e.key=p.hash;e.age=ttGeneration;e.depth=min(depth,125);
 e.score=score>29000?score+ply:score< -29000?score-ply:score;
 e.move=move;e.flag=flag;writeTT(e);
}
''' + s[end:]
s=s.replace('AstraOpen19','AstraOpen20')
p.write_text(s)

p=Path('search_body.inc');s=p.read_text()
s=s.replace('if(ply&&repetition(p,ply))return 0;', 'if(ply&&(repetition(p,ply)||deadPosition(p)))return 0;')
# A recursive singular verification shares the same stack index. Preserve
# the raw network score in improving history, not a TT-substituted bound.
s=s.replace('int ev=evaluate(p);local->evals[ply]=ev;', 'int rawEval=evaluate(p),ev=rawEval;local->evals[ply]=rawEval;')
s=s.replace('local->evals[ply]=ev;','local->evals[ply]=rawEval;')
# Improving comparisons must not use stale slots from a previous branch
# when the ancestor was checked; remember whether each static score is valid.
s=s.replace('bool improving=ply>=2&&!ck&&ev>local->evals[ply-2];',
'''local->evalValid[ply]=!ck;
 bool improving=ply>=2&&!ck&&local->evalValid[ply-2]&&rawEval>local->evals[ply-2];''')
s=s.replace('local->evals[ply]=rawEval;\n  }', 'local->evals[ply]=rawEval;local->evalValid[ply]=!ck;\n  }')
p.write_text(s)
p=Path('parallel_tt.h');s=p.read_text().replace('uint64_t nodes=0;bool aborted=false;', 'bool evalValid[128]{};\n uint64_t nodes=0;bool aborted=false;')
p.write_text(s)
