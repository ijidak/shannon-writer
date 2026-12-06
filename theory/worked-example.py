"""Recompute the numbers in "An Information-Theoretic Theory of Pleasantness in Art".

Prints every number in the worked example (Table 3, Figure 2) and the checks in
Sections 3, 4.3, 7.1 and 7.2 of information-theoretic-pleasantness.pdf, so they can be
compared with the paper. It takes no input and writes no files. The random sequences
are seeded, so the output is the same on every run.

Usage:
  python3 worked-example.py          Print the numbers
  python3 worked-example.py --help   Show this help
"""
import math, random, sys
if len(sys.argv) > 1:
    print(__doc__)
    sys.exit(0 if sys.argv[1] in ('-h', '--help') else 2)
from math import comb, log2
K=4; SYM='abcd'; T=128; W=16
def surprisals(x):
    # order-1 add-one predictor learned within the song; first event predicted uniformly
    cnt={}; s=[]
    for t,a in enumerate(x):
        if t==0: p=1/K
        else:
            c=cnt.setdefault(x[t-1],{})
            p=(c.get(a,0)+1)/(sum(c.values())+K)
            c[a]=c.get(a,0)+1
        s.append(-log2(p))
    return s
def windows(s,w):
    pre=[0]
    for v in s: pre.append(pre[-1]+v)
    return [(t,(pre[t]-pre[t-w])/w) for t in range(w,len(s)+1)]
def d(z,l,u): return max(l-z,0,z-u)
loop=[SYM[t%4] for t in range(T)]
rng=random.Random(2026)
dev=list(loop)
for bar in range(T//8):
    pos=bar*8+rng.randrange(8)
    dev[pos]=rng.choice([c for c in SYM if c!=loop[pos]])
noise=[rng.choice(SYM) for _ in range(T)]
out={}
for name,x in [('loop',loop),('dev',dev),('noise',noise)]:
    s=surprisals(x); win=windows(s,W)
    out[name]=(s,win)
    vals=[v for _,v in win]
    print(name,'total=%.3f mean=%.3f'%(sum(s),sum(s)/T),'N first=%.3f last=%.3f min=%.3f max=%.3f'%(vals[0],vals[-1],min(vals),max(vals)))
    for (l,u) in [(0.5,1.5),(0.4,1.4)]:
        pen=sum(d(v,l,u)**2 for v in vals)/len(vals)
        inb=sum(1 for v in vals if l<=v<=u)
        print('   band',(l,u),'penalty=%.4f in-band %d/%d'%(pen,inb,len(vals)))
    # coordinates every 4 events for plotting
# closed form for loop: first event 2 bits; contexts a,b,c,d visited n_c times
visits={c:0 for c in SYM}
for t in range(1,T): visits[loop[t-1]]+=1
cf=2+sum(log2(comb(n+K-1,K-1)) for n in visits.values())
print('loop closed form total=%.3f'%cf, visits)
# bound on per-event surprisal after n visits
for n in [0,1,3,7,15,31]:
    print(n,'s=%.4f bound=%.4f'%(log2((n+K)/(n+1)),(K-1)/((n+1)*math.log(2))))
# example: entropy vs surprisal
p=[0.9,0.05,0.05]; print('H=%.4f'%(-sum(q*log2(q) for q in p)),'s(rest)=%.4f'%(-log2(0.05)),'s(note)=%.4f'%(-log2(0.9)))
# two-song example T=64,w=8, band [1,3]
T2=64;w=8
for nm,r in [('steady',[2.0]*T2),('split',[0.0]*32+[4.0]*32)]:
    win=windows(r,w); pen=[d(v,1,3)**2 for _,v in win]
    print(nm,'mean rate=%.3f windows=%d sum=%.3f mean pen=%.4f'%(sum(r)/T2,len(win),sum(pen),sum(pen)/len(pen)), 'whole-song window pen=%.3f'%(d(sum(r)/T2,1,3)**2))
# walkthrough song (Section 3): four minutes at 120 beats per minute on a sixteenth-note grid
beats=4*120; ev=beats*4; print('beats',beats,'events',ev,'bits saved at 0.8 bits/event',round(0.8*ev))
# dev substitutions count
print('substitutions',sum(1 for a,b in zip(loop,dev) if a!=b))
print(''.join(dev[:32]))
