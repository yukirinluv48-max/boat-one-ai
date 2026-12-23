import math
from collections import defaultdict

def assess(history):
    bins=defaultdict(list); months=defaultdict(list)
    for r in history:
        p=float(r['pick_probability']); hit=int(r['pick']==r['result'])
        bins[min(9,max(0,int(p*10)))].append((p,hit))
        months[r['close_at'][:7]].append(r)
    n=len(history)
    calibration=[dict(range=f'{k*10}–{(k+1)*10}%',count=len(v),predicted=sum(p for p,h in v)/len(v),observed=sum(h for p,h in v)/len(v)) for k,v in sorted(bins.items())]
    return dict(count=n,calibration=calibration,ece=sum(b['count']*abs(b['predicted']-b['observed']) for b in calibration)/n if n else None,brier=sum((p-h)**2 for v in bins.values() for p,h in v)/n if n else None,odds_count=sum(r['pick_odds'] is not None for r in history),monthly=[dict(month=m,count=len(v),spent=sum(r['bet'] for r in v),paid=sum(r['payback'] for r in v)) for m,v in sorted(months.items())])
