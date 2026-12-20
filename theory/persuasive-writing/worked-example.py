#!/usr/bin/env python3
"""Recompute every number in "An Adversarial Workflow for Persuasive Writing".

Usage: python3 worked-example.py [--help]

Takes no input and writes no files. The simulations are seeded, so the output is the same on
every run. Each block names the section, table or figure of the paper it backs.
"""

import itertools
import random
import sys
from math import comb, log2


def expected_length(n0: int, alpha: float, g: int = 1) -> float:
    """Proposition 3: expected paragraphs when each consultation adds g parts with probability alpha."""
    if alpha * g >= 1:
        return float("inf")
    return (n0 + g * alpha) / (1 - g * alpha)


def simulate_length(n0: int, alpha: float, g: int, runs: int, rng: random.Random) -> float:
    """Play the writing loop: consult, maybe add g parts, write one part, until nothing is left."""
    total = 0
    for _ in range(runs):
        remaining, written = n0, 0
        while True:
            if rng.random() < alpha:  # a consultation that ends in an accepted question
                remaining += g
            if remaining == 0:
                break
            remaining -= 1
            written += 1
        total += written
    return total / runs


def p_accepted_at_least(n0: int, alpha: float, x_max: int) -> float:
    """P(X >= x_max), X = accepted questions = successes before failure number n0 + 1 (g = 1)."""
    below = sum(comb(x + n0, x) * alpha**x * (1 - alpha) ** (n0 + 1) for x in range(x_max))
    return 1 - below


def surprisal(p: float) -> float:
    """Section 4.4: how unexpected, in bits, a question of probability p is to the reader."""
    return -log2(p)


def perplexity(probs: tuple[float, ...]) -> float:
    """Section 4.4: 2 to the mean surprisal of the questions an article's segments answer."""
    return 2 ** (sum(surprisal(p) for p in probs) / len(probs))


def cumulative_resistance(order: tuple[float, ...]) -> float:
    """Sum over paragraphs of the weight of the doubts still held while that paragraph is read."""
    held, total = sum(order), 0.0
    for weight in order:
        total += held
        held -= weight
    return total


def main() -> None:
    if len(sys.argv) > 1:
        print(__doc__.strip())
        raise SystemExit(0 if sys.argv[1] in ("-h", "--help") else 2)
    rng = random.Random(20261219)

    print("Section 7.2  Negotiation bound")
    n_s, n_r = 3, 3
    print(f"  at most N_s * 2 * N_r = {n_s} * 2 * {n_r} = {n_s * 2 * n_r} reader queries")
    for s in (0.3, 0.5, 0.7):
        print(f"  per-seed success {s:.1f}: agreement within {n_s} seeds = {1 - (1 - s) ** n_s:.3f}")

    print("\nSection 4.4  Surprisal and perplexity of the questions answered")
    print("  (the probabilities are made up)")
    for label, probs in (
        ("1/2, 1/2, 1/4", (1 / 2, 1 / 2, 1 / 4)),
        ("1/2, 1/2, 1/128", (1 / 2, 1 / 2, 1 / 128)),
    ):
        bits = [surprisal(p) for p in probs]
        shown = ", ".join(f"{b:.0f}" for b in bits)
        mean = sum(bits) / len(bits)
        print(f"  probabilities {label}: surprisals {shown} bits,")
        print(f"    mean {mean:.3f} bits, perplexity {perplexity(probs):.2f}")

    print("\nSection 5.5  Worked example accounting")
    n0, accepted = 5, 1
    print(f"  n0 = {n0}, accepted = {accepted}, paragraphs n = {n0 + accepted}, consultations = {n0 + accepted + 1}")

    print("\nSection 7.3, Table 6 and Figure 4  Expected length, n0 = 5")
    print("  alpha   g   formula   simulated(200k runs)   P(X >= 20)")
    for alpha, g in ((0.2, 1), (0.4, 1), (0.6, 1), (0.8, 1), (0.3, 2), (0.4, 2)):
        formula = expected_length(5, alpha, g)
        sim = simulate_length(5, alpha, g, 200_000, rng)
        stop = f"{p_accepted_at_least(5, alpha, 20):.4f}" if g == 1 else "   -"
        print(f"  {alpha:.1f}     {g}   {formula:7.2f}   {sim:7.2f}                {stop}")
    print("  critical point: alpha * g = 1 (g = 1: alpha = 1; g = 2: alpha = 0.5)")
    for alpha in (0.5, 0.7, 0.9):
        print(f"  figure check g=1 alpha={alpha}: {expected_length(5, alpha):.2f}")
    for alpha in (0.1, 0.2, 0.45):
        print(f"  figure check g=2 alpha={alpha}: {expected_length(5, alpha, 2):.2f}")

    print("\nSection 7.3  Sizing the starting outline")
    for target, alpha in ((12, 0.4), (12, 0.6), (8, 0.2)):
        print(f"  target {target} paragraphs, alpha {alpha}: n0 = {target * (1 - alpha) - alpha:.1f}")

    print("\nSection 7.4  Order of answers, weights 5, 3, 2")
    for order in itertools.permutations((5, 3, 2)):
        print(f"  order {order}: cumulative resistance = {cumulative_resistance(order):.0f}")

    print("\nSection 7.7  Variety from a random starting truth")
    for m, runs in ((25, 10), (25, 25), (8, 10)):
        print(f"  m = {m}, {runs} runs: expected distinct starting truths = {m * (1 - (1 - 1 / m) ** runs):.2f}")


if __name__ == "__main__":
    main()
