"""Host-only validation for nonunique design outputs, including frequency checks."""
from collections import Counter
from itertools import permutations
import math
RANDOM={380,381,384,398,478,519,528,710}
CONTRACTS=RANDOM|{432}

def fits(samples,weights):
    # Pearson goodness-of-fit plus a serial check on nonoverlapping pairs.
    n=len(samples)
    if n<256 or len(weights)<2:return False
    total=sum(weights.values())
    actual=Counter(samples)
    if not set(actual)<=weights.keys():return False
    chi=0
    for k,w in weights.items():
        mean=n*w/total
        if mean<10:return False
        chi+=(actual[k]-mean)**2/mean
    if chi>max(36,5*(len(weights)-1)+20):return False
    pairs=len(samples)//2
    observed=sum(x==y for x,y in zip(samples[::2],samples[1::2]))
    same=sum((v/total)**2 for v in weights.values())
    if abs(observed-pairs*same)>6*math.sqrt(pairs*same*(1-same))+1:return False
    # Deterministic short cycles may have a plausible marginal histogram.
    for lag in (1,2,3,4,5,6,8,10,12,16):
        if samples[lag:]==samples[:-lag]:return False
    return True

class Contract:
    def __init__(self,q):
        self.q=q
    def accept(self,c,j,value,final):
        q=self.q
        op=c['ops'][j];args=c['args'][j]
        if j==0:
            self.a=args
            self.count=Counter()
            self.used=set()
            self.draws=[]
            self.points=[]
            self.weights={}
            self.stat=c.get('distribution',False)
            return value is None and not (final and self.stat)
        a=self.a
        if q in (380,381):
            if op=='insert':
                x=args[0];fresh=not self.count[x]
                if fresh or q==381:self.count[x]+=1
                if value is not fresh:return False
            elif op=='remove':
                x=args[0];exists=self.count[x]>0
                if exists:
                    self.count[x]-=1
                    if not self.count[x]:del self.count[x]
                if value is not exists:return False
            else:
                if not self.count[value]:return False
                if self.stat:self.weights=dict(self.count);self.draws.append(value)
        elif q==432:
            if op=='inc':self.count[args[0]]+=1
            elif op=='dec':
                self.count[args[0]]-=1
                if self.count[args[0]]==0:del self.count[args[0]]
            elif not self.count:return value==''
            else:
                limit=(max if op=='getMaxKey' else min)(self.count.values())
                return self.count[value]==limit
        elif q==384:
            if op=='reset':
                if value!=a[0]:return False
            else:
                if Counter(value)!=Counter(a[0]):return False
                if self.stat:
                    if not self.weights:self.weights={x:1 for x in permutations(a[0])}
                    self.draws.append(tuple(value))
        elif q==398:
            if not 0<=value<len(a[0]) or a[0][value]!=args[0]:return False
            if self.stat:
                self.weights={i:1 for i,x in enumerate(a[0]) if x==args[0]}
                self.draws.append(value)
        elif q==478:
            if len(value)!=2:return False
            radius,x,y=a
            dx,dy=value[0]-x,value[1]-y
            length=math.hypot(dx,dy)
            if length>radius+1e-6:return False
            if self.stat:
                fraction=(length/radius)**2
                angle=(math.atan2(dy,dx)+math.pi)/(2*math.pi)
                self.points.append((fraction,angle))
        elif q==519:
            if op=='reset':self.used.clear()
            else:
                if len(value)!=2 or not (0<=value[0]<a[0] and 0<=value[1]<a[1]):return False
                pos=value[0]*a[1]+value[1]
                if pos in self.used:return False
                if self.stat and not self.used:
                    self.weights={i:1 for i in range(a[0]*a[1])}
                    self.draws.append(pos)
                self.used.add(pos)
        elif q==528:
            if not 0<=value<len(a[0]):return False
            if self.stat:
                self.weights=dict(enumerate(a[0]));self.draws.append(value)
        elif q==710:
            if not 0<=value<a[0] or value in a[1]:return False
            if self.stat:
                self.weights={i:1 for i in range(a[0]) if i not in a[1]}
                self.draws.append(value)
        else:raise ValueError(q)
        if not final or not self.stat:return True
        if q==478:
            return (fits([min(4,int(x*5)) for x,y in self.points],dict.fromkeys(range(5),1))
                    and fits([int(y*8)%8 for x,y in self.points],dict.fromkeys(range(8),1))
                    and fits([(int(y*4)%4)+4*int(x>=.5) for x,y in self.points],dict.fromkeys(range(8),1)))
        return fits(self.draws,self.weights)
