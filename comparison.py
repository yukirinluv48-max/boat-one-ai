"""Retrospective model comparison; no live race recommendations."""
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
import itertools
KEYS=np.array(list(itertools.permutations(range(6),3)))
def relative(x):
    # only pre-race fields, no outcome-derived features
    a=x[:,1:15]
    count=np.isfinite(a).sum(axis=0)
    mean=np.nansum(a,axis=0)/np.maximum(count,1)
    centered=a-mean
    scale=np.sqrt(np.nansum(centered**2,axis=0)/np.maximum(count,1))
    z=centered/np.maximum(scale,1e-8)
    left=np.vstack([np.full((1,a.shape[1]),np.nan),a[:-1]])
    right=np.vstack([a[1:],np.full((1,a.shape[1]),np.nan)])
    return np.concatenate([x,z,a-left,a-right],axis=1)
def distribution(w):
    w=np.maximum(w,1e-8); w=w/w.sum(); a,b,c=KEYS.T
    p=w[a]*w[b]/np.maximum(1-w[a],1e-12)*w[c]/np.maximum(1-w[a]-w[b],1e-12)
    return p/p.sum()
def compare(train,test):
    # fixed holdout: no selection or tuning on test data
    y=np.concatenate([[int(i==r['order'][0]) for i in range(6)] for r in train])
    base=np.concatenate([r['x'] for r in train]); rel=np.concatenate([relative(r['x']) for r in train])
    models=[('従来モデル',HistGradientBoostingClassifier(max_iter=80,max_leaf_nodes=15,l2_regularization=2,random_state=42),base,False),('相対・隣接モデル',HistGradientBoostingClassifier(max_iter=80,max_leaf_nodes=15,l2_regularization=2,random_state=42),rel,True),('相対ロジスティック',make_pipeline(SimpleImputer(strategy='constant',fill_value=0),StandardScaler(),LogisticRegression(max_iter=500)),rel,True)]
    for _,m,x,_ in models: m.fit(x,y)
    values=[[] for _ in range(4)]
    for r in test:
        x=relative(r['x']); target=int(np.where((KEYS==r['order'][:3]).all(axis=1))[0][0]); ps=[distribution(m.predict_proba(x if use else r['x'])[:,1]) for _,m,_,use in models]; ps.append(np.mean(ps,axis=0))
        for v,p in zip(values,ps):
            assert np.isclose(p.sum(),1) and np.isfinite(p).all()
            v.append(-np.log(max(p[target],1e-15)))
    return [{'name':name,'logloss':float(np.mean(v)),'count':len(v)} for name,v in zip([m[0] for m in models]+['均等重み統合'],values)]
