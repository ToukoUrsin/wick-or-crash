"""Trade-off curves on a split: for each rule family and setting, shake-out rate,
average extra loss in crashes vs the plain stop, and average result vs the plain stop."""
import json, sys, numpy as np, pandas as pd
from pathlib import Path
D = Path("data/model"); SPLIT = sys.argv[1] if len(sys.argv) > 1 else "test"
M = json.load(open(D / "model.json"))
rows = pd.read_parquet(D / "rows.parquet"); eps = pd.read_parquet(D / "episodes.parquet")
rows = rows.merge(eps[["eid", "t_touch"]], on="eid")
lo, hi = (1767225600, 9e12) if SPLIT == "test" else (1735689600, 1767225600)
rows = rows[(rows.t_touch >= lo) & (rows.t_touch < hi)].sort_values(["eid", "k"])
X = rows[M["feats"]].to_numpy()
z = np.clip((X - np.array(M["mu"])) / np.array(M["sd"]), -M["clip"], M["clip"])
rows["score"] = np.maximum(z @ np.array(M["W1"]) + np.array(M["b1"]), 0) @ np.array(M["W2"]) + M["b2"]
e = eps[eps.eid.isin(rows.eid.unique())].set_index("eid")
C = {s: np.load(D / f"closes-{s}.npy") for s in e.sym.unique()}
pos = {}
for s in e.sym.unique():
    for i, eid in enumerate(eps[eps.sym == s].eid.tolist()): pos[eid] = (s, i)
cH = e.cH.to_numpy(); plain = e.c1.to_numpy()
fk = rows[rows.floor_hit].groupby("eid").k.min().reindex(e.index)
crash = fk.notna().to_numpy()
def res(fire):
    ks = rows[fire].groupby("eid").k.min().reindex(e.index)
    px = np.array([C[pos[i][0]][pos[i][1], 360 + 720] if np.isnan(k) else C[pos[i][0]][pos[i][1], 360 + int(k) + 1] for i, k in ks.items()])
    sold = ks.notna().to_numpy()
    d = (np.log(px) - np.log(plain)) * 1e4
    return dict(exits=float(sold.mean()), shakeouts=float((sold & (cH > px)).mean()),
                crash_bps=float(d[crash].mean()), wick_bps=float(d[~crash].mean()), mean_bps=float(d.mean()),
                cvar5=float(np.sort(d)[: max(1, len(d) // 20)].mean()))
out = {"n": int(len(e)), "crashes": int(crash.sum())}
out["plain"] = res(rows.k >= 0)
out["floor_only"] = res(rows.floor_hit)
out["ai"] = {float(t): res(rows.floor_hit | (rows.score > t)) for t in np.round(np.arange(-2, 2.01, 0.25), 2)}
out["deeper_stop"] = {float(d): res(rows.floor_hit | (rows.f0 <= -d)) for d in [0, 0.0025, 0.005, 0.0075, 0.01, 0.0125, 0.015, 0.0175]}
out["confirm"] = {int(T): res(rows.floor_hit | (rows.k >= T)) for T in [1, 6, 12, 36, 60, 120, 240, 480]}
out["vol_at_touch"] = {float(v): res(rows.floor_hit | ((rows.k == 0) & (rows.f9 > v))) for v in np.percentile(rows.f9[rows.k == 0], [10, 30, 50, 70, 90])}
json.dump(out, open(D / f"curves-{SPLIT}.json", "w"), indent=1)
def show(name, dct):
    for k, v in dct.items(): print(f"{name:12s} {k:>8}  exits {v['exits']:.2f} shake {v['shakeouts']:.2f} crash {v['crash_bps']:7.1f} wick {v['wick_bps']:6.1f} mean {v['mean_bps']:6.1f} cvar5 {v['cvar5']:7.1f}")
print(out["n"], "episodes", out["crashes"], "crashes")
show("plain", {"-": out["plain"]}); show("floor_only", {"-": out["floor_only"]})
for f in ["ai", "deeper_stop", "confirm", "vol_at_touch"]: show(f, out[f])
