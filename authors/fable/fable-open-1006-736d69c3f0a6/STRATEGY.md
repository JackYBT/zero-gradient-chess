# STRATEGY (PURE NET entry)

PURE NET only. The evaluation is one hand-set network over the 768 raw piece-square inputs:
a sparse first hidden layer of clipped-linear units, a small second hidden layer (two groups of
four clipped-linear units, one group per king) and two linear heads (middlegame, endgame) plus a
direct linear piece-square term, blended by a material gate. Every weight is typed by hand or
comes from a formula I chose. Nothing is trained, fitted or tuned automatically.

Release metadata note (2026-11-30): this retained strategy belongs to `fable-open-1006`.
The author's historical heading below says “Round 1007”; it is retained as provenance, not the entry identifier.

Round 1007: reach units now also see a rook or queen standing on the square they reach (a threat
shows as a larger activation), units for own pawns on the colour of an own bishop, and larger piece
values in the direct linear term. Self-test at 8 threads: +70 =178 -52 against round 1005.
