#!/usr/bin/env python3
"""Recompute every number in "The Persuasive Writing Flow" design specification.

Usage:
    python3 worked-example.py
    python3 worked-example.py --help

Takes no input and writes no files. Each block names the section of the specification it backs.
The figures are counts and model estimates, not measurements of a real run.
"""

import sys


def outline_size(n_star, alpha_hat, n_min, m):
    """Equation 1: how many proof steps to select first for a requested length."""
    return min(m, max(n_min, round(n_star * (1 - alpha_hat) - alpha_hat)))


def expected_length(n0, alpha):
    """Equation 4: expected body segments when a consultation is accepted with chance alpha."""
    return (n0 + alpha) / (1 - alpha)


def reader_requests(r, n, verdicts=2):
    """Equation 3: negotiation requests, one consultation per segment plus one, and verdicts."""
    return r + (n + 1) + verdicts


def writer_requests(r, n, strengthens=0):
    """Equation 3: one per negotiation request, a ruling and a segment per segment, three more."""
    return r + 2 * n + 3 + strengthens


def main():
    if len(sys.argv) > 1:
        print(__doc__.strip())
        return 0

    print("Section 2.3  Sizing the starting outline (defaults)")
    raw = 8 * (1 - 0.4) - 0.4
    n0 = outline_size(8, 0.4, 3, 25)
    print(f"  n* = 8, alpha-hat = 0.4: {raw:.1f} -> n0 = {n0}")
    print(f"  expected length from n0 = {n0}: {expected_length(n0, 0.4):.2f} segments")

    print("\nSection 7  Bounds at the defaults")
    n_s, n_r, g, x_max = 3, 3, 1, 20
    print(f"  negotiation: at most 2 * {n_s} * {n_r} = {2 * n_s * n_r} Reader requests")
    for start in (4, 5):
        most = start + g * x_max
        print(f"  unattended run, n0 = {start}: at most {most} segments, {most + 1} consultations")

        reader_most = 2 * n_s * n_r + (5 + g * x_max + 1) + (2 + 1)
    print(f"  unattended run, n0 = 5: at most {reader_most} Reader requests, {reader_most + 1} with the final verdict")

    print("\nSection 9.2  Worked example")
    r, n0, x = 3, 5, 1
    n = n0 + x
    exact_writer = 1 + 1 + 1 + 1 + 1 + 6 + 6 + 1 + 1
    print(f"  n = n0 + x = {n}; consultations = {n + 1}")
    print(f"  Reader requests: {reader_requests(r, n)}")
    print(f"  Writer requests, counted: {exact_writer}; by formula: {writer_requests(r, n, 1)}")
    print(f"  total: {reader_requests(r, n) + exact_writer}")

    print("\nSection 9.3  Expected requests, n0 = 5, r = 3")
    for alpha in (0.2, 0.4, 0.6):
        n = expected_length(5, alpha)
        total = reader_requests(3, n) + writer_requests(3, n)
        print(f"  alpha = {alpha}: E[n] = {n:.1f} segments, about {total:.1f} requests")
    words = 100 * 9 * 10 // 2
    print(f"  words carried by consultations, n = 9, 100 words each: {words}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
