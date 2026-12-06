"""Recompute the numbers in the Shannon Ghostwriter design specification.

Prints every number used in the worked example (Section 9.2, Tables 7 and 8, Figure 4) and the
small numeric examples in Sections 2, 4, 5 and 9 of shannon-ghostwriter-design-spec.pdf, so they
can be compared with the document. The utility and disjointedness scores are invented for the
example; this script only does the arithmetic on them. It takes no input and writes no files.

Usage:
  python3 worked-example.py          Print the numbers
  python3 worked-example.py --help   Show this help
"""
import itertools
import math
import statistics
import sys

if len(sys.argv) > 1:
    print(__doc__)
    sys.exit(0 if sys.argv[1] in ('-h', '--help') else 2)


def section(title):
    print('\n== ' + title)


# ---------------------------------------------------------------- small examples
section('Utility example (Section 2.2)')
print('goal units 3, attention cost 1 -> u =', 3 - 1, '; filler: 0 - 1 =', 0 - 1)

section('Disjointedness example (Section 4.4)')
print('L(b|c)=40, L(b|c,a)=12 -> D = %.2f, anticipated share = %.2f' % (12 / 40, 1 - 12 / 40))

section('Windowed signal example (Section 4.5)')
print('u = [2,-1,1], w=3 -> V = %.2f' % (sum([2, -1, 1]) / 3))

section('Plan evenness example (Section 5.1)')
lengths = [300, 500, 400]
for name, weights in [('even', [6, 10, 8]), ('lumpy', [14, 6, 4])]:
    ls = [x / sum(lengths) for x in lengths]
    ws = [x / sum(weights) for x in weights]
    gaps = [abs(a - b) for a, b in zip(ws, ls)]
    print(name, 'length shares', ['%.3f' % x for x in ls], 'utility shares', ['%.3f' % x for x in ws],
          'largest gap %.3f' % max(gaps))

# ---------------------------------------------------------------- worked example
section('Worked example: the draft (Table 7)')
# Body paragraphs and their sentence utilities. Section 1 holds A..E, section 2 holds F and G.
U = {'A': [2, -1, 1], 'B': [3, 2, 2, 3, 1], 'C': [-1, 1], 'D': [1], 'E': [2, 2, -1],
     'F': [2, 1, 2], 'G': [-1, 2, 2]}
draft_order = ['A', 'B', 'C', 'D', 'E', 'F', 'G']


def signal(us):
    return sum(u for u in us if u > 0)


def noise(us):
    return sum(1 for u in us if u <= 0)


for p in draft_order:
    print(p, U[p], 'signal', signal(U[p]), 'noise sentences', noise(U[p]))
body_sentences = sum(len(U[p]) for p in draft_order)
print('body sentences', body_sentences, '; with title and two headings', body_sentences + 3,
      '; noise sentences', sum(noise(U[p]) for p in draft_order))

# Pairwise disjointedness D[a][b] = D(a -> b) for section 1. h1 and h2 are the headings.
D = {
    'h1': {'A': .3, 'B': .7, 'C': .4, 'D': .5, 'E': .8},
    'A': {'B': .7, 'C': .3, 'D': .5, 'E': .7, 'h2': .9},
    'B': {'A': .8, 'C': .8, 'D': .8, 'E': .3, 'h2': .7},
    'C': {'A': .5, 'B': .6, 'D': .2, 'E': .7, 'h2': .9},
    'D': {'A': .6, 'B': .4, 'C': .4, 'E': .6, 'h2': .8},
    'E': {'A': .9, 'B': .7, 'C': .9, 'D': .9, 'h2': .4},
}
TITLE, TITLE_TO_H1, H2_TO_F, F_TO_G = 1.0, .5, .3, .3


def section_cost(order):
    path = ['h1'] + list(order) + ['h2']
    return sum(D[a][b] for a, b in zip(path, path[1:]))


section('Step 1, reorder (Table 8)')
before = ['A', 'B', 'C', 'D', 'E']
costs = sorted((round(section_cost(o), 6), o) for o in itertools.permutations(before))
best_cost, best = costs[0]
print('orderings tried', len(costs))
print('draft order', before, 'links', [D[a][b] for a, b in zip(['h1'] + before, before + ['h2'])],
      'section cost %.1f' % section_cost(before))
print('best order ', list(best), 'links', [D[a][b] for a, b in zip(['h1'] + list(best), list(best) + ['h2'])],
      'section cost %.1f' % best_cost)
print('second best %.1f %s ; number of orderings tied for best: %d'
      % (costs[1][0], list(costs[1][1]), sum(1 for c, _ in costs if c == best_cost)))
fixed = TITLE + TITLE_TO_H1 + H2_TO_F + F_TO_G
print('whole-work J before %.1f, after %.1f' % (fixed + section_cost(before), fixed + best_cost))

section('Step 2, prune')
order = list(best) + ['F', 'G']
pruned = {p: [u for u in U[p] if u > 0] for p in order}
removed = sum(len(U[p]) - len(pruned[p]) for p in order)
print('removed', removed, 'sentences; body sentences left', sum(len(v) for v in pruned.values()))

section('Thresholds')
signals_before = [signal(U[p]) for p in draft_order]
med = statistics.median(signal(pruned[p]) for p in order)
theta_lo, theta_hi = 0.5, 2.0
tau_lo, tau_hi = theta_lo * med, theta_hi * med
print('median signal', med, 'tau_lo', tau_lo, 'tau_hi', tau_hi)

section('Step 3, split')
us = pruned['B']
options = [(abs(sum(us[:j]) - sum(us[j:])), j, sum(us[:j]), sum(us[j:])) for j in range(1, len(us))]
for gap, j, left, right in options:
    print('boundary after sentence', j, ': left', left, 'right', right, 'gap', gap)
gap, j, left, right = min(options)
print('chosen boundary after sentence', j, '-> B1', us[:j], 'B2', us[j:])

section('Step 4, merge')
print('C signal', signal(pruned['C']), 'D signal', signal(pruned['D']), '(both below tau_lo)')
print('C candidates: previous A with link', D['A']['C'], '; next D with link', D['C']['D'], '-> merge with D')
merged = pruned['C'] + pruned['D']
print('merged CD', merged, 'signal', sum(merged))

section('Result (Figure 4)')
final = [('A', pruned['A']), ('CD', merged), ('B1', us[:j]), ('B2', us[j:]), ('E', pruned['E']),
         ('F', pruned['F']), ('G', pruned['G'])]
signals_after = [sum(v) for _, v in final]


def cv(xs):
    return statistics.pstdev(xs) / statistics.mean(xs)


print('signals before', signals_before, 'mean %.2f sd %.2f CV %.2f'
      % (statistics.mean(signals_before), statistics.pstdev(signals_before), cv(signals_before)))
print('signals after ', signals_after, 'mean %.2f sd %.2f CV %.2f'
      % (statistics.mean(signals_after), statistics.pstdev(signals_after), cv(signals_after)))
print('out of band before', sum(1 for s in signals_before if s < tau_lo or s > tau_hi),
      'after', sum(1 for s in signals_after if s < tau_lo or s > tau_hi))

section('Sentence windows (Section 9.2)')
seq_before = [u for p in draft_order for u in U[p]]
seq_after = [u for _, v in final for u in v]


def windows(seq, w):
    return [sum(seq[t - w:t]) / w for t in range(w, len(seq) + 1)]


def cumulative(seq):
    out, total = [], 0
    for u in seq:
        total += u
        out.append(total)
    return out


for name, seq in [('before', seq_before), ('after', seq_after)]:
    v = windows(seq, 3)
    cum = cumulative(seq)
    drops = sum(1 for a, b in zip(cum, cum[1:]) if b <= a)
    print(name, seq)
    print('  total %d, V(t,3) min %.2f max %.2f, sentences where cumulative utility does not rise: %d'
          % (sum(seq), min(v), max(v), drops + (1 if seq[0] <= 0 else 0)))

# ---------------------------------------------------------------- feasibility estimate
section('Scoring requests and ordering search (Section 9.3)')
paragraphs, sections, per = 30, 6, 5
sentences = 90
print('pairs within sections:', sections, 'x', per * (per + 1), '=', sections * per * (per + 1))
print('pairs for the whole work:', paragraphs * (paragraphs - 1))
print('orderings per section of 5:', math.factorial(5), '; of 8:', math.factorial(8),
      '; Held-Karp steps for 8: 8^2 * 2^8 =', 64 * 256)
print('orderings of 30 paragraphs: %.2e' % math.factorial(30))
k_max = 5
per_pass = sentences + sections * per * (per + 1)
print('requests per pass:', sentences, '+', sections * per * (per + 1), '=', per_pass,
      '; over', k_max, 'passes:', k_max * per_pass)
