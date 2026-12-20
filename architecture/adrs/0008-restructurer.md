# 0008. The Restructurer: ties, large sections, a zero median, and notes

Status: accepted (2026-12-07)

## Context

The Restructurer (`shannon_writer.core.restructurer`) is stage 2 of the edit loop: the four steps
of the specification's Algorithm 3 (Section 5.4, RS-1 to RS-6). The specification fixes what each
step does, but leaves a few things to the implementation, and in one corner case following it to
the letter would damage the work.

## Decision

1. **Ties are decided with a tolerance of 1e-9.** Costs and signals are sums of floats, and two
   sums that are equal on paper (0.3 + 0.3 and 0.4 + 0.2) can differ in the last bit. Every
   comparison the specification makes (a cheaper order, a tie between orders, the most balanced
   boundary, above or below a threshold, the lower of two links) treats values closer than
   `TOLERANCE` as equal. Scores are given to a few decimals, so no real difference is lost.

2. **Sections of at most `r_exact` paragraphs are solved exactly with Held-Karp.** A backward
   dynamic program gives the cheapest way to finish from every partial order; walking forward and
   always taking the lowest-numbered paragraph that still reaches the lowest cost gives the
   order the tie rule asks for (the earlier paragraph of the current order in the earlier
   position). Because the current order is the smallest position by position, a tie always keeps
   it, which agrees with "adopt the new order only if it costs less". It takes time in proportion
   to `r * r * 2**r`: a few milliseconds for 8.

3. **Larger sections use a local search that cannot make things worse.** It starts from the
   current order (and, separately, from a greedy walk from the anchor), moves one paragraph at a
   time while that lowers the cost, and keeps the cheaper result. The order is adopted only if it
   costs less than the current one, so RS-1's "must not raise it" holds.

4. **A median signal of zero skips split and merge.** If at least half the body paragraphs carry
   no signal after pruning (possible only when their sentences are all repeats kept back under
   RS-2), both thresholds are zero. Algorithm 3 would then divide every paragraph of two or more
   signal sentences, because every part "reaches" zero. The thresholds mean nothing there, so the
   pass stops after step 2, as it does with fewer than three body paragraphs, and says so in its
   notes. This is a departure from the letter of Algorithm 3.

5. **What a pass declined to do is returned as notes.** `Restructurer.reshuffle` returns only the
   structure and the operations. `reshuffle_in_detail` (and `DefaultRestructurer
   .reshuffle_in_detail`) also returns one line per thing not done: a removal kept back under
   RS-2, a paragraph too short to divide, a split or merge the thresholds ruled out, the split
   and merge steps skipped, a paragraph removed because it was left empty. It also returns the
   thresholds. These are meant for `PassRecord.notes`.

6. **"Precedes" is judged after step 1 and before any removal.** A repeat is removed if the
   sentence it repeats comes before it in the reordered structure, even if that sentence is also
   noise and is removed in the same pass: what it repeats was itself worth nothing to the reader.

7. **`known` sentences are always removed** (ADR 0002): reordering cannot change what the reader
   knew before reading.

8. **Operations carry their scores.** A move carries the section and its cost before and after;
   a remove carries the sentence's utility; a split carries the paragraph's signal, the two parts'
   signals and both thresholds; a merge carries the two signals, the joined signal, the link
   between the two paragraphs and both thresholds. Moves that would leave a paragraph where it is
   are not recorded. Replaying the operations in order on the input gives the output.

9. **A reorder margin** (added by ADR 0019). A section takes a new order only if its cost falls
   by more than `eps_r` (default 0.3), not merely by more than the tolerance of point 1. With
   `eps_r = 0` the rule is the specification's. A reorder the margin holds back is not an
   operation; the notes say so, with the order and the cost it would have reached. This departs
   from the letter of RS-1 for small sections; ADR 0019 records why.

10. **A paragraph fixed in last place** (added by ADR 0023). A structure may mark its last
    paragraph as fixed. Step 1 then orders the other paragraphs of its section before it and
    counts the link into it; steps 3 and 4 never divide it or join it to a neighbour; step 2
    treats it like any other paragraph. With no paragraph fixed, nothing differs.

## Consequences

- The worked example of Section 9.2 is reproduced exactly (`tests/test_core_restructurer.py`).
- The Controller should copy `ReshuffleResult.notes` into the pass record.
- A user who raises `r_exact` above about 15 will find step 1 slow; the default of 8 is instant.
