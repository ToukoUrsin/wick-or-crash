import numpy as np, pandas as pd, time
from pathlib import Path
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from sklearn.metrics import roc_auc_score
t0=time.time()
D=Path("data/model")
rows=pd.read_parquet(D/"rows.parquet"); eps=pd.read_parquet(D/"episodes.parquet")
rows=rows.merge(eps[["eid","t_touch"]],on="eid")
fh=rows[rows.floor_hit].groupby("eid").k.min()
rows["crash"]=rows.eid.map(fh).notna()
print("loaded",time.time()-t0,flush=True)
T_VAL,T_TEST=1735689600,1767225600
r0=rows[rows.k==0]
tr=r0[r0.t_touch<T_VAL]; te=r0[r0.t_touch>=T_TEST]
print("crash rate train",tr.crash.mean(),"test",te.crash.mean(),len(tr),len(te),flush=True)
F9=[f"f{i}" for i in range(9)]; F11=[f"f{i}" for i in range(11)]
for name,cols in [("9",F9),("11",F11),("vol only",["f9"]),("since_hi only",["f10"])]:
    m=HistGradientBoostingClassifier(max_iter=200,learning_rate=0.05,max_leaf_nodes=15).fit(tr[cols],tr.crash)
    p=m.predict_proba(te[cols])[:,1]
    print("k=0 crash AUC",name,round(roc_auc_score(te.crash,p),3),flush=True)
# all zone bars: predict sign of gain
R=rows[~rows.floor_hit]
trR=R[R.t_touch<T_VAL].sample(800000,random_state=1); teR=R[R.t_touch>=T_TEST]
for name,cols in [("9",F9),("11",F11)]:
    m=HistGradientBoostingClassifier(max_iter=200,learning_rate=0.05,max_leaf_nodes=15).fit(trR[cols],trR.gain>0)
    p=m.predict_proba(teR[cols])[:,1]
    print("all bars gain>0 AUC",name,round(roc_auc_score(teR.gain>0,p),3),flush=True)
    q=pd.qcut(p,10,labels=False,duplicates="drop")
    print(teR.assign(q=q).groupby("q").gain.agg(["mean","size"]).assign(bps=lambda x: x["mean"]*1e4).round(5).to_string(),flush=True)
print("done",time.time()-t0)
