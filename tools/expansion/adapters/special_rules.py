import json
"""Host postconditions for the special-interface batch."""
from itertools import accumulate
from local.harness.random_contract import fits

def reduced(head,out):
    # A removed gap must sum to zero. At each step, the earliest
    # feasible match dominates every later match with the same prefix.
    p=list(accumulate(head,initial=0))
    i=0
    total=0
    seen={0}
    for x in out:
        if type(x)!=int:return False
        while i<len(head) and (p[i]!=total or head[i]!=x):i+=1
        if i==len(head):return False
        i+=1
        total+=x
        if total in seen:return False
        seen.add(total)
    return p[-1]==total

def valid(q,c,out):
    a=c['args']
    if q==1171:return isinstance(out,list) and reduced(a['head'],out)
    if q==470:
        return (isinstance(out,list) and len(out)==a['n']
                and all(type(x)==int and 1<=x<=10 for x in out)
                and (not c.get('distribution') or fits(out,dict.fromkeys(range(1,11),1))))
    if q==385:
        if not isinstance(out,str):return False
        try:return json.loads(out)==c['expected']
        except (ValueError,TypeError):return False
    if q==449:
        if not isinstance(out,str):return False
        try:return json.loads(out)==c['expected']
        except (ValueError,TypeError):return False
    if q==1237:
        return (isinstance(out,list) and all(isinstance(row,list) and len(row)==2
                and all(type(v)==int for v in row) for row in out)
                and sorted(out)==sorted(c['expected']))
    raise ValueError(q)
