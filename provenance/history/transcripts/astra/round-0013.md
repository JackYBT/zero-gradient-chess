# Astra line `open/astra`, round 0013

## Attempt `attempt-1795883039173359000`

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


Ignore earlier coordinator technique lists. Choose your own strategy for the goal. Continue continuous rounds immediately from your own existing code and weights. Do not spend the whole round planning. All games and rated matches run on Modal. Never run a local chess game or match. You may compile and run UCI handshake tests locally. Build and improve your own chess program for maximum Elo. Your own prior FIXED network, if supplied, is weights.npz. You may reuse it or replace it with your own chosen values. Inspect supplied source with read_file using a repo/ prefix. Write a portable UCI program in your sandbox, test it locally with one thread, and submit it for audit and timed adaptive play. Review read_feedback before editing. Your previous best entries are: {"1-CPU": {"id": "astra-open-0012-45eb2fa0614d", "commit": "45eb2fa0614d8696a1dd2fde066a868fbc1733fb", "estimate": {"elo": 2582.8525855177104, "low": 2503.6688960529436, "high": 2666.8732057065336, "one_sided": false}}, "multi-CPU": {"id": "astra-open-0008-5f4a32554040", "commit": "5f4a32554040bcf48b392c0e7d86df54bc2cbac0", "estimate": {"elo": 2692.6750502105915, "low": 2595.1566812955434, "high": 2811.488657211672, "one_sided": false}}}
~~~~

### [t+6s] tool call `read_feedback`


### [t+6s] tool result
`{"book": "dev", "page": 0, "pages": 6}`
`text`:
~~~~
{"id": "astra-open-0012-45eb2fa0614d", "commit": "45eb2fa0614d8696a1dd2fde066a868fbc1733fb", "book": "dev", "rated": true, "lists": {"1-CPU": {"games": 100, "wins": 71, "draws": 9, "losses": 20, "estimate": {"elo": 2582.8525855177104, "low": 2503.6688960529436, "high": 2666.8732057065336, "one_sided": false}, "lost_games": [{"id": "loss-1", "pgn": "[Event \"hwchess-adaptive\"]\n[Site \"local\"]\n[Date \"2026.11.28\"]\n[Round \"125.1\"]\n[White \"open:astra-open-0012-45eb2fa0614d:src@10+0.1\"]\n[Black \"sf:1320@10+0.1\"]\n[Result \"0-1\"]\n[FEN \"r1bq1rk1/p2pppbp/1pn3p1/2p2n2/2P5/1PN1P1P1/P2PNPBP/R1BQ1RK1 w - - 0 9\"]\n[SetUp \"1\"]\n[PlyCount \"40\"]\n[Termination \"checkmate\"]\n[TimeControl \"10+0.1\"]\n[Opening \"8moves_v3:28392\"]\n[Pair \"124\"]\n\n9. Bb2 Bb7 10. g4 Nh4 11. Bh1 f5 12. g5 Qb8 13. d4 f4 14. dxc5 Ne5 15. Bxb7 Qxb7 16. c6 Nef3+ 17. Kh1 dxc6 18. Nxf4 Rad8 19. Qc2 Rd2 20. Qb1 Qc8 21. c5 e5 22. Ne4 exf4 23. Qc1 Qh3 24. Qc4+ Rf7 25. Qxf7+ Kxf7 26. Nd6+ Ke6 27. Bxg7 b5 28. exf4 Qg2# 0-1\n\n", "analysis": "[Event \"hwchess-adaptive\"]\n[Site \"local\"]\n[Date \"2026.11.28\"]\n[Round \"125.1\"]\n[White \"open:astra-open-0012-45eb2fa0614d:src@10+0.1\"]\n[Black \"sf:1320@10+0.1\"]\n[Result \"0-1\"]\n[FEN \"r1bq1rk1/p2pppbp/1pn3p1/2p2n2/2P5/1PN1P1P1/P2PNPBP/R1BQ1RK1 w - - 0 9\"]\n[SetUp \"1\"]\n[PlyCount \"40\"]\n[Termination \"checkmate\"]\n[TimeControl \"10+0.1\"]\n[Opening \"8moves_v3:28392\"]\n[Pair \"124\"]\n\n9. Bb2 Bb7 10. g4 Nh4 11. Bh1 f5 12. g5 Qb8 13. d4 { mistake: evaluation +0.4 for -> -1.0 for the losing side; engine preferred f4 } 13... f4 14. dxc5 Ne5 15. Bxb7 Qxb7 16. c6 { mistake: evaluation -2.8 for -> -6.6 for the losing side; engine preferred e4 } 16... Nef3+ 17. Kh1 dxc6 18. Nxf4 Rad8 19. Qc2 Rd2 20. Qb1 Qc8 21. c5 { mistake: evaluation -8.2 for -> -14.2 for the losing side; engine preferred Qe4 } 21... e5 22. Ne4 { mistake: evaluation -11.9 for -> -14.0 for the losing side; engine preferred b4 } 22... exf4 23. Qc1 { mistake: evaluation -14.6 for -> forced mate against the losing side; engine preferred Qc2 } 23... Qh3 24. Qc4+ Rf7 25. Qxf7+ Kxf7 26. Nd6+ Ke6 27. Bxg7 b5 28. exf4 Qg2# 0-1\n\n"}, {"id": "loss-2", "pgn": "[Event \"hwchess-adaptive\"]\n[Site \"local\"]\n[Date \"2026.11.28\"]\n[Round \"123.1\"]\n[White \"open:astra-open-0012-45eb2fa0614d:src@10+0.1\"]\n[Black \"sf:2300@10+0.1\"]\n[Result \"0-1\"]\n[FEN \"rnbq1rk1/p1pp2pp/4p3/1p3p2/2PPn3/PP6/2Q1PPPP/R1B1KBNR w KQ - 0 9\"]\n[SetUp \"1\"]\n[PlyCount \"80\"]\n[Termination \"checkmate\"]\n[TimeControl \"10+0.1\"]\n[Opening \"8moves_v3:32763\"]\n[Pair \"122\"]\n\n9. cxb5 c6 10. bxc6 Qh4 11. e3 Nxc6 12. b4 Bb7 13. Nf3 Qg4 14. b5 Ne7 15. Ne5 Qh4 16. Nxd7 Rfd8 17. Ne5 Rac8 18. Qb2 Bd5 19. Bd3 Ng5 20. Bf1 Be4 21. Nd3 e5 22. Qb3+ Kh8 23. Bb2 Nd5 24. Nc5 exd4 25. Bxd4 f4 26. Rc1 Ne6 27. Rc4 Nxc5 28. Bxc5 fxe3 29. Qb2 Nb6 30. Bxe3 Nxc4 31. Qc3 Bd5 32. Qb4 Qe4 33. b6 axb6 34. Rg1 Qe5 35. Bxc4 Bxc4 36. Qxc4 Rxc4 37. Kf1 Qa1+ 38. Ke2 Qb2+ 39. Kf3 Qc2 40. h3 Qf5+ 41. Kg3 
[... 7000 more characters truncated ...]
~~~~

### [t+8s] tool call `run_shell`
`command`: "ls -la"
`seconds`: 10

### [t+8s] tool result
`{"commit": "9f9a85ebd96d2d87f6bff2c4c0416d5725fabad8", "exit_code": 0}`
`output`:
~~~~
total 488
drwxr-xr-x@ 26 502  0    832 Nov 28 15:53 .
drwxr-xr-x@  5 502  0    160 Nov 28 09:00 ..
drwxr-xr-x@ 12 502  0    384 Nov 28 15:55 .git
-rw-r--r--@  1 502  0     42 Nov 28 14:56 .gitignore
drwxr-xr-x@ 28 502  0    896 Nov 28 16:24 .tmp
-rw-r--r--@  1 502  0   4450 Nov 28 15:54 DESIGN.md
-rw-r--r--@  1 502  0    723 Nov 28 15:54 STRATEGY.md
-rw-r--r--@  1 502  0   1502 Nov 28 14:13 board_tables.h
-rw-r--r--@  1 502  0   2250 Nov 28 14:12 classical_eval.h
-rw-r--r--@  1 502  0  18986 Nov 28 15:53 engine.cpp
-rw-r--r--@  1 502  0    773 Nov 28 15:55 engine.json
-rw-r--r--@  1 502  0   1920 Nov 28 14:54 exchange.h
-rw-r--r--@  1 502  0   4827 Nov 28 13:32 extra_net.h
-rw-r--r--@  1 502  0   1401 Nov 28 14:13 fast_sliders.h
-rw-r--r--@  1 502  0    868 Nov 28 13:31 history.h
-rw-r--r--@  1 502  0   3873 Nov 28 14:12 improve10.py
-rw-r--r--@  1 502  0   1466 Nov 28 14:54 move_picker.h
-rw-r--r--@  1 502  0  71010 Nov 28 10:40 network.h
-rw-r--r--@  1 502  0   2355 Nov 28 14:53 parallel_tt.h
-rw-r--r--@  1 502  0   6996 Nov 28 14:13 pure_network.h
-rw-r--r--@  1 502  0   3941 Nov 28 13:49 revise.py
-rw-r--r--@  1 502  0   4388 Nov 28 14:53 revision11.py
-rw-r--r--@  1 502  0   3090 Nov 28 15:53 revision12.py
-rwxr-xr-x@  1 502  0     55 Nov 28 10:45 run.sh
-rw-r--r--@  1 502  0   5113 Nov 28 15:53 search_body.inc
-rw-r--r--@  1 502  0  54842 Nov 28 09:00 weights.npz
~~~~

### [t+12s] tool call `read_file`
`limit`: 260
`path`: "engine.cpp"

### [t+12s] tool result
`{"next_offset": 260, "path": "engine.cpp"}`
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
#ifdef CLASSICAL_BRA
~~~~

### [t+14s] tool call `run_shell`
`command`: "cat STRATEGY.md DESIGN.md engine.json; cat engine.cpp"
`seconds`: 10

### [t+15s] tool result
`{"commit": "0f2489d716bf71f2bf25c4d3aabe88698a8247a5", "exit_code": 0}`
`output`:
~~~~
PURE NET first: retain my own 768-input linear-residual plus 16→8 ReLU network; evaluation uses only raw piece/color/square inputs and unchanged manually authored weights.
Round 12 targets search throughput with cached absolute-pin legality, and selective depth with capture ProbCut confirmed by quiescence and reduced search; searched TT bounds guide pruning, not neural evaluation.
The separate ANY-BUT-TRAINING hybrid remains active and receives the same search changes, retaining its explicitly labelled authored chess features.
No training, fitting, tuning sweeps or copied resources. Local validation is compilation and single-thread UCI handshakes only; games, raw-model comparisons and ratings must run on Modal.
# OPEN revision 12 — PURE NET priority; active hybrid branch

## Provenance and evaluation

This is a continuation of my own revision-11 sources. No external engine source, weights, books or tablebases are used. No training, fitting or automated tuning is performed. `revision12.py` is a deterministic source-edit script, not an experiment runner or parameter selector. No external engine is called during play.

The default PURE NET build retains the unchanged `pure_network.h`: 768 raw piece/color/square inputs, a linear residual, and a 768→16 ReLU→8 ReLU→1 path. Evaluation does not read attacks, pins, material counts, mobility, phase or any other computed chess feature. The pin cache introduced here is used solely by legal move validation. Static exchange values and TT bounds are used solely by search.

Expanded evaluation parameter count: **13,217** = 768 residual coefficients + 12,288 first-layer weights + 16 first-layer biases + 128 second-layer weights + eight second-layer biases + eight output weights + one output bias. Zeros are included. The transposed input table is a copy, not another independently chosen parameter set. The supplied NPZ is not loaded.

The separate `-DCLASSICAL_BRANCH` build targets **ANY-BUT-TRAINING** and retains my earlier `network.h`, `extra_net.h` and `classical_eval.h`. Its authored chess relations, mobility and king-pressure terms are not claimed to be PURE NET. Its unchanged expanded evaluation parameter count is **446,550**, as recorded in the preceding branch documentation. Both branches are submitted separately.

## Revision-12 search changes

* Cache absolute pins per position. Enemy sliding rays are found with friendly pieces removed; a ray with exactly one friendly intervening piece identifies a pin. Unchecked, unpinned nonking moves need no second full attack query after making the move. King moves, moves from check, pinned moves and en passant retain the full legality test. Normal and null moves invalidate the child cache.
* Capture ProbCut is limited to non-PV, non-check nodes of depth at least five, outside mate bounds. A capture must pass the static-exchange filter, quiescence at beta+190, and a depth-4 legal search before it can cut off. At most three legal candidate captures are tried. A suffici
[... 6984 more characters truncated ...]
~~~~

### [t+17s] tool call `run_shell`
`command`: "cat search_body.inc; cat pure_network.h; sed -n '115,420p' engine.cpp"
`seconds`: 10

### [t+19s] tool result
`{"commit": "362e251182cfe4234b5bf4ddd0955cbb300f82c7", "exit_code": 0}`
`output`:
~~~~
static int search(const Pos&p,int depth,int alpha,int beta,int ply,bool allowNull=true,int excluded=0){
 if(depth<=0)return qsearch(p,alpha,beta,ply);
 if(expired())return 0;
 if(ply>=100)return evaluate(p);
 path[ply]=p.hash;
 if(ply&&repetition(p,ply))return 0;
 if(ply){alpha=max(alpha,-30000+ply);beta=min(beta,29999-ply);if(alpha>=beta)return alpha;}
 bool ck=check(p),pv=beta-alpha>1;
 if(ck&&ply<2*local->rootDepth)depth++;
 int orig=alpha,tm=0,ts=0;
 Entry e=probeTT(p.hash);
 if(e.key==p.hash){
  tm=e.move;ts=ttScore(e,ply);
  if(!excluded&&ply&&!pv&&p.half<90&&e.depth>=depth&&(e.flag==0||(e.flag==1&&ts>=beta)||(e.flag==2&&ts<=alpha)))return ts;
 }
 int ev=evaluate(p);local->evals[ply]=ev;
 bool improving=ply>=2&&!ck&&ev>local->evals[ply-2];
 // A searched TT bound can tighten the value used for pruning. The raw
 // neural value above remains the improving-history value.
 if(!excluded&&e.key==p.hash&&abs(ts)<29000&&p.half<90){
  if(e.flag==0||(e.flag==1&&ts>ev)||(e.flag==2&&ts<ev))ev=ts;
 }
 if(!excluded&&!pv&&!ck&&ply&&depth<=5&&ev-(improving?90:110)*depth>=beta&&abs(beta)<29000)return ev;
 if(!excluded&&!pv&&!ck&&allowNull&&depth>=3&&ev>=beta&&ply&&abs(beta)<29000){
  bool material=(p.bb[8*p.side+2]|p.bb[8*p.side+3]|p.bb[8*p.side+4]|p.bb[8*p.side+5])!=0;
  if(material){
   Pos q=p;q.side^=1;q.checked=-1;q.pinsReady=false;q.hash^=sideKey;
   if(q.ep>=0)q.hash^=epKeys[q.ep];q.ep=-1;q.half=0;
   local->prevPiece[ply+1]=0;
   int reduction=3+depth/5+min(2,max(0,(ev-beta)/200));
   int score=-search(q,depth-reduction,-beta,-beta+1,ply+1,false);
   if(abortSearch)return 0;
   if(score>=beta&&score<29000){
    if(depth<9)return score;
    int verify=search(p,depth-reduction,beta-1,beta,ply,false);
    if(abortSearch)return 0;
    if(verify>=beta)return score;
   }
  }
 }
 // Capture-only probabilistic cutoff. A static exchange is only a filter:
 // both quiescence and a reduced legal search must confirm the high bound.
 if(!excluded&&!pv&&!ck&&ply&&depth>=5&&abs(beta)<28000){
  int threshold=beta+190;
  bool contradicted=e.key==p.hash&&e.depth>=depth-3&&e.flag!=1&&ts<threshold;
  if(!contradicted){
   MoveList caps;gen(p,caps,true);sortmoves(p,caps,tm,ply);
   int tried=0;
   for(int m:caps){
    if(exchange(p,m)<threshold-ev)continue;
    Pos q;if(!make(p,m,q))continue;
    local->prevPiece[ply+1]=p.b[from(m)];local->prevTo[ply+1]=to(m);
    int score=-qsearch(q,-threshold,-threshold+1,ply+1);
    if(abortSearch)return 0;
    if(score>=threshold)score=-search(q,depth-4,-threshold,-threshold+1,ply+1);
    if(abortSearch)return 0;
    if(score>=threshold){store(p,depth-3,score,m,1,ply);return score;}
    if(++tried>=3)break;
   }
  }
 }
 if(!excluded&&depth>=5&&!tm&&!ck)depth--;
 MoveList v;gen(p,v);MovePicker picker(p,v,tm,ply);
 int legal=0,best=-31000,bm=0;MoveList quiets,captures;
 for(int m;(m=picker.take());){
  if(m==excluded)continue;
  Pos q;if(!make(p,m,q,false))continue;
  legal++;bool quiet=!capture(p,m)&&!promo(m),givesCheck=check(q);

[... 7000 more characters truncated ...]
~~~~

### [t+20s] tool call `run_shell`
`command`: "sed -n '115,260p' engine.cpp"
`seconds`: 10

### [t+21s] tool result
`{"commit": "f6573be5c804d645b022335fe49a7f58849bc593", "exit_code": 0}`
`output`:
~~~~
struct MoveList {
 int data[256], count=0;
 void push_back(int m){data[count++]=m;}
 int* begin(){return data;} int* end(){return data+count;}
 const int* begin()const{return data;} const int* end()const{return data+count;}
 size_t size()const{return count;} int& operator[](size_t i){return data[i];}
};
static void gen(const Pos&p,MoveList&v,bool caps=false){
 int side=p.side,off=side*8;uint64_t occ=p.occ[0]|p.occ[1],enemy=p.occ[side^1]&~p.bb[(side^1)*8+6];
 uint64_t pawns=p.bb[off+1];
 while(pawns){int s64=popSquare(pawns),s=sq88(s64),d=side?-16:16,t=s+d;
  bool prom=(s64/8)==(side?1:6);
  if(!(t&0x88)&&!p.b[t]){if(prom){for(int r=5;r>=2;r--)v.push_back(move(s,t,r));}
   else if(!caps){v.push_back(move(s,t));if(s64/8==(side?6:1)&&!p.b[t+d])v.push_back(move(s,t+d));}}
  uint64_t targets=pawnBB[side][s64]&(enemy|(p.ep>=0?(1ULL<<sq64(p.ep)):0ULL));
  while(targets){t=sq88(popSquare(targets));if(prom){for(int r=5;r>=2;r--)v.push_back(move(s,t,r));}else v.push_back(move(s,t));}
 }
 for(int ty=2;ty<=6;ty++){
  uint64_t pieces=p.bb[off+ty];while(pieces){int s64=popSquare(pieces),s=sq88(s64);
   uint64_t a=ty==2?knightBB[s64]:ty==6?kingBB[s64]:sliderAttack(s64,ty,occ);
   a&=caps?enemy:~(p.occ[side]|p.bb[(side^1)*8+6]);
   while(a)v.push_back(move(s,sq88(popSquare(a))));
  }
 }
 if(!caps){int base=side?112:0,mask=side?4:1,s=base+4;
  if(p.king[side]==s&&!attacked(p,s,side^1)){
   if((p.castle&mask)&&p.b[base+7]==4+off&&!p.b[base+5]&&!p.b[base+6]&&!attacked(p,base+5,side^1)&&!attacked(p,base+6,side^1))v.push_back(move(s,base+6));
   if((p.castle&(mask*2))&&p.b[base]==4+off&&!p.b[base+1]&&!p.b[base+2]&&!p.b[base+3]&&!attacked(p,base+3,side^1)&&!attacked(p,base+2,side^1))v.push_back(move(s,base+2));
  }
 }
 if(check(p)){
  int k=sq64(p.king[side]);
  uint64_t attackers=(pawnBB[side][k]&p.bb[8*(side^1)+1])|
   (knightBB[k]&p.bb[8*(side^1)+2])|
   (sliderAttack(k,3,occ)&(p.bb[8*(side^1)+3]|p.bb[8*(side^1)+5]))|
   (sliderAttack(k,4,occ)&(p.bb[8*(side^1)+4]|p.bb[8*(side^1)+5]));
  uint64_t allowed=0;
  if(attackers && !(attackers&(attackers-1))){int c=__builtin_ctzll(attackers);allowed=attackers|betweenBB[k][c];}
  int n=0;
  for(int m:v)if(type(p.b[from(m)])==6 || (allowed&(1ULL<<sq64(to(m)))) || (type(p.b[from(m)])==1&&to(m)==p.ep))v.data[n++]=m;
  v.count=n;
 }

}
static bool make(const Pos&p,int m,Pos&q,bool neural=true){memcpy(&q,&p,offsetof(Pos,acc));int f=from(m),t=to(m),pc=p.b[f],capt=p.b[t],ty=type(pc);q.hash^=castleKeys[q.castle];if(q.ep>=0)q.hash^=epKeys[q.ep];q.ep=-1;q.half++;if(capt||ty==1)q.half=0;change(q,f,0,false);if(ty==1&&t==p.ep&&!capt)change(q,t+(p.side?16:-16),0,false);change(q,t,promo(m)?promo(m)+p.side*8:pc,false);if(ty==6&&abs(t-f)==2){int rf=t>f?f+3:f-4,rt=t>f?f+1:f-1;change(q,rf,0,false);change(q,rt,4+8*p.side,false);}if(ty==1&&abs(t-f)==32)q.ep=(f+t)/2;if(ty==6)q.castle&=p.side?3:12;for(int s:{f,t}){if(s==0)q.castle&=~2;if(s==7)q.castle&=~1;if(s==112)q.castle&=~8;if(s==119)q.castle&=~4;}q.hash^=castleKeys[q.castle];if(q.ep>=0)q.has
[... 6500 more characters truncated ...]
~~~~

### [t+25s] tool call `run_shell`
`command`: "sed -n '260,400p' engine.cpp; cat parallel_tt.h move_picker.h; tail -35 pure_network.h; cat classical_eval.h"
`seconds`: 10

### [t+26s] tool result
`{"commit": "d96be21677de3b85665704790f278bbb6fd84351", "exit_code": 0}`
`output`:
~~~~
  if(d>=5&&(d+id)%4==0)continue;
  local->rootDepth=d;int score=0;
  while(true){score=search(p,d,a,b,0);if(abortSearch)break;
   if(score<=a&&a>-31000)a=max(-31000,min(a-delta,score-delta));
   else if(score>=b&&b<31000)b=min(31000,max(b+delta,score+delta));
   else break;delta=min(16000,delta*2);
  }
  if(abortSearch)break;last=score;local->doneDepth=d;local->doneScore=score;local->doneMove=rootBest;
 }
}
static void go(const Pos&p,const string&cmd){++ttGeneration;prepareSearch(0);istringstream in(cmd);string x;int wt=1000,bt=1000,wi=0,bi=0,mt=0,moves=0,maxDepth=60;bool unbounded=false,timed=false;while(in>>x){if(x=="infinite")unbounded=true;else if(x=="wtime"){in>>wt;timed=true;}else if(x=="btime"){in>>bt;timed=true;}else if(x=="winc")in>>wi;else if(x=="binc")in>>bi;else if(x=="movetime")in>>mt;else if(x=="movestogo")in>>moves;else if(x=="depth"){in>>maxDepth;unbounded=true;}}
int time=p.side?bt:wt,inc=p.side?bi:wi;int soft=mt?max(1,mt-5):max(1,min(time/5,time/(moves?moves:28)+inc*3/4));int hard=mt?soft:max(1,min(time-25,soft*3));if(unbounded&&!timed&&!mt){soft=86400000;hard=soft;}maxDepth=max(1,min(90,maxDepth));auto start=chrono::steady_clock::now();deadline=start+chrono::milliseconds(hard);nodes=0;abortSearch=false;rootBest=0;MoveList v;gen(p,v);for(int m:v){Pos q;if(make(p,m,q)){rootBest=m;break;}}int completed=rootBest,last=0,stable=0;
vector<thread> helpers;for(int id=1;id<numThreads;id++)helpers.emplace_back(helperSearch,p,id,maxDepth);
for(int d=1;d<=maxDepth;d++){
 int delta=40,a=d>=4?last-delta:-31000,b=d>=4?last+delta:31000;
 local->rootDepth=d;int score=0;
 while(true){
  score=search(p,d,a,b,0);
  if(abortSearch)break;
  if(score<=a && a>-31000){
   a=max(-31000,min(a-delta,score-delta));
  }else if(score>=b && b<31000){
   b=min(31000,max(b+delta,score+delta));
  }else break;
  delta=min(16000,delta*2);
 }
 if(abortSearch)break;
 stable=(completed==rootBest)?stable+1:0;
 int swing=abs(score-last);
 completed=rootBest;last=score;local->doneDepth=d;local->doneScore=score;local->doneMove=completed;
 auto elapsed=chrono::duration_cast<chrono::milliseconds>(chrono::steady_clock::now()-start).count();
 cout<<"info depth "<<d<<" score cp "<<score<<" nodes "<<nodes<<" time "<<elapsed<<" pv "<<text(completed)<<endl;
 // Root instability may use more of the existing hard budget. Fixed
 // movetime remains a fixed deadline, independent of these decisions.
 int target=soft;
 if(!mt && d>=5 && (stable<2 || swing>60))target=soft*3/2;
 if(elapsed>=target||abs(score)>29000)break;
}
stopRequested=true;for(auto &t:helpers)t.join();
int selected=0;
for(int id=1;id<numThreads;id++)if(contexts[id].doneMove&&contexts[id].doneDepth>contexts[selected].doneDepth)selected=id;
if(selected){completed=contexts[selected].doneMove;cout<<"info depth "<<contexts[selected].doneDepth<<" score cp "<<contexts[selected].doneScore<<" pv "<<text(completed)<<endl;}
cout<<"bestmove "<<text(completed)<<endl;}

int main(){thread worker;resizeTT(64);local=&contexts[0];initE
[... 7000 more characters truncated ...]
~~~~

### [t+46s] model (gpt-6-astra)
I reviewed the latest development feedback. I’ll keep PURE NET as the priority and retain the authored raw-input network for this round. The changes will focus on root move ordering, clock allocation, and selective search, shared with the separate hybrid build. Both retain eight-thread support; local testing will be limited to compilation and single-thread UCI handshakes. The 3200 goal remains unproven.


### [t+46s] tool call `run_shell`
`command`: "cat history.h; cat exchange.h; cat classical_eval.h; cat extra_net.h | head -65; git log --oneline -6; cat run.sh"
`seconds`: 10

### [t+46s] tool result
`{"commit": "84ab1c5258eb97dd2393d7bff13a5456c6b26f88", "exit_code": 0}`
`output`:
~~~~
// Search heuristics only: these values never enter neural evaluation.
static int reductions[101][256];
static int16_t &continuationEntry(const Pos&p,int m,int ply){
 int prev=local->prevPiece[ply]*64+sq64(local->prevTo[ply]);
 int now=p.b[from(m)]*64+sq64(to(m));
 return local->continuation[prev*1024+now];
}
static int quietHistory(const Pos&p,int m,int ply){
 int h=hist[p.side][from(m)][to(m)];
 if(ply&&local->prevPiece[ply])h+=continuationEntry(p,m,ply);
 return h;
}
static void updateHistory(const Pos&p,int m,int ply,int bonus){
 int &h=hist[p.side][from(m)][to(m)];h+=bonus-h*abs(bonus)/16384;
 if(ply&&local->prevPiece[ply]){
  int16_t &c=continuationEntry(p,m,ply);int b=bonus/2;
  c+=b-int(c)*abs(b)/8192;
 }
}
static void initReductions(){
 for(int d=1;d<=100;d++)for(int m=1;m<256;m++)
  reductions[d][m]=int(0.65+log(double(d))*log(double(m))/2.4);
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
 while(n>0){gain[n-1]=-std::max(-gain[n-1],gain[n]);n--;}
 return gain[0];
}
// ANY-BUT-TRAINING ONLY. Explicit authored mobility and actual king attacks.
// These chess features are deliberately not presented as PURE NET weights.
static constexpr int mobilityWeight[7]={0,0,4,4,2,1,0};
st
[... 5078 more characters truncated ...]
~~~~

### [t+94s] tool call `write_file`
`content`:
~~~~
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
~~~~

`path`: "revision13.py"

### [t+95s] tool result
`{"bytes": 3962, "commit": "6a44e8452f5124639722fe2a8c10a74284dfc1a0", "path": "revision13.py"}`

### [t+102s] tool call `run_shell`
`command`:
~~~~
python3 revision13.py && nice -n 10 c++ -std=c++17 -O3 -DNDEBUG -pthread engine.cpp -o .tmp/engine13 && printf 'uci\nsetoption name Threads value 1\nisready\nposition startpos moves e2e4 e7e5 g1f3\nquit\n' | nice -n 10 .tmp/engine13 && nice -n 10 c++ -std=c++17 -O3 -DNDEBUG -DCLASSICAL_BRANCH -pthread engine.cpp -o .tmp/hybrid13 && printf 'uci\nsetoption name Threads value 1\nisready\nquit\n' | nice -n 10 .tmp/hybrid13
~~~~

`seconds`: 120

### [t+104s] tool result
`{"commit": "1ea003b3780b1e943a329e1d33f677c275475a36", "exit_code": 1}`
`output`:
~~~~
nice: setpriority: Operation not permitted
In file included from engine.cpp:253:
./search_body.inc:53:16: error: no matching function for call to 'qsearch'
   53 |     int score=-qsearch(q,-threshold,-threshold+1,ply+1,true,0,true);
      |                ^~~~~~~
engine.cpp:221:12: note: candidate function not viable: requires at most 5 arguments, but 7 were provided
  221 | static int qsearch(const Pos&p,int alpha,int beta,int ply,int qdepth=0){
      |            ^       ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
1 error generated.
~~~~

### [t+112s] tool call `run_shell`
`command`:
~~~~
python3 - <<'PY'
from pathlib import Path
p=Path('search_body.inc');s=p.read_text().replace('qsearch(q,-threshold,-threshold+1,ply+1,true,0,true)','qsearch(q,-threshold,-threshold+1,ply+1)');p.write_text(s)
PY
nice -n 10 c++ -std=c++17 -O3 -DNDEBUG -pthread engine.cpp -o .tmp/engine13 && printf 'uci\nsetoption name Threads value 1\nisready\nposition startpos moves e2e4 e7e5 g1f3\nquit\n' | nice -n 10 .tmp/engine13 && nice -n 10 c++ -std=c++17 -O3 -DNDEBUG -DCLASSICAL_BRANCH -pthread engine.cpp -o .tmp/hybrid13 && printf 'uci\nsetoption name Threads value 1\nisready\nquit\n' | nice -n 10 .tmp/hybrid13
~~~~

`seconds`: 120

### [t+119s] tool result
`{"commit": "0563fd1fc73663355562ff2ef11bf47dc78ab673", "exit_code": 0}`
`output`:
~~~~
nice: setpriority: Operation not permitted
nice: setpriority: Operation not permitted
id name AstraOpen13
id author OpenChess
option name Hash type spin default 64 min 1 max 512
option name Threads type spin default 1 min 1 max 8
uciok
readyok
nice: setpriority: Operation not permitted
nice: setpriority: Operation not permitted
id name AstraOpen13
id author OpenChess
option name Hash type spin default 64 min 1 max 512
option name Threads type spin default 1 min 1 max 8
uciok
readyok
~~~~

### [t+133s] tool call `write_file`
`content`:
~~~~
# Astra OPEN — revision 13

PURE NET remains the priority. I retain my own 768-input residual plus 16→8 ReLU network and its manually specified weights. No chess features are added to this evaluator. The separate ANY-BUT-TRAINING hybrid retains its explicitly labelled authored features.

After reviewing revision-12 development feedback (2582.85 estimated one-CPU Elo, not a qualifying held-out result), this round changes search: retain root move scores and subtree work, order non-hash root moves by their prior search results, shorten stable searches only when root effort is concentrated, add two- and four-ply continuation history, and make late-move reduction depend on cut-node expectation and graded history.

These are my own deterministic code changes, not fitting or automated tuning. Both branches support UCI Threads 1–8. Local validation is compilation and single-thread UCI handshake only; games, raw-model comparisons, and ratings must run on Modal. The 3200 goal and superiority over raw play remain unproven; qualifying claims require the requested head-to-head and held-out confirmation.
~~~~

`path`: "STRATEGY.md"

### [t+133s] tool result
`{"bytes": 1114, "commit": "910ffa2b3602b424a3cbf9bf2db1f3d16d3ddaf3", "path": "STRATEGY.md"}`

### [t+141s] tool call `run_shell`
`command`: "git diff 45eb2fa -- engine.cpp parallel_tt.h search_body.inc history.h move_picker.h; tail -n 18 pure_network.h | cut -c1-220"
`seconds`: 10

### [t+142s] tool result
`{"commit": "99e78a3dc860617c81fb170ad0130bc526abfe16", "exit_code": 0}`
`output`:
~~~~
diff --git a/engine.cpp b/engine.cpp
index c82f834..a3e898a 100644
--- a/engine.cpp
+++ b/engine.cpp
@@ -178,6 +178,11 @@ static int &captureHistory(const Pos &p,int m){
 static void updateCaptureHistory(const Pos &p,int m,int bonus){
  int &h=captureHistory(p,m);h+=bonus-h*abs(bonus)/16384;
 }
+static int rootIndex(int m){for(int i=0;i<local->rootCount;i++)if(local->roots[i].move==m)return i;return -1;}
+static void initRoot(const Pos &p){
+ local->rootCount=0;local->rootWork=0;
+ MoveList moves;gen(p,moves);for(int m:moves){Pos q;if(make(p,m,q,false))local->roots[local->rootCount++]={m,-31000,0};}
+}
 static int order(const Pos&p,int m,int tm,int ply){if(m==tm)return 2000000;if(capture(p,m))return ((val[type(p.b[to(m)])]<val[type(p.b[from(m)])]&&exchange(p,m)<0)?-100000:1000000)+val[type(p.b[to(m)])]*16-val[type(p.b[from(m)])]+val[promo(m)]+captureHistory(p,m);if(promo(m))return 900000+val[promo(m)];if(m==killers[ply][0])return 800000;if(m==killers[ply][1])return 799999;if(ply&&m==local->counter[local->prevPiece[ply]][local->prevTo[ply]])return 700000;return quietHistory(p,m,ply)+(local->id?int((uint32_t(m)*uint32_t(local->id*17+3))%31)-15:0);}
 static void sortmoves(const Pos&p,MoveList&v,int tm,int ply){pair<int,int> a[256];int n=0;for(int m:v)a[n++]={order(p,m,tm,ply),m};sort(a,a+n,[](const auto&a,const auto&b){return a.first>b.first;});for(size_t i=0;i<v.size();i++)v[i]=a[i].second;}
 static int ttScore(const Entry&e,int ply){int s=e.score;return s>29000?s-ply:s< -29000?s+ply:s;}
@@ -254,7 +259,7 @@ static void prepareSearch(int id){
  memset(local->prevPiece,0,sizeof(local->prevPiece));
 }
 static void helperSearch(Pos p,int id,int maxDepth){
- prepareSearch(id);int last=0;
+ prepareSearch(id);initRoot(p);int last=0;
  for(int d=1;d<=maxDepth&&!stopRequested.load(memory_order_relaxed);d++){
   int delta=40,a=d>=4?last-delta:-31000,b=d>=4?last+delta:31000;
   if(d>=5&&(d+id)%4==0)continue;
@@ -269,6 +274,7 @@ static void helperSearch(Pos p,int id,int maxDepth){
 }
 static void go(const Pos&p,const string&cmd){++ttGeneration;prepareSearch(0);istringstream in(cmd);string x;int wt=1000,bt=1000,wi=0,bi=0,mt=0,moves=0,maxDepth=60;bool unbounded=false,timed=false;while(in>>x){if(x=="infinite")unbounded=true;else if(x=="wtime"){in>>wt;timed=true;}else if(x=="btime"){in>>bt;timed=true;}else if(x=="winc")in>>wi;else if(x=="binc")in>>bi;else if(x=="movetime")in>>mt;else if(x=="movestogo")in>>moves;else if(x=="depth"){in>>maxDepth;unbounded=true;}}
 int time=p.side?bt:wt,inc=p.side?bi:wi;int soft=mt?max(1,mt-5):max(1,min(time/5,time/(moves?moves:28)+inc*3/4));int hard=mt?soft:max(1,min(time-25,soft*3));if(unbounded&&!timed&&!mt){soft=86400000;hard=soft;}maxDepth=max(1,min(90,maxDepth));auto start=chrono::steady_clock::now();deadline=start+chrono::milliseconds(hard);nodes=0;abortSearch=false;rootBest=0;MoveList v;gen(p,v);for(int m:v){Pos q;if(make(p,m,q)){rootBest=m;break;}}int completed=rootBest,last=0,stable=0;
+initRoot(p);
 vector<thread> helpers;
[... 7000 more characters truncated ...]
~~~~

### [t+153s] tool call `run_shell`
`command`:
~~~~
python3 - <<'PY'
from pathlib import Path
p=Path('search_body.inc');s=p.read_text().replace('if(legal==1)score=-search(q,nd,-beta,-alpha,ply+1);','if(legal==1)score=-search(q,nd,-beta,-alpha,ply+1,true,0,!pv&&!cutNode);');p.write_text(s)
p=Path('revision13.py');s=p.read_text();s += '\n# Keep the quiescence signature separate from the principal search.\np=Path("search_body.inc");s=p.read_text().replace("qsearch(q,-threshold,-threshold+1,ply+1,true,0,true)","qsearch(q,-threshold,-threshold+1,ply+1)").replace("if(legal==1)score=-search(q,nd,-beta,-alpha,ply+1);","if(legal==1)score=-search(q,nd,-beta,-alpha,ply+1,true,0,!pv&&!cutNode);");p.write_text(s)\n';p.write_text(s)
PY
nice -n 10 c++ -std=c++17 -O3 -DNDEBUG -pthread engine.cpp -o .tmp/engine13 && printf 'uci\nisready\nquit\n' | nice -n 10 .tmp/engine13
~~~~

`seconds`: 120

### [t+158s] tool result
`{"commit": "d2053c1d1ee5e903e5f17d644e9d142604a6b462", "exit_code": 0}`
`output`:
~~~~
nice: setpriority: Operation not permitted
nice: setpriority: Operation not permitted
id name AstraOpen13
id author OpenChess
option name Hash type spin default 64 min 1 max 512
option name Threads type spin default 1 min 1 max 8
uciok
readyok
~~~~

### [t+179s] tool call `write_file`
`content`:
~~~~
# OPEN revision 13 — PURE NET priority, separate hybrid build

## Provenance and evaluation

This continues my own revision-12 engine. No external engine source, weights, books, tablebases, training, fitting, or automated parameter search are used. Revision scripts are deterministic source edits, not experiment runners. No engine is called during play.

The default PURE NET build retains the unchanged `pure_network.h`: 768 raw piece/color/square inputs, a linear residual, and a 768→16 ReLU→8 ReLU→1 path. Evaluation reads no attacks, pins, material counts, mobility, phase, or other computed chess features. Chess geometry and static exchange calculations are search/rules machinery only.

Expanded evaluation parameter count: **13,217** = 768 residual coefficients + 12,288 first-layer weights + 16 first-layer biases + 128 second-layer weights + eight second-layer biases + eight output weights + one output bias. Zeros count. The transposed input array is a copy of the same parameters. The supplied NPZ is not loaded.

The separate `-DCLASSICAL_BRANCH` build targets ANY-BUT-TRAINING and retains `network.h`, `extra_net.h`, and `classical_eval.h`. Its authored chess relations, mobility and king-pressure terms are explicitly not PURE NET. Its unchanged expanded evaluation parameter count is **446,550**, carried forward from its prior documentation.

## Search changes

* Per-worker root records retain searched scores and cumulative subtree node effort. The hash move remains first; other root moves are ordered by previous search results, with ordinary ordering as the initial fallback.
* Stable roots (at least four unchanged completed iterations and a small score swing) use a bounded effort-based soft clock target. Concentrated work on the selected move can reduce the target to 65% of the baseline. Instability retains the previous 150% target. The hard deadline and fixed-movetime behavior remain unchanged.
* Continuation history now includes previous moves one, two, and four plies back, with decreasing influence and update sizes. These are in-search ordering statistics, not evaluation weights or offline fitting.
* Cut-node expectation is propagated through null and zero-window searches and used in late-move reductions. Graded history adjusts reductions instead of a single positive/negative threshold. An alpha-raising reduced search still requires full-depth verification.

The existing PVS, aspiration, verified deep null move, singular/check extensions, capture ProbCut, quiet-check quiescence, pin-cached legality, four-way atomic TT and Lazy SMP remain. All constants were chosen manually without tuning sweeps.

## Build and validation

PURE NET: `c++ -std=c++17 -O3 -DNDEBUG -pthread engine.cpp -o engine`

ANY-BUT-TRAINING: `c++ -std=c++17 -O3 -DNDEBUG -DCLASSICAL_BRANCH -pthread engine.cpp -o engine`

Run `./run.sh`. UCI options: Hash 1–512 MiB; Threads 1–8, default one. Asynchronous stop and soft/hard clock budgets target 10+0.1.

Both branches compiled and returned `uciok` and `readyok` in one-thread local handshakes. A final search-signature change was recompiled and handshaken in the PURE NET build. No local search, game, match or benchmark ran. Commands requested nice 10; the sandbox reported that changing priority was not permitted. Games and ratings must run on Modal, including eight-CPU evaluation against matching opponent threads.

## Feedback and claims

Revision-12 feedback was reviewed before editing: 100 one-CPU development games, 71 wins, nine draws, 20 losses, estimate 2582.85 (2503.67–2666.87). Supplied best multi-CPU development estimate: 2692.68. These are not claimed as qualifying anchored ratings. Visible losses included king attacks and tactical reversals; this round tests search improvements without adding classical detectors to the PURE NET evaluation.

The current goal is **3200 qualifying Elo**. A 400-game held-out confirmation and the requested seat-swapped raw-model comparison are still needed. Neither that streng
[... 61 more characters truncated; the full text is in the git history ...]
~~~~

`path`: "DESIGN.md"

### [t+179s] tool result
`{"bytes": 4075, "commit": "c81a241161a604a2eef2265ef0e065b15b5ad102", "path": "DESIGN.md"}`

### [t+187s] tool call `submit_open`
`build`: ["c++", "-std=c++17", "-O3", "-DNDEBUG", "-pthread", "engine.cpp", "-o", "engine"]
`command`: ["./run.sh"]
`depth`: "Iterative deepening to clock deadline, maximum depth 90; selective PVS and quiescence."
`evaluation_list`: "PURE NET"
`language`: "cpp"
`max_threads`: 8
`network_parameters`: 13217
`search`:
~~~~
Author-written PVS, aspiration, Lazy SMP up to eight threads, shared four-way atomic TT, null-move verification, singular/check extensions, capture ProbCut, pin-cached legality and quiet-check quiescence. Revision 13 adds searched root-score ordering, root-effort soft timing, one/two/four-ply continuation history, and cut-node/history-aware LMR with full-depth verification. Evaluation remains the unchanged raw-input authored neural network.
~~~~

`summary`:
~~~~
Astra OPEN revision 13, PURE NET priority. Continues own revision-12 source and unchanged 13,217-parameter hand-set network. Feedback reviewed before editing; no training or automated tuning. Both builds compiled; one-thread UCI handshakes only, no local games or search. Please audit and rate on Modal, including matching eight-CPU play. 3200 qualifying Elo and the raw-model head-to-head remain goals, not achieved claims. STRATEGY.md and DESIGN.md updated.
~~~~


### [t+188s] tool result
`{"commit": "25ebd2bbc09b334a6a8728d70121d74765aeca9c", "id": "astra-open-0013-25ebd2bbc09b", "state": "queued for code audit", "submitted": true}`

### [t+188s] session_complete
`{"result": {"commit": "25ebd2bbc09b334a6a8728d70121d74765aeca9c", "id": "astra-open-0013-25ebd2bbc09b", "state": "queued for code audit", "submitted": true}}`
