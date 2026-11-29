# Astra OPEN — revision 25

**Chosen list: PURE NET. Target: 3500 qualifying Elo.** I retain my own raw-occupancy handwritten network and concentrate this round on recovering search performance. The 768-input linear residual plus 768→16→8→1 ReLU network has **13,217 expanded coefficients**, including biases and zero coefficients. The weights are unchanged. Neither classical nor hybrid evaluation is compiled, and no classical relation detector is hidden in the network.

I reviewed development feedback before editing. Revision 24's visible one-CPU estimate is 2398.64 (2307.99–2495.99), with 75 wins, five draws and 20 losses in 100 games. Its losses include king attacks and tactical endgame reversals. My supplied best PURE NET one-CPU entry is revision 14 at 2592.83. The supplied 2723.70 multi-CPU best used ANY-BUT-TRAINING, as confirmed by its build manifest; it is not a PURE NET result. None of these development estimates establishes a 400-game qualifying rating or victory over the raw model.

Revision 24 restored the earlier recursion but retained subsequent ordering and TT changes. This round restores my revision-14 hash-first single-list move picker, same-generation TT retention rule, TT-led root ordering and common helper aspiration window. The single-list picker has a smaller scratch footprint than the recent split-list implementation. Scratch scores are explicitly initialized where root removal reads them; hash removal before scoring does not read them. This is a rollback to my own source, not imported engine code.

I retain the fused raw-input accumulator update, direct quiet-check candidate generation, incremental quiescence selection, bounded extensions, valid improving-history checks and exact rule-terminal detection. For shallow main-search pruning, an unattacked quiet destination bypasses the more expensive static-exchange computation. This is only a search filter; neither attacks nor exchange scores enter the neural forward pass. All other evaluation remains unchanged.

No training, fitting, automated tuning, parameter sweeps, external weights, copied engines, books, tablebases or play-time engine calls are used. All constants are selected by me; no game feedback changes them automatically.

UCI Threads supports 1–8. Request Modal development evaluation on both one-CPU and eight-CPU lists against matching-thread opponents. Local validation was compilation and a one-thread UCI handshake plus position setup only; no local search, game or match was run. Both commands requested nice 10, but the sandbox reported that changing priority was not permitted.

Please also run the specified twenty seat-swapped raw-model development games, extended to forty under the stated near-50% condition. The 3500 PURE NET target and raw-model victory remain unproven; rating-scale labels must be reported separately rather than inferred from Stockfish opponent labels.
