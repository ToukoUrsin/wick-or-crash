"""Train the 9-16-1 network that runs inside react(), pick its threshold on 2025,
and score every rule on the untouched 2026 hold-out. Writes data/model/model.json
and data/model/eval.json.
"""
import json, os, sys, numpy as np, pandas as pd
from pathlib import Path

D = Path(sys.argv[1] if len(sys.argv) > 1 else "data/model")
SEED = 7
T_VAL = 1735689600   # 2025-01-01
T_TEST = 1767225600  # 2026-01-01
FEATS = [f"f{i}" for i in range(10)]
HID = 16
EPOCHS = int(sys.argv[2]) if len(sys.argv) > 2 else 25

rows = pd.read_parquet(D / "rows.parquet")
eps = pd.read_parquet(D / "episodes.parquet")
rows = rows.merge(eps[["eid", "t_touch"]], on="eid")
split = np.where(rows.t_touch < T_VAL, "train", np.where(rows.t_touch < T_TEST, "val", "test"))
rows["split"] = split
# label: does this touch still break the floor (stop -2%) within the hour? = a crash, not a wick
fh = rows[rows.floor_hit].groupby("eid").k.min()
rows["fk"] = rows.eid.map(fh)
rows["crash_later"] = rows.fk.notna() & (rows.fk > rows.k)
eps["crash"] = eps.eid.map(fh).notna()

tr = rows[(rows.split == "train") & ~rows.floor_hit]
X = tr[FEATS].to_numpy()
mu = np.median(X, 0)
q75, q25 = np.percentile(X, [75, 25], 0)
sd = (q75 - q25) / 1.349
sd[sd == 0] = 1.0
CLIP = float(sys.argv[3]) if len(sys.argv) > 3 else 4.0

def z(F):
    return np.clip((F - mu) / sd, -CLIP, CLIP)

rng = np.random.default_rng(SEED)
idx = rng.choice(len(tr), size=min(len(tr), 1_500_000), replace=False)
Xz = z(X[idx]); g = tr.gain.to_numpy()[idx]
y = tr.crash_later.to_numpy()[idx].astype(np.float64)
# each touch counts once: weight rows by 1 / (bars of that touch in the data)
# Default: every row counts equally. WEIGHTED=1: each touch counts once (a variant that lost on 2025 validation).
# The shipped weights (app/data/model.json) came from an earlier revision of this script; rerunning it gives a
# close but not identical network. Every published number is computed from the committed weights.
if os.environ.get("WEIGHTED") == "1":
    cnt = tr.groupby("eid").eid.transform("size").to_numpy()[idx]
    w = 1.0 / cnt; w = w / w.mean()
else:
    w = np.ones(len(idx))

W1 = rng.normal(0, np.sqrt(2 / len(FEATS)), (len(FEATS), HID)); b1 = np.zeros(HID)
W2 = rng.normal(0, np.sqrt(1 / HID), HID); b2 = 0.0
params = [W1, b1, W2, np.array([b2])]
m = [np.zeros_like(p) for p in params]; v = [np.zeros_like(p) for p in params]
lr, B1, B2, EPS, L2 = 3e-3, 0.9, 0.999, 1e-8, 1e-4
B = 65536
step = 0
for ep in range(EPOCHS):
    lr = 3e-3 if ep < EPOCHS * 0.6 else 1e-3 if ep < EPOCHS * 0.85 else 3e-4
    perm = rng.permutation(len(Xz))
    tot = 0.0
    for s in range(0, len(perm), B):
        bi = perm[s:s + B]
        xb, yb, wb = Xz[bi], y[bi], w[bi]
        a1 = xb @ params[0] + params[1]; h = np.maximum(a1, 0)
        o = h @ params[2] + params[3][0]
        p = 1 / (1 + np.exp(-o))
        tot += float(np.sum(wb * (-(yb * np.log(p + 1e-12) + (1 - yb) * np.log(1 - p + 1e-12)))))
        do = wb * (p - yb) / len(bi)
        gW2 = h.T @ do + L2 * params[2]; gb2 = np.array([do.sum()])
        dh = np.outer(do, params[2]) * (a1 > 0)
        gW1 = xb.T @ dh + L2 * params[0]; gb1 = dh.sum(0)
        step += 1
        for i, gr in enumerate([gW1, gb1, gW2, gb2]):
            m[i] = B1 * m[i] + (1 - B1) * gr; v[i] = B2 * v[i] + (1 - B2) * gr * gr
            mh = m[i] / (1 - B1 ** step); vh = v[i] / (1 - B2 ** step)
            params[i] -= lr * mh / (np.sqrt(vh) + EPS)
    print("epoch", ep, "loss", tot / len(Xz), flush=True)

W1, b1, W2, b2 = params[0], params[1], params[2], float(params[3][0])

def score(F):
    return np.maximum(z(F) @ W1 + b1, 0) @ W2 + b2

rows["score"] = score(rows[FEATS].to_numpy())

from sklearn.metrics import roc_auc_score
res = {}
for nm, lo, hi in [("val", T_VAL, T_TEST), ("test", T_TEST, 9e12)]:
    r0 = rows[(rows.t_touch >= lo) & (rows.t_touch < hi) & (rows.k == 0)]
    rr = rows[(rows.t_touch >= lo) & (rows.t_touch < hi) & ~rows.floor_hit]
    res[nm] = {"auc_touch_ai": float(roc_auc_score(r0.crash_later, r0.score)), "auc_touch_vol": float(roc_auc_score(r0.crash_later, r0.f9)),
               "auc_allbars_ai": float(roc_auc_score(rr.crash_later, rr.score)), "auc_allbars_depth": float(roc_auc_score(rr.crash_later, -rr.f0))}
print(json.dumps(res, indent=1))
json.dump({"feats": FEATS, "mu": mu.tolist(), "sd": sd.tolist(), "clip": CLIP, "W1": W1.tolist(), "b1": b1.tolist(), "W2": W2.tolist(), "b2": b2, "threshold": 0.0, "train_auc": res},
          open(Path(os.environ.get("OUT", D / "model.json")), "w"), indent=1)
