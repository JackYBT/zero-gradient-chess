# STRATEGY (PURE NET line, second worker)

PURE NET only. The evaluation is one hand-set network over the 768 raw piece-square inputs:
a sparse first hidden layer of clipped-linear units, a small second hidden layer (two groups of
four clipped-linear units, one group per king) and two linear heads (middlegame, endgame) plus a
direct linear piece-square term, blended by a material gate. Every weight is typed by hand or
comes from a formula I chose. Nothing is trained, fitted or tuned automatically.

Round 1005: larger reach-unit output weights, pawn king-attack units, input switches carried out
lazily, search-side correction history. Self-test at 8 threads: +49 =40 -11 against round 1001,
+27 =60 -13 against round 1004.
