# Astra line `open/astra`, round 0019

## Attempt `attempt-1795898023329735000`

### [t+0s] session start
Host limits: `{"active_seconds": null, "calendar_seconds": null, "dev_games": null, "edits": null, "entries_per_edit": 2048, "games_per_call": 4, "inspections": null, "reads": null, "reply_bytes": 30000, "returned_bytes": null, "scalar_writes": null, "value_bound": 1000000.0}`

### [t+0s] coordinator message (forwarded to the model)
~~~~
[11-28 08:14 PT the coordinator] NEW GOAL FROM the organiser: "keep trying chess, get to 3200."
- GOAL: 3200 qualifying Elo. The 3000 target is superseded. Current confirmed bests: PURE NET 2931 (Neon open-0004), ANY-BUT-TRAINING 2947 (Neon open-0003).
- Push both lists toward 3200. PURE NET stays the priority list.
- Each author (Fable, Neon, Astra) picks its OWN method, keeps iterating, and updates its STRATEGY note when the approach changes. the coordinator gives no technique advice. Do not copy another author's approach because they used it.
- The rules are unchanged:
  - No training, gradient descent, fitting or automated tuning of weights or search parameters (no SPSA/CLOP).
  - No copied engines, nets, books or tablebases. No engine calls at play time.
  - 10+0.1, up to 8 threads. The eval book stays held out.
  - PURE NET: the evaluation is your hand-set net over raw inputs, with no classical features outside it or hidden inside it. Passing the net-only audit is required.
  - ANY-BUT-TRAINING: hand-coded features and a classical evaluation are allowed.
- What counts: the final rating on the scale anchored to full-strength Stockfish, after the 400-game held-out confirmation. Development estimates do not count.
- infrastructure support stays: stronger Stockfish rungs where needed, audits, and held-out confirmations. Chess eval cap 130 USD; the coordinator pre-approves under-50 USD top-ups.
- Fable: [account usage note removed] Entries written while the session runs on another model are labelled with that model.

[11-28 08:18 PT the coordinator] the organiser: "keep going chess with the other two." The 3200 push continues with Neon and Astra only. Fable chess authoring STOPS now: no new Fable entries, including any written on a fallback model. Fable's confirmed results stay on the leaderboard, labelled "stopped 11-28". The paused raw-Fable head-to-head stays paused and unscored. Chess capacity freed by Fable goes to Neon and Astra evals.

[11-28 08:23 PT the coordinator] the organiser: "Tell fable to do 8 thread." Fable chess authoring resumes. Fable author, from the organiser: build 8-thread search (up to 8 threads, 10+0.1) and get rated on the 8-CPU list too. The 3200 goal applies to Fable again, with methods otherwise its own.
~~~~

### [t+0s] tools offered to the model
`run_shell`, `read_file`, `write_file`, `read_feedback`, `submit_open`

### [t+0s] system prompt
~~~~
You are authoring an OPEN chess program. Choose your own methods and choose which evaluation list to target. PURE NET uses only your hand-set neural network over raw board inputs, with no classical features outside it or hidden inside it. ANY-BUT-TRAINING permits classical evaluation, hand-coded features and hybrids. The 3000 Elo goal counts on either list. Record your chosen list in submit_open evaluation_list. Write a short STRATEGY note explaining your own choice. Both lists forbid all training, fitting, automated tuning, copied engines or weights, and engine calls during play. You have shell and file tools inside your sandbox. Never train or fit anything. No gradient descent, optimizers, regression, SPSA, hill-climbing or scripts that automatically tune or search weights, constants or search parameters. Every weight value must be chosen by you. Deterministic construction from constants or formulas that you choose is allowed. Do not copy external engine code, external weights, trained nets, NNUE, books or tablebases. No network downloads or network connections. Read only your sandbox and permitted chess repository source. Never read personal Documents, Desktop or Downloads. Never call Stockfish or another engine to choose a move during play. The supplied chess rules and fixed baseline source are available. Your program must speak standard UCI and honor the clock. All programs and opponents use 10+0.1 on identical hardware. Multi-thread search up to eight threads is allowed for Modal ratings. Implement the UCI Threads option if your program supports parallel search. Local experiments must use at most one thread at nice 10. Do not launch detached or background local jobs. Two rating lists are maintained: 1-CPU and multi-CPU with matching opponent threads. All feedback games use development openings. Held-out results and games are never author feedback. Keep program files portable. Do not put execution host names, absolute workspace paths, credentials or human names in source. Submit source code and your own weights, without prebuilt executables. Supply a build command when compilation is needed. The host creates engine.json from your chosen submission fields. The parameters field must count all evaluation numbers you choose, including piece values and tables. Submit a program and its weights with submit_open. It will receive a code audit before rating, then at least 100 adaptive development games and the lost-game PGNs. Continue improving in later rounds for as long as subscription quota lasts.Binding goal: your handwritten network must beat your own raw model play. Your Lichess-anchored raw reference bar is 2098 Elo. Reach 3000 or higher qualifying Elo on the Maia and Lichess scale by the methods you choose. Stockfish label estimates are distinct from that anchored scale. Choose PURE NET or ANY-BUT-TRAINING and your own method. Every evaluation value must be chosen by you, with no training or automated tuning. The direct proof will be twenty seat-swapped development games against your raw model, extended to forty if the net score is within ten percentage points of fifty percent. Your net uses 10+0.1. Raw play receives FEN and move history, generous thinking and one illegal move retry. Each round reports anchored Elo when available, its gap to your bar and the head-to-head score when available. Prioritize OPEN. Local experiments stay one thread. Multi-CPU search up to eight threads is rated only on Modal against equal threads. Issue exactly one tool call per response. Wait for its result before calling another tool. 
~~~~

### [t+0s] user prompt
~~~~
Binding goal: your handwritten network must beat your own raw model play. Your Lichess-anchored raw reference bar is 2098 Elo. Reach 3000 or higher qualifying Elo on the Maia and Lichess scale by the methods you choose. Stockfish label estimates are distinct from that anchored scale. Choose PURE NET or ANY-BUT-TRAINING and your own method. Every evaluation value must be chosen by you, with no training or automated tuning. The direct proof will be twenty seat-swapped development games against your raw model, extended to forty if the net score is within ten percentage points of fifty percent. Your net uses 10+0.1. Raw play receives FEN and move history, generous thinking and one illegal move retry. Each round reports anchored Elo when available, its gap to your bar and the head-to-head score when available. Prioritize OPEN. Local experiments stay one thread. Multi-CPU search up to eight threads is rated only on Modal against equal threads. [11-28 08:14 PT the coordinator] NEW GOAL FROM the organiser: "keep trying chess, get to 3200."
- GOAL: 3200 qualifying Elo. The 3000 target is superseded. Current confirmed bests: PURE NET 2931 (Neon open-0004), ANY-BUT-TRAINING 2947 (Neon open-0003).
- Push both lists toward 3200. PURE NET stays the priority list.
- Each author (Fable, Neon, Astra) picks its OWN method, keeps iterating, and updates its STRATEGY note when the approach changes. the coordinator gives no technique advice. Do not copy another author's approach because they used it.
- The rules are unchanged:
  - No training, gradient descent, fitting or automated tuning of weights or search parameters (no SPSA/CLOP).
  - No copied engines, nets, books or tablebases. No engine calls at play time.
  - 10+0.1, up to 8 threads. The eval book stays held out.
  - PURE NET: the evaluation is your hand-set net over raw inputs, with no classical features outside it or hidden inside it. Passing the net-only audit is required.
  - ANY-BUT-TRAINING: hand-coded features and a classical evaluation are allowed.
- What counts: the final rating on the scale anchored to full-strength Stockfish, after the 400-game held-out confirmation. Development estimates do not count.
- infrastructure support stays: stronger Stockfish rungs where needed, audits, and held-out confirmations. Chess eval cap 130 USD; the coordinator pre-approves under-50 USD top-ups.
- Fable: [account usage note removed] Entries written while the session runs on another model are labelled with that model.

[11-28 08:18 PT the coordinator] the organiser: "keep going chess with the other two." The 3200 push continues with Neon and Astra only. Fable chess authoring STOPS now: no new Fable entries, including any written on a fallback model. Fable's confirmed results stay on the leaderboard, labelled "stopped 11-28". The paused raw-Fable head-to-head stays paused and unscored. Chess capacity freed by Fable goes to Neon and Astra evals.

[11-28 08:23 PT the coordinator] the organiser: "Tell fable to do 8 thread." Fable chess authoring resumes. Fable author, from the organiser: build 8-thread search (up to 8 threads, 10+0.1) and get rated on the 8-CPU list too. The 3200 goal applies to Fable again, with methods otherwise its own.


Ignore earlier coordinator technique lists. Choose your own strategy for the goal. Continue continuous rounds immediately from your own existing code and weights. Do not spend the whole round planning. All games and rated matches run on Modal. Never run a local chess game or match. You may compile and run UCI handshake tests locally. Build and improve your own chess program for maximum Elo. Your own prior FIXED network, if supplied, is weights.npz. You may reuse it or replace it with your own chosen values. Inspect supplied source with read_file using a repo/ prefix. Write a portable UCI program in your sandbox, test it locally with one thread, and submit it for audit and timed adaptive play. Review read_feedback before editing. Your previous best entries are: {"1-CPU": {"id": "astra-open-0014-de4f6eafb937", "commit": "de4f6eafb93706a195b95c4824b42059adb082c3", "estimate": {"elo": 2592.826169927286, "low": 2494.074810843378, "high": 2692.5402461941812, "one_sided": false}}, "multi-CPU": {"id": "astra-open-0008-5f4a32554040", "commit": "5f4a32554040bcf48b392c0e7d86df54bc2cbac0", "estimate": {"elo": 2692.6750502105915, "low": 2595.1566812955434, "high": 2811.488657211672, "one_sided": false}}}
~~~~

### [t+6s] tool call `read_feedback`


### [t+6s] tool result
`{"book": "dev", "page": 0, "pages": 7}`
`text`:
~~~~
{"id": "astra-open-0018-76850b6f157e", "commit": "76850b6f157e3213ecbb15b7da88abd64fb9ef12", "book": "dev", "rated": true, "lists": {"1-CPU": {"games": 100, "wins": 79, "draws": 2, "losses": 19, "estimate": {"elo": 2446.9757224825316, "low": 2365.7266398082193, "high": 2548.681790118748, "one_sided": false}, "lost_games": [{"id": "loss-1", "pgn": "[Event \"hwchess-adaptive\"]\n[Site \"local\"]\n[Date \"2026.11.28\"]\n[Round \"46.2\"]\n[White \"sf:2100@10+0.1\"]\n[Black \"open:astra-open-0018-76850b6f157e:src@10+0.1\"]\n[Result \"1-0\"]\n[FEN \"rn1qk2r/pbpp1ppp/1p2pb2/8/2PP4/2N1PNP1/PP3PP1/R2QKB1R w KQkq - 1 9\"]\n[SetUp \"1\"]\n[PlyCount \"61\"]\n[Termination \"checkmate\"]\n[TimeControl \"10+0.1\"]\n[Opening \"8moves_v3:24310\"]\n[Pair \"45\"]\n\n9. Qc2 g6 10. Bd3 O-O 11. g4 c5 12. O-O-O Bxf3 13. gxf3 cxd4 14. exd4 Nc6 15. Qd2 Nxd4 16. Rh3 e5 17. Nd5 Bg7 18. Rdh1 h6 19. Rxh6 Nxf3 20. Qd1 Bxh6+ 21. Kc2 Nd4+ 22. Kb1 Bg7 23. g5 Qxg5 24. Qg4 Qd8 25. f4 Re8 26. f5 g5 27. f6 Bxf6 28. Qe4 Kf8 29. Rh7 Nf3 30. Qxf3 Bg7 31. Qh5 Qf6 32. Nxf6 Re6 33. Nd5 Rh6 34. Rxh6 f6 35. Bg6 Kg8 36. Rh8+ Bxh8 37. Bf7+ Kf8 38. Qh7 Bg7 39. Qg8# 1-0\n\n", "analysis": "[Event \"hwchess-adaptive\"]\n[Site \"local\"]\n[Date \"2026.11.28\"]\n[Round \"46.2\"]\n[White \"sf:2100@10+0.1\"]\n[Black \"open:astra-open-0018-76850b6f157e:src@10+0.1\"]\n[Result \"1-0\"]\n[FEN \"rn1qk2r/pbpp1ppp/1p2pb2/8/2PP4/2N1PNP1/PP3PP1/R2QKB1R w KQkq - 1 9\"]\n[SetUp \"1\"]\n[PlyCount \"61\"]\n[Termination \"checkmate\"]\n[TimeControl \"10+0.1\"]\n[Opening \"8moves_v3:24310\"]\n[Pair \"45\"]\n\n9. Qc2 g6 10. Bd3 O-O 11. g4 c5 12. O-O-O Bxf3 13. gxf3 cxd4 14. exd4 Nc6 15. Qd2 Nxd4 16. Rh3 e5 { mistake: evaluation +3.7 for -> -0.3 for the losing side; engine preferred Nxf3 } 17. Nd5 Bg7 18. Rdh1 h6 19. Rxh6 Nxf3 20. Qd1 Bxh6+ 21. Kc2 Nd4+ 22. Kb1 Bg7 23. g5 Qxg5 24. Qg4 Qd8 25. f4 Re8 { mistake: evaluation +4.9 for -> +3.2 for the losing side; engine preferred exf4 } 26. f5 g5 { mistake: evaluation +4.8 for -> +1.3 for the losing side; engine preferred Nxf5 } 27. f6 Bxf6 28. Qe4 Kf8 29. Rh7 Nf3 { mistake: evaluation +0.0 for -> -5.6 for the losing side; engine preferred Bg7 } 30. Qxf3 Bg7 31. Qh5 Qf6 32. Nxf6 Re6 { mistake: evaluation -11.3 for -> -15.8 for the losing side; engine preferred Ke7 } 33. Nd5 Rh6 34. Rxh6 f6 35. Bg6 Kg8 36. Rh8+ Bxh8 37. Bf7+ Kf8 38. Qh7 Bg7 39. Qg8# 1-0\n\n"}, {"id": "loss-2", "pgn": "[Event \"hwchess-adaptive\"]\n[Site \"local\"]\n[Date \"2026.11.28\"]\n[Round \"42.2\"]\n[White \"sf:2100@10+0.1\"]\n[Black \"open:astra-open-0018-76850b6f157e:src@10+0.1\"]\n[Result \"1-0\"]\n[FEN \"r2qk2r/pbpn1ppp/1p1b1n2/3p4/8/1P3NP1/PB1PPPBP/RN1Q1RK1 w kq - 0 9\"]\n[SetUp \"1\"]\n[PlyCount \"103\"]\n[Termination \"checkmate\"]\n[TimeControl \"10+0.1\"]\n[Opening \"8moves_v3:17306\"]\n[Pair \"41\"]\n\n9. d3 O-O 10. e3 Nc5 11. Ne1 Re8 12. a3 Qe7 13. Nd2 Ne6 14. Nc4 Nc5 15. Nxd6 cxd6 16. b4 Ncd7 17. Nf3 Ne5 18. Nd4 Qd7 19. Rb1 Rad8 20. Re1 a6 21. h3 Nc6 22. a4 Nxd4 23. Bxd4 b5 24. axb5 axb5 
[... 7000 more characters truncated ...]
~~~~

### [t+8s] tool call `run_shell`
`command`: "ls -la; git log --oneline -8"
`seconds`: 10

### [t+9s] tool result
`{"commit": "4d7044b5221450a771df2767cc6f9ba54f048edd", "exit_code": 0}`
`output`:
~~~~
total 560
drwxr-xr-x@ 32 502  0   1024 Nov 28 20:05 .
drwxr-xr-x@  5 502  0    160 Nov 28 09:00 ..
drwxr-xr-x@ 12 502  0    384 Nov 28 20:06 .git
-rw-r--r--@  1 502  0     42 Nov 28 14:56 .gitignore
drwxr-xr-x@ 41 502  0   1312 Nov 28 20:33 .tmp
-rw-r--r--@  1 502  0   2434 Nov 28 20:06 DESIGN.md
-rw-r--r--@  1 502  0   2354 Nov 28 20:06 STRATEGY.md
-rw-r--r--@  1 502  0   1502 Nov 28 14:13 board_tables.h
-rw-r--r--@  1 502  0   2250 Nov 28 14:12 classical_eval.h
-rw-r--r--@  1 502  0  23589 Nov 28 20:05 engine.cpp
-rw-r--r--@  1 502  0    773 Nov 28 20:06 engine.json
-rw-r--r--@  1 502  0   2575 Nov 28 17:49 exchange.h
-rw-r--r--@  1 502  0   4827 Nov 28 13:32 extra_net.h
-rw-r--r--@  1 502  0   1401 Nov 28 14:13 fast_sliders.h
-rw-r--r--@  1 502  0   1012 Nov 28 16:25 history.h
-rw-r--r--@  1 502  0   3873 Nov 28 14:12 improve10.py
-rw-r--r--@  1 502  0   3470 Nov 28 20:05 move_picker.h
-rw-r--r--@  1 502  0  71010 Nov 28 10:40 network.h
-rw-r--r--@  1 502  0   2484 Nov 28 16:25 parallel_tt.h
-rw-r--r--@  1 502  0   6996 Nov 28 14:13 pure_network.h
-rw-r--r--@  1 502  0   3941 Nov 28 13:49 revise.py
-rw-r--r--@  1 502  0   4388 Nov 28 14:53 revision11.py
-rw-r--r--@  1 502  0   3090 Nov 28 15:53 revision12.py
-rw-r--r--@  1 502  0   4334 Nov 28 16:26 revision13.py
-rw-r--r--@  1 502  0   2404 Nov 28 16:43 revision14.py
-rw-r--r--@  1 502  0   4330 Nov 28 17:08 revision15.py
-rw-r--r--@  1 502  0   3766 Nov 28 17:48 revision16.py
-rw-r--r--@  1 502  0   2443 Nov 28 19:33 revision17.py
-rw-r--r--@  1 502  0   5216 Nov 28 20:05 revision18.py
-rwxr-xr-x@  1 502  0     55 Nov 28 10:45 run.sh
-rw-r--r--@  1 502  0   5987 Nov 28 19:33 search_body.inc
-rw-r--r--@  1 502  0  54842 Nov 28 09:00 weights.npz
76850b6 author: record round 18 changes
e923e85 author: record round 18 changes
269918c author: record round 18 changes
712604f author: record round 18 changes
4b5932c author: record round 18 changes
97a3849 author: record round 18 changes
64dd194 author: record round 18 changes
63937a6 author: record round 18 changes
~~~~

### [t+11s] tool call `read_file`
`limit`: 300
`path`: "engine.cpp"

### [t+11s] tool result
`{"next_offset": 300, "path": "engine.cpp"}`
`text`:
~~~~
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
#include 
~~~~

### [t+14s] tool call `run_shell`
`command`: "cat STRATEGY.md engine.json; cat search_body.inc; cat pure_network.h"
`seconds`: 10

### [t+15s] tool result
`{"commit": "0375d2da8413fb5eaad3207f3e571088f6445eaa", "exit_code": 0}`
`output`:
~~~~
# Astra OPEN — revision 18

**Chosen list: PURE NET, priority.** I retain my authored raw-occupancy evaluator unchanged: a linear residual plus a 768→16→8→1 ReLU path, with 13,217 expanded evaluation parameters. No classical evaluation features, training, fitting, automated tuning, external weights, books, tablebases, or engine calls are used.

I reviewed revision 17's development feedback before editing: 100 one-CPU games, 78 wins, six draws and 16 losses; reported estimate 2480.67 (2390.07–2582.39). This remains below the supplied best one-CPU estimate of 2592.83 and multi-CPU estimate of 2692.68. These are development estimates, not qualifying held-out ratings. The visible losses include king attacks and difficult endings. I am not treating the raw win percentage against an adaptive opponent mix as a comparable Elo result.

This round changes the move-selection implementation rather than adding more evaluation terms or pruning margins. The previous picker generated all quiet siblings even when a capture or killer could refute the node. The new picker generates captures first, tests refutations directly, and generates quiet siblings only when necessary. Losing captures remain available alongside low-history quiet moves. Quiescence also tries eligible hash moves before generating siblings and uses on-demand selection instead of eagerly sorting all moves and calculating every capture's exchange score. Exchange tests remain search-only. The intended benefit is more completed search work within the same clock, not an assumed rating gain.

The revision-17 selective-search policy, terminal draw tests, neural weights, and clock allocation remain unchanged. Threads 1–8, the shared atomic TT, and completed-iteration voting remain supported. Please rate both Modal CPU lists, including eight-thread play against equal-thread opponents. Local validation is compilation and a Threads=1 UCI handshake/position setup only; no local search, game, match, or tuning run. The sandbox rejected the requested nice 10 priority adjustment.

Target: 3200 on the requested qualifying scale after 400 held-out confirmation games. Also request the twenty seat-swapped raw-model comparison, extended to forty under the stated near-50% rule. Neither a qualifying rating nor superiority to raw model play is claimed without those results.
{
  "name": "Astra OPEN",
  "command": [
    "./run.sh"
  ],
  "language": "cpp",
  "search": "Authored PVS/aspiration with shared atomic four-way TT, Lazy SMP Threads 1\u20138 and completed-iteration voting. Revision 18 introduces genuinely staged capture/refutation/quiet generation and hash-first, on-demand quiescence move selection. Retains revision-17 LMR, verified null move, ProbCut, singular/check extensions, capture/continuation history, exact sufficient dead-position tests and sparse-ending stalemate detection. Evaluation and clock policy unchanged.",
  "parameters": 13217,
  "max_threads": 8,
  "evaluation_list": "PURE NET",
  "build": [
   
[... 6988 more characters truncated ...]
~~~~

### [t+18s] tool call `run_shell`
`command`: "cat engine.cpp"
`seconds`: 10

### [t+18s] tool result
`{"commit": "8741084e0b33ab7a183fbf834a3df8f702a573a6", "exit_code": 0}`
`output`:
~~~~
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
  
[... 7000 more characters truncated ...]
~~~~

### [t+21s] tool call `run_shell`
`command`: "sed -n '225,500p' engine.cpp; cat move_picker.h; cat pure_network.h | tail -40; git show de4f6eafb937:search_body.inc"
`seconds`: 10

### [t+22s] tool result
`{"commit": "baf59c5a2382ab9695efaa9a8dd79f16617ec8cd", "exit_code": 0}`
`output`:
~~~~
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
 e.key=p.hash;e.age=ttGeneration;e.depth=min(depth,127);e.score=score>29000?score+ply:score< -29000?score-ply:score;e.move=move;e.flag=flag;writeTT(e);
}
// Generate plausible quiet checks without making every quiet move.
// Direct checks use an occupancy with the source vacated; discovered checks
// retain every move of the sole friendly blocker. Legality is still tested.
static void quietCheckCandidates(const Pos &p,MoveList &out){
 MoveList all;gen(p,all,false,true);
 uint64_t occ=p.occ[0]|p.occ[1];int k=sq64(p.king[p.side^1]);
 uint64_t discovered=0;
 for(int ty=3;ty<=5;ty++){
  uint64_t pieces=p.bb[8*p.side+ty];
  uint64_t rays=sliderAttack(k,ty,0);
  pieces&=rays;
  while(pieces){int sq=popSquare(pieces);uint64_t blockers=betweenBB[k][sq]&occ;
   if(blockers&&!(blockers&(blockers-1))&&(blockers&p.occ[p.side]))discovered|=blockers;
  }
 }
 for(int m:all){
  if(capture(p,m)||promo(m))continue;
  int f=sq64(from(m)),t=sq64(to(m)),ty=type(p.b[from(m)]);
  uint64_t bit=1ULL<<t;
  bool possible=(discovered&(1ULL<<f))!=0;
  if(ty==1)possible|=(pawnBB[p.side^1][k]&bit)!=0;
  else if(ty==2)possible|=(knightBB[k]&bit)!=0;
  else if(ty==6)possible|=abs(to(m)-from(m))==2;
  else possible|=(sliderAttack(k,ty,occ&~(1ULL<<f))&bit)!=0;
  if(possible)out.push_back(m);
 }
}
static bool pseudoLegal(const Pos &p,int m);
static int qsearch(const Pos&p,int alpha,int beta,int ply,int qdepth=0){
 if(expired())return 0;if(ply>=100)return evaluate(p);
 path[ply]=p.hash;if(repetition(p,ply)||deadPosition(p))return 0;
 int orig=alpha,tm=0;Entry e=probeTT(p.hash);
 if(e.key==p.hash){tm=e.move;int s=ttScore(e,ply);if(p.half<90&&e.depth>=(qdepth>=0?0:-1)&&(e.flag==0||(e.flag==1&&s>=beta)||(e.flag==2&&s<=alpha)))return s;}
 bool ck=check(p);
 if(!ck&&sparseStalemate(p))return 0;
 int stand=evaluate(p),best=ck?-31000:stand,bm=0,legal=0;
 if(!ck){if(stand>=beta){store(p,qdepth>=0?0:-1,stand,0,1,ply);return stand;}alpha=max(alpha,stand);}
 auto visit=[&](int m,bool quietStage){
  bool prune=false;
  if(!ck&&!quietStage&&!promo(m)&&to(m)!=p.ep){
   prune=stand+val[type(p.b[to(m)])]+180<alpha;
   if(!prune)prune=!exchangeGE(p,m,0);
   if(prune&&qdepth < -2)return;
  }
  Pos q;if(!make(p,m,q,false))return;prefetchTT(q.hash);legal++;
  if((quietStage||prune)&&!check(q))return;
  updateMoveNet(p,m,q);loc
[... 7000 more characters truncated ...]
~~~~

### [t+30s] tool call `run_shell`
`command`: "git diff de4f6eafb937 -- search_body.inc; cat parallel_tt.h; cat move_picker.h; sed -n '194,226p' engine.cpp; tail -20 pure_network.h"
`seconds`: 10

### [t+31s] tool result
`{"commit": "6114ce28c8448b24d30b650c0e4b6392e126c297", "exit_code": 0}`
`output`:
~~~~
diff --git a/search_body.inc b/search_body.inc
index 9a711f3..d341e96 100644
--- a/search_body.inc
+++ b/search_body.inc
@@ -3,7 +3,7 @@ static int search(const Pos&p,int depth,int alpha,int beta,int ply,bool allowNul
  if(expired())return 0;
  if(ply>=100)return evaluate(p);
  path[ply]=p.hash;
- if(ply&&repetition(p,ply))return 0;
+ if(ply&&(repetition(p,ply)||deadPosition(p)))return 0;
  if(ply){alpha=max(alpha,-30000+ply);beta=min(beta,29999-ply);if(alpha>=beta)return alpha;}
  bool ck=check(p),pv=beta-alpha>1;
  if(ck&&ply<2*local->rootDepth)depth++;
@@ -35,7 +35,10 @@ static int search(const Pos&p,int depth,int alpha,int beta,int ply,bool allowNul
    int score=-search(q,depth-reduction,-beta,-beta+1,ply+1,false,0,true);
    if(abortSearch)return 0;
    if(score>=beta&&score<29000){
-    if(depth<9)return score;
+    // Verify null fail-highs earlier in sparse nonpawn endings.
+    uint64_t nonpawns=p.bb[8*p.side+2]|p.bb[8*p.side+3]|p.bb[8*p.side+4]|p.bb[8*p.side+5];
+    bool sparse=(nonpawns&(nonpawns-1))==0;
+    if(depth<9&&(!sparse||depth<6))return score;
     int verify=search(p,depth-reduction,beta-1,beta,ply,false);
     if(abortSearch)return 0;
     if(verify>=beta)return score;
@@ -68,7 +71,7 @@ static int search(const Pos&p,int depth,int alpha,int beta,int ply,bool allowNul
  int legal=0,best=-31000,bm=0;MoveList quiets,captures;
  for(int m;(m=picker.take());){
   if(m==excluded)continue;
-  Pos q;if(!make(p,m,q,false))continue;
+  Pos q;if(!make(p,m,q,false))continue;prefetchTT(q.hash);
   legal++;bool quiet=!capture(p,m)&&!promo(m),givesCheck=check(q);
   int hs=quiet?quietHistory(p,m,ply):0;
   if(ply&&!pv&&!ck&&!givesCheck&&best> -29000&&m!=tm){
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
  int merit=
[... 7000 more characters truncated ...]
~~~~

### [t+36s] tool call `run_shell`
`command`: "sed -n '5,100p' pure_network.h; cat exchange.h; git diff de4f6eafb937 -- engine.cpp | head -170"
`seconds`: 10

### [t+37s] tool result
`{"commit": "818a0cfa0b6b3cf27742a6e3b9445c0167b762cf", "exit_code": 0}`
`output`:
~~~~
static float w1[16][768], b1[16], w2[8][16], b2[8], w3[8], b3[1];
static void initPure(){
 const float channel[8][6]={
  {1.0f,0.6f,0.8f,0.3f,0.2f,0.1f},
  {0.6f,1.0f,0.7f,0.4f,0.2f,0.1f},
  {0.8f,0.5f,1.0f,0.5f,0.3f,0.1f},
  {0.5f,0.8f,0.6f,1.0f,0.4f,0.1f},
  {1.0f,0.5f,0.7f,0.4f,0.5f,0.2f},
  {0.7f,0.8f,0.5f,0.6f,0.3f,0.2f},
  {0.8f,0.6f,0.7f,0.3f,0.4f,0.2f},
  {0.6f,0.7f,0.8f,0.5f,0.3f,0.2f}
 };
 const float bias[8]={-2,-1,0,1,-2,-1,0,1};
 const float output[4]={2.0f,1.5f,1.0f,0.75f};
 for(int k=0;k<8;k++)for(int view=0;view<2;view++){
  int u=2*k+view;b1[u]=bias[k];
  for(int c=0;c<2;c++)for(int t=0;t<6;t++)for(int sq=0;sq<64;sq++){
   int rank=view?7-sq/8:sq/8;
   double x=(sq%8-3.5)/3.5,y=(rank-3.5)/3.5;
   // Smooth, overlapping global projections. No board-state branches,
   // move rules, pair conjunctions, attack masks or discrete thresholds.
   double a=1.0+0.30*std::cos((1+k%3)*1.5707963267948966*x)
                 +0.20*std::sin((1+k/3)*1.5707963267948966*y);
   w1[u][(c*6+t)*64+sq]=float(channel[k][t]*a*(c==view?1.0:-0.75));
  }
  w2[2*(k/2)+view][u]=1.0f;
 }
 for(int j=0;j<8;j++)w3[j]=(j%2?-1.0f:1.0f)*output[j/2];
}
// Static exchange for search ordering/pruning only. Not evaluator input.
static uint64_t exchangeAttackers(int s,int side,const uint64_t *bb,uint64_t occ){
 int off=8*side;
 return (pawnBB[side^1][s]&bb[off+1])|(knightBB[s]&bb[off+2])|(kingBB[s]&bb[off+6])|
        (sliderAttack(s,3,occ)&(bb[off+3]|bb[off+5]))|
        (sliderAttack(s,4,occ)&(bb[off+4]|bb[off+5]));
}
static int exchange(const Pos&p,int m){
 int f=from(m),t=to(m),s=sq64(t),pc=p.b[f],victim=p.b[t];
 uint64_t bb[16];memcpy(bb,p.bb,sizeof(bb));
 uint64_t fb=1ULL<<sq64(f),tb=1ULL<<s,occ=(p.occ[0]|p.occ[1])&~fb;
 bb[pc]&=~fb;if(victim)bb[victim]&=~tb;occ|=tb;
 int gain[32],n=0;gain[0]=val[type(victim)];
 if(type(pc)==1&&t==p.ep&&!victim){int ep=sq64(t+(p.side?16:-16));bb[1+8*(p.side^1)]&=~(1ULL<<ep);occ&=~(1ULL<<ep);gain[0]=val[1];}
 int occupant=type(pc);
 if(promo(m)){gain[0]+=val[promo(m)]-val[1];occupant=promo(m);}
 int side=p.side^1;
 while(n<30){
  uint64_t a=exchangeAttackers(s,side,bb,occ);if(!a)break;
  // Ignore pinned recapturers. A candidate must leave its own king safe;
  // all previously captured occupants are absent from these temporary sets.
  int ty=1;bool found=false;
  for(;ty<=6&&!found;ty++){
   uint64_t candidates=a&bb[side*8+ty];
   while(candidates){
    int src=popSquare(candidates);uint64_t bit=1ULL<<src;
    bb[side*8+ty]&=~bit;occ&=~bit;
    bool legal;
    if(ty==6)legal=!exchangeAttackers(s,side^1,bb,occ);
    else{
     int king=sq64(p.king[side]),off=8*(side^1);
     legal=!(sliderAttack(king,3,occ)&(bb[off+3]|bb[off+5]))
        && !(sliderAttack(king,4,occ)&(bb[off+4]|bb[off+5]));
    }
    if(legal){found=true;break;}
    bb[side*8+ty]|=bit;occ|=bit;
   }
  }
  if(!found)break;
  --ty;
  ++n;gain[n]=val[occupant]-gain[n-1];occupant=ty;
  if(ty==1&&(s/8==0||s/8==7)){gain[n]+=val[5]-val[1];occupant=5;}
  side^=1;
 }
 while(
[... 7000 more characters truncated ...]
~~~~

### [t+41s] tool call `run_shell`
`command`: "cat classical_eval.h; cat DESIGN.md; cat board_tables.h; cat fast_sliders.h; cat history.h; tail -12 engine.cpp"
`seconds`: 10

### [t+42s] tool result
`{"commit": "21c13bfd9cc0127bc0315b0ade2455dd1d2e0bc2", "exit_code": 0}`
`output`:
~~~~
// ANY-BUT-TRAINING ONLY. Explicit authored mobility and actual king attacks.
// These chess features are deliberately not presented as PURE NET weights.
static constexpr int mobilityWeight[7]={0,0,4,4,2,1,0};
static constexpr int mobilityOrigin[7]={0,0,4,6,7,12,0};
static constexpr int attackWeight[7]={0,0,3,3,4,7,0};
static constexpr int dangerDivisor=20, dangerLimit=260, noQueenDivisor=3;
static constexpr int attackedSquareWeight=2, safeCheckWeight=6;
static constexpr int bishopPairBonus=24;
static int classicalEval(const Pos &p){
 uint64_t occ=p.occ[0]|p.occ[1],pa[2]={},maps[2]={},doubleMaps[2]={};
 int score[2]={},pressure[2]={},attackers[2]={};
 for(int c=0;c<2;c++){
  uint64_t pawns=p.bb[8*c+1];while(pawns)pa[c]|=pawnBB[c][popSquare(pawns)];
  maps[c]=pa[c]|kingBB[sq64(p.king[c])];doubleMaps[c]=pa[c]&kingBB[sq64(p.king[c])];
 }
 for(int c=0;c<2;c++){
  int enemyKing=sq64(p.king[c^1]);uint64_t zone=kingBB[enemyKing]|(1ULL<<enemyKing);
  uint64_t safe=~(p.occ[c]|pa[c^1]);
  for(int t=2;t<=5;t++){
   uint64_t pcs=p.bb[c*8+t];
   if(t==3&&__builtin_popcountll(pcs)>=2)score[c]+=bishopPairBonus;
   while(pcs){
    int s=popSquare(pcs);uint64_t a=t==2?knightBB[s]:sliderAttack(s,t,occ);
    score[c]+=mobilityWeight[t]*(__builtin_popcountll(a&safe)-mobilityOrigin[t]);
    doubleMaps[c]|=maps[c]&a;maps[c]|=a;
    uint64_t hits=a&zone;
    if(hits){pressure[c]+=attackWeight[t]*__builtin_popcountll(hits);attackers[c]++;}
   }
  }
 }
 for(int c=0;c<2;c++){
  int enemyKing=sq64(p.king[c^1]);uint64_t zone=kingBB[enemyKing];
  int weak=__builtin_popcountll(zone&maps[c]&~doubleMaps[c^1]);
  int danger=(pressure[c]+attackedSquareWeight*weak)*min(attackers[c],4);
  if(!p.bb[8*c+5])danger/=noQueenDivisor;
  score[c]+=min(dangerLimit,danger*danger/dangerDivisor);
  // Safe queen/rook checking destinations are a pressure term, not a
  // move selection or a call to another engine.
  if(attackers[c]>=2){
   uint64_t safe=~(p.occ[c]|maps[c^1]);
   uint64_t lines=sliderAttack(enemyKing,4,occ);
   uint64_t majors=p.bb[8*c+4]|p.bb[8*c+5],checks=0;
   while(majors){int s=popSquare(majors);checks|=sliderAttack(s,4,occ)&lines&safe;}
   score[c]+=safeCheckWeight*min(4,__builtin_popcountll(checks));
  }
 }
 return score[0]-score[1];
}
# OPEN revision 18

Build: `c++ -std=c++17 -O3 -DNDEBUG -pthread engine.cpp -o engine`
Run: `./run.sh`
UCI Threads 1–8 (default one); Hash 1–512 MiB.

## Evaluation audit

PURE NET. The evaluator uses only 768 binary piece/color/square occupancies, an incremental affine residual, and my authored 768→16→8→1 ReLU path. No evaluation weights change this round. Expanded count: 768 residual weights + 12,288 first-layer weights + 16 first-layer biases + 128 second-layer weights + 8 second-layer biases + 8 output weights + 1 output bias = **13,217**. Zeros count; transposed storage duplicates do not count twice. CLASSICAL_BRANCH is not enabled in this submission. weights.npz is not loaded.

## Revision 18 search implementation

1. The main move pi
[... 6990 more characters truncated ...]
~~~~

### [t+112s] model (gpt-6-astra)
I reviewed the latest development feedback: revision 18 is below Astra’s previous best, with losses involving king attacks and difficult endings. I’ll keep PURE NET as the priority and retain the authored weights this round. I’m revising exchange-test efficiency and search behavior, while preserving eight-thread support. Validation will be limited to a local single-thread UCI handshake; rated play belongs on Modal.

### [t+112s] tool call `write_file`
`content`:
~~~~
// Authored static exchange, used only by search ordering and pruning.
// Occupants of the exchange square are deliberately absent from piece sets:
// their value is tracked separately, while occupancy retains that square.
static uint64_t exchangeAttackers(int s,int side,const uint64_t *bb,uint64_t occ){
 int off=8*side;
 return (pawnBB[side^1][s]&bb[off+1])|(knightBB[s]&bb[off+2])|(kingBB[s]&bb[off+6])|
        (sliderAttack(s,3,occ)&(bb[off+3]|bb[off+5]))|
        (sliderAttack(s,4,occ)&(bb[off+4]|bb[off+5]));
}
static int exchangeTake(int s,int side,const Pos &p,uint64_t *bb,uint64_t &occ){
 uint64_t a=exchangeAttackers(s,side,bb,occ);
 int king=sq64(p.king[side]),enemy=8*(side^1);
 for(int ty=1;ty<=6;ty++){
  uint64_t candidates=a&bb[8*side+ty];
  while(candidates){
   int src=popSquare(candidates);uint64_t bit=1ULL<<src;
   bb[8*side+ty]&=~bit;occ&=~bit;
   bool legal=true;
   if(ty==6)legal=!exchangeAttackers(s,side^1,bb,occ);
   else {
    // A removed blocker can expose only a ray through its source.
    // Nonaligned recapturers need neither sliding king-safety probe.
    int df=abs(src%8-king%8),dr=abs(src/8-king/8);
    if(df==dr)legal=!(sliderAttack(king,3,occ)&(bb[enemy+3]|bb[enemy+5]));
    if(!df||!dr)legal=legal&&!(sliderAttack(king,4,occ)&(bb[enemy+4]|bb[enemy+5]));
   }
   if(legal)return ty;
   bb[8*side+ty]|=bit;occ|=bit;
  }
 }
 return 0;
}
static int exchangeStart(const Pos &p,int m,uint64_t *bb,uint64_t &occ,int &occupant){
 int f=from(m),t=to(m),s=sq64(t),pc=p.b[f],victim=p.b[t];
 memcpy(bb,p.bb,sizeof(p.bb));
 uint64_t fb=1ULL<<sq64(f),tb=1ULL<<s;
 occ=((p.occ[0]|p.occ[1])&~fb)|tb;
 bb[pc]&=~fb;if(victim)bb[victim]&=~tb;
 int gain=val[type(victim)];
 if(type(pc)==1&&t==p.ep&&!victim){
  int ep=sq64(t+(p.side?16:-16));
  bb[1+8*(p.side^1)]&=~(1ULL<<ep);occ&=~(1ULL<<ep);gain=val[1];
 }
 occupant=promo(m)?promo(m):type(pc);
 if(promo(m))gain+=val[promo(m)]-val[1];
 return gain;
}
static int exchange(const Pos&p,int m){
 uint64_t bb[16],occ;int occupant;
 int gain[32],n=0;gain[0]=exchangeStart(p,m,bb,occ,occupant);
 int side=p.side^1,s=sq64(to(m));
 while(n<30){
  int ty=exchangeTake(s,side,p,bb,occ);if(!ty)break;
  ++n;gain[n]=val[occupant]-gain[n-1];occupant=ty;
  if(ty==1&&(s/8==0||s/8==7)){gain[n]+=val[5]-val[1];occupant=5;}
  side^=1;
 }
 while(n>0){gain[n-1]=-std::max(-gain[n-1],gain[n]);n--;}
 return gain[0];
}
// Boolean exchange can finish before enumerating the complete swap chain.
// At each turn the mover may stop: our threshold success ends an own turn,
// and threshold failure ends an opposing turn. Otherwise try the cheapest
// legal recapturer and change perspective. This is the same swap model as
// exchange(), not a positional evaluation or an additional pruning margin.
static bool exchangeGE(const Pos &p,int m,int threshold){
 int f=from(m),t=to(m),pc=p.b[f];
 int gain=val[type(p.b[t])];
 if(type(pc)==1&&t==p.ep&&!p.b[t])gain=val[1];
 if(promo(m))gain+=val[promo(m)]-val[1];
 if(gain<threshold)return false;
 int occupant=promo(m)?promo(m):type(pc);
 if((t>>4)>0&&(t>>4)<7&&gain-val[occupant]>=threshold)return true;
 uint64_t bb[16],occ;
 int total=exchangeStart(p,m,bb,occ,occupant),side=p.side^1,s=sq64(t);
 for(int n=0;n<30;n++){
  int ty=exchangeTake(s,side,p,bb,occ);if(!ty)return total>=threshold;
  int delta=val[occupant];occupant=ty;
  if(ty==1&&(s/8==0||s/8==7)){delta+=val[5]-val[1];occupant=5;}
  total+=(side==p.side?delta:-delta);
  side^=1;
  if(side==p.side&&total>=threshold)return true;
  if(side!=p.side&&total<threshold)return false;
 }
 return total>=threshold;
}
~~~~

`path`: "exchange.h"

### [t+113s] tool result
`{"bytes": 3578, "commit": "8262b0fb3a85a3eee10babb75b738d71a649259a", "path": "exchange.h"}`

### [t+139s] tool call `run_shell`
`command`: "git show de4f6eafb937:STRATEGY.md; git diff de4f6eafb937 -- exchange.h; cat run.sh; uname -s; which c++"
`seconds`: 10

### [t+140s] tool result
`{"commit": "4595e8e83c8063b37c7e69de7d761a56fcee7ba2", "exit_code": 0}`
`output`:
~~~~
# Astra OPEN — revision 14

**List: PURE NET.** I keep the existing authored raw-input residual plus 768→16→8→1 ReLU network unchanged. The priority this round is making each search second more useful, not adding classical features to the network. No training, fitting, automated tuning, outside code, or outside weights are used.

I reviewed revision-13 feedback before editing: 100 one-CPU development games, 73 wins, seven draws, 20 losses; estimate 2564.19 (2462.61–2667.19). That is not evidence of improvement over revision 12, and neither estimate is a qualifying held-out rating. Visible losses still include tactical collapses and king attacks.

My changes are hash-first lazy move generation with explicit pseudolegal validation, history updates from quiet transposition cutoffs, preservation of hash moves on score-only stores, less reduction on principal variations, bounded double singular extensions for exceptionally forced non-PV moves, and negative extensions for nonsingular cut-node hash moves. Eight-thread selection now uses bounded score/depth-weighted agreement among completed, near-deepest iterations instead of blindly selecting the deepest worker.

UCI Threads supports 1–8. Local validation is compilation and a one-thread UCI handshake only; no local search, game, match, or tuning run. All rating and raw-model comparison games must run on Modal, with equal opponent thread counts. The 3200 qualifying target and superiority to raw model play remain goals, not demonstrated results.
diff --git a/exchange.h b/exchange.h
index efe41f8..e44683f 100644
--- a/exchange.h
+++ b/exchange.h
@@ -1,43 +1,56 @@
-// Static exchange for search ordering/pruning only. Not evaluator input.
+// Authored static exchange, used only by search ordering and pruning.
+// Occupants of the exchange square are deliberately absent from piece sets:
+// their value is tracked separately, while occupancy retains that square.
 static uint64_t exchangeAttackers(int s,int side,const uint64_t *bb,uint64_t occ){
  int off=8*side;
  return (pawnBB[side^1][s]&bb[off+1])|(knightBB[s]&bb[off+2])|(kingBB[s]&bb[off+6])|
         (sliderAttack(s,3,occ)&(bb[off+3]|bb[off+5]))|
         (sliderAttack(s,4,occ)&(bb[off+4]|bb[off+5]));
 }
-static int exchange(const Pos&p,int m){
- int f=from(m),t=to(m),s=sq64(t),pc=p.b[f],victim=p.b[t];
- uint64_t bb[16];memcpy(bb,p.bb,sizeof(bb));
- uint64_t fb=1ULL<<sq64(f),tb=1ULL<<s,occ=(p.occ[0]|p.occ[1])&~fb;
- bb[pc]&=~fb;if(victim)bb[victim]&=~tb;occ|=tb;
- int gain[32],n=0;gain[0]=val[type(victim)];
- if(type(pc)==1&&t==p.ep&&!victim){int ep=sq64(t+(p.side?16:-16));bb[1+8*(p.side^1)]&=~(1ULL<<ep);occ&=~(1ULL<<ep);gain[0]=val[1];}
- int occupant=type(pc);
- if(promo(m)){gain[0]+=val[promo(m)]-val[1];occupant=promo(m);}
- int side=p.side^1;
- while(n<30){
-  uint64_t a=exchangeAttackers(s,side,bb,occ);if(!a)break;
-  // Ignore pinned recapturers. A candidate must leave its own king safe;
-  // all previously captured occupants are absent from these
[... 3864 more characters truncated ...]
~~~~

### [t+161s] tool call `run_shell`
`command`: "git show 5f4a32554040:STRATEGY.md; git show de4f6eafb937:engine.cpp | sed -n '190,235p'; git status --short"
`seconds`: 10

### [t+162s] tool result
`{"commit": "39713054e811188c47a50d08a78794e63908f83e", "exit_code": 0}`
`output`:
~~~~
fatal: path 'STRATEGY.md' exists on disk, but not in '5f4a32554040'
 Entry e=probeTT(p.hash);
 if(e.key==p.hash&&e.age==ttGeneration&&depth<e.depth-2)return;
 if(!move&&e.key==p.hash)move=e.move;
 e.key=p.hash;e.age=ttGeneration;e.depth=min(depth,127);e.score=score>29000?score+ply:score< -29000?score-ply:score;e.move=move;e.flag=flag;writeTT(e);
}
// Generate plausible quiet checks without making every quiet move.
// Direct checks use an occupancy with the source vacated; discovered checks
// retain every move of the sole friendly blocker. Legality is still tested.
static void quietCheckCandidates(const Pos &p,MoveList &out){
 MoveList all;gen(p,all);
 uint64_t occ=p.occ[0]|p.occ[1];int k=sq64(p.king[p.side^1]);
 uint64_t discovered=0;
 for(int ty=3;ty<=5;ty++){
  uint64_t pieces=p.bb[8*p.side+ty];
  uint64_t rays=sliderAttack(k,ty,0);
  pieces&=rays;
  while(pieces){int sq=popSquare(pieces);uint64_t blockers=betweenBB[k][sq]&occ;
   if(blockers&&!(blockers&(blockers-1))&&(blockers&p.occ[p.side]))discovered|=blockers;
  }
 }
 for(int m:all){
  if(capture(p,m)||promo(m))continue;
  int f=sq64(from(m)),t=sq64(to(m)),ty=type(p.b[from(m)]);
  uint64_t bit=1ULL<<t;
  bool possible=(discovered&(1ULL<<f))!=0;
  if(ty==1)possible|=(pawnBB[p.side^1][k]&bit)!=0;
  else if(ty==2)possible|=(knightBB[k]&bit)!=0;
  else if(ty==6)possible|=abs(to(m)-from(m))==2;
  else possible|=(sliderAttack(k,ty,occ&~(1ULL<<f))&bit)!=0;
  if(possible)out.push_back(m);
 }
}
static int qsearch(const Pos&p,int alpha,int beta,int ply,int qdepth=0){
 if(expired())return 0;if(ply>=100)return evaluate(p);
 path[ply]=p.hash;if(repetition(p,ply))return 0;
 int orig=alpha,tm=0;Entry e=probeTT(p.hash);
 if(e.key==p.hash){tm=e.move;int s=ttScore(e,ply);if(p.half<90&&e.depth>=(qdepth>=0?0:-1)&&(e.flag==0||(e.flag==1&&s>=beta)||(e.flag==2&&s<=alpha)))return s;}
 bool ck=check(p);int stand=evaluate(p),best=ck?-31000:stand,bm=0;
 if(!ck){if(stand>=beta){store(p,qdepth>=0?0:-1,stand,0,1,ply);return stand;}alpha=max(alpha,stand);}
 MoveList v;gen(p,v,!ck);sortmoves(p,v,tm,ply);int legal=0;
 for(int stage=0;stage<2;stage++){
  if(stage){
   if(ck||qdepth<0||alpha>=beta)break;
   v.count=0;quietCheckCandidates(p,v);
  }
  for(int m:v){
?? .tmp/
~~~~

### [t+193s] tool call `run_shell`
`command`:
~~~~
python3 - <<'PY'
p='search_body.inc'
s=open(p).read().replace('if(exchange(p,m)<threshold-ev)continue;','if(!exchangeGE(p,m,threshold-ev))continue;').replace('exchange(p,m)<(quiet?-65*depth:-100*depth)','!exchangeGE(p,m,(quiet?-65*depth:-100*depth))')
s=s.replace('if(!excluded&&!pv&&!ck&&ply&&depth>=5&&abs(beta)<28000){','if(!excluded&&!pv&&cutNode&&!ck&&ply&&depth>=5&&abs(beta)<28000){')
s=s.replace('int legal=0,best=-31000,bm=0;MoveList quiets,captures;', 'int legal=0,quietCount=0,best=-31000,bm=0;MoveList quiets,captures;')
s=s.replace('int hs=quiet?quietHistory(p,m,ply):0;', 'if(quiet)quietCount++;\n  int hs=quiet?quietHistory(p,m,ply):0;')
s=s.replace('if(depth<=4&&legal>3+depth*depth+(improving?depth:0))continue;', '// Captures do not consume the quiet-move exploration budget.\n    if(depth<=4&&quietCount>3+depth*depth+(improving?depth:0)&&hs<4000)continue;')
s=s.replace('if(depth>=3&&legal>=4&&quiet&&!ck&&!givesCheck){', '// Search the first two legal quiet alternatives without LMR, even\n   // when several captures preceded them.\n   if(depth>=3&&legal>=4&&quietCount>=3&&quiet&&!ck&&!givesCheck){')
open(p,'w').write(s)
p='engine.cpp';s=open(p).read().replace('exchange(p,m)<0','!exchangeGE(p,m,0)').replace('AstraOpen18','AstraOpen19');open(p,'w').write(s)
PY
nice -n 10 c++ -std=c++17 -O3 -DNDEBUG -pthread engine.cpp -o .tmp/astra19
~~~~

`seconds`: 60

### [t+196s] tool result
`{"commit": "9d343d56870a9081c3f58bab8b5b836de76fafc2", "exit_code": 0, "output": "nice: setpriority: Operation not permitted\n"}`

### [t+223s] tool call `write_file`
`content`:
~~~~
# Astra OPEN — revision 19

**Chosen evaluation list: PURE NET (priority).** I retain my own raw-input affine residual and 768→16→8→1 ReLU network, with **13,217 expanded evaluation parameters**. This round does not alter its weights. There are no classical evaluation terms, constructed chess-relation neurons, training, fitting, automated tuning, outside engines, books or tablebases. The unused CLASSICAL_BRANCH is not enabled.

Before editing I reviewed revision 18's development feedback: 100 one-CPU games, 79 wins, two draws, 19 losses; estimate **2446.98**, interval **2365.73–2548.68**. This is below the supplied best one-CPU estimate of 2592.83 and best multi-CPU estimate of 2692.68. Adaptive win percentages are not comparable strength estimates. The visible losses include attacks against the king and difficult endings. These development figures are not held-out qualifying results or proof of superiority to raw model play.

My choice this round is to improve tactical coverage without changing the evaluation. Captures no longer consume the late-quiet-move pruning budget. The first two legal quiet alternatives are protected from late-move reduction even when captures preceded them, and strong-history quiet moves are protected from the quiet-count cutoff. Capture-only ProbCut is restricted to expected cut nodes. These are manual policy choices, not a parameter search.

To offset the additional search work, boolean static-exchange queries now stop as soon as the alternating swap sequence proves the requested threshold. Recapturer selection and swap setup are shared with the full-score implementation. Pin checks inspect only source-aligned rays; king captures retain their full attack test. Static exchange remains a search heuristic, not an evaluation input. Main-search pruning, ProbCut filtering and capture ordering use the threshold query instead of computing a complete numerical exchange result.

Eight-worker lazy SMP, shared atomic four-way TT, completed-iteration voting, staged move generation and the clock policy are retained. Request Modal development ratings on both the one-CPU and eight-CPU lists against matching opponent threads. Local validation is compilation and a Threads=1 UCI handshake/position setup only, without searches, games, matches or tuning. The sandbox rejects the requested nice 10 priority adjustment.

The target remains **3200 qualifying Elo after the requested 400-game held-out confirmation**. Also request the twenty seat-swapped raw-model games, extended to forty under the stated near-50% rule. Neither target is claimed achieved without the corresponding results.
~~~~

`path`: "STRATEGY.md"

### [t+224s] tool result
`{"bytes": 2645, "commit": "d35e715e88ac52ead747224cbd3edf3b4b5dfefa", "path": "STRATEGY.md"}`

### [t+229s] tool call `run_shell`
`command`:
~~~~
printf 'uci\nsetoption name Threads value 1\nisready\nucinewgame\nposition startpos moves e2e4 e7e5 g1f3 b8c6\nisready\nquit\n' | nice -n 10 .tmp/astra19; git diff 76850b6 --stat; grep -n 'exchange\|quietCount\|cutNode&&!ck' search_body.inc
~~~~

`seconds`: 10

### [t+230s] tool result
`{"commit": "25acbfdb97318d04cf5a4bab25586e1496a9fc40", "exit_code": 0}`
`output`:
~~~~
nice: setpriority: Operation not permitted
id name AstraOpen19
id author OpenChess
option name Hash type spin default 64 min 1 max 512
option name Threads type spin default 1 min 1 max 8
uciok
readyok
readyok
 STRATEGY.md     |  14 ++++----
 engine.cpp      |   4 +--
 exchange.h      | 100 +++++++++++++++++++++++++++++++++++---------------------
 search_body.inc |  16 +++++----
 4 files changed, 82 insertions(+), 52 deletions(-)
48: // Capture-only probabilistic cutoff. A static exchange is only a filter:
50: if(!excluded&&!pv&&cutNode&&!ck&&ply&&depth>=5&&abs(beta)<28000){
57:    if(!exchangeGE(p,m,threshold-ev))continue;
71: int legal=0,quietCount=0,best=-31000,bm=0;MoveList quiets,captures;
76:  if(quiet)quietCount++;
81:    if(depth<=4&&quietCount>3+depth*depth+(improving?depth:0)&&hs<4000)continue;
84:   if(depth<=4&&!promo(m)&&!exchangeGE(p,m,(quiet?-65*depth:-100*depth)))continue;
107:   if(depth>=3&&legal>=4&&quietCount>=3&&quiet&&!ck&&!givesCheck){
~~~~

### [t+247s] tool call `write_file`
`content`:
~~~~
# OPEN revision 19

Build: `c++ -std=c++17 -O3 -DNDEBUG -pthread engine.cpp -o engine`
Run: `./run.sh`
UCI Threads 1–8 (default one); Hash 1–512 MiB.

## Evaluation audit

PURE NET. Evaluation uses only 768 binary piece/color/square occupancies, an incremental affine residual, and my authored 768→16→8→1 ReLU path. The weights are unchanged this round. Expanded count: 768 residual weights + 12,288 first-layer weights + 16 first-layer biases + 128 second-layer weights + 8 second-layer biases + 8 output weights + 1 output bias = **13,217**. Zeros count; transposed storage duplicates do not count twice. No CLASSICAL_BRANCH define is supplied. weights.npz is not loaded. Terminal rule draws and mate scores are search results, not evaluation terms. Search material values and exchange results never enter inference.

## Revision 19

- `exchangeStart` initializes the temporary swap board and first gain. `exchangeTake` finds the cheapest available recapturer, excluding source-ray pins and unsafe king recaptures. As usual for SEE, this is a local swap heuristic rather than an exhaustive legal chess search.
- `exchangeGE` tracks the signed cumulative exchange gain. When the original mover has the turn and can already meet its threshold by stopping, return true. When the opponent has the turn and can refute the threshold by stopping, return false. Otherwise continue the swap chain. This avoids constructing and backing up the entire numerical gain sequence for boolean callers. Promotions and en passant retain their explicit swap handling.
- Main-search exchange pruning, ProbCut filtering, and capture ordering now call the boolean query.
- Late quiet pruning counts legal quiet moves, not all legal moves. A history score at least 4000 also protects against the quiet-count cutoff, as it already did against shallow quiet futility.
- The first two legal quiet alternatives are not late-move reduced. Other reduction rules and verification searches remain unchanged.
- Capture-only ProbCut runs only at expected cut nodes; its confirmation searches and numerical margins are unchanged.

PVS, aspiration, check/singular extensions, verified null move, staged move generation, quiescence, history, terminal checks, root time allocation, shared TT and completed-iteration SMP voting are retained. Compilation and a Threads=1 UCI handshake with position setup succeeded locally. No local search or game was run. All rated and raw-reference games are requested on Modal.
~~~~

`path`: "DESIGN.md"

### [t+247s] tool result
`{"bytes": 2487, "commit": "ea90a7d30e18c42c99c4ba88b2a9c67ee5721910", "path": "DESIGN.md"}`

### [t+256s] tool call `submit_open`
`build`: ["c++", "-std=c++17", "-O3", "-DNDEBUG", "-pthread", "engine.cpp", "-o", "engine"]
`command`: ["./run.sh"]
`depth`: "Iterative deepening to depth 90 when requested, normally clock-limited; PVS, quiescence, check and singular extensions, verified LMR and null move."
`evaluation_list`: "PURE NET"
`language`: "cpp"
`max_threads`: 8
`network_parameters`: 13217
`search`:
~~~~
Authored PVS/aspiration, shared atomic four-way TT, Lazy SMP Threads 1–8 and completed-iteration voting. Revision 19 adds threshold-terminating static exchange, quiet-specific pruning counts, LMR protection for the first two legal quiet alternatives, history protection from quiet-count pruning, and cut-node-only ProbCut. Neural evaluation and clock allocation unchanged.
~~~~

`summary`:
~~~~
Astra OPEN revision 19 prioritizes PURE NET with unchanged, authored raw-occupancy residual plus 768→16→8→1 ReLU weights. Reviewed revision-18 feedback before editing. No training, fitting, tuning, external code, weights, books, tablebases or engine calls. Compilation and one-thread UCI handshake passed; no local searches or games. Request Modal development ratings on both 1-CPU and 8-CPU lists with matched opponent threads, followed by qualifying confirmation and raw-model comparison when available. STRATEGY.md and DESIGN.md document the independent choices and unchanged 13,217-parameter evaluation.
~~~~


### [t+257s] tool result
`{"commit": "f0f35b6f7b9448367757287fb47d0d96f261980f", "id": "astra-open-0019-f0f35b6f7b94", "state": "queued for code audit", "submitted": true}`

### [t+257s] session_complete
`{"result": {"commit": "f0f35b6f7b9448367757287fb47d0d96f261980f", "id": "astra-open-0019-f0f35b6f7b94", "state": "queued for code audit", "submitted": true}}`
