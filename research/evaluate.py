"""The numbers. Scores every 2025 (validation) and 2026 (hold-out) stop touch with the
exact integer math that runs on chain (twin of WickOrCrash.features + Model.score),
picks each rule's setting on 2025 only, and reports 2026. Writes numbers.json."""
import json, sys, subprocess, numpy as np, pandas as pd
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from wick.twin import IntModel, features

D = Path("data/model"); OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "numbers.json")
T_VAL, T_TEST = 1735689600, 1767225600
M6 = 10**6
rng = np.random.default_rng(11)
import os
m = IntModel(Path(os.environ.get("MODEL", D / "model.json")))

def tdiv(a, b):
    a = np.asarray(a, dtype=np.int64); b = np.asarray(b, dtype=np.int64)
    q = np.abs(a) // np.abs(b)
    return np.where((a >= 0) == (b > 0), q, -q)

eps = pd.read_parquet(D / "episodes.parquet")
rows = pd.read_parquet(D / "rows.parquet").merge(eps[["eid", "sym", "stop", "t_touch"]], on="eid")
rows = rows[rows.t_touch >= T_VAL].sort_values(["eid", "k"]).reset_index(drop=True)
pos = {}
for s in eps.sym.unique():
    for i, eid in enumerate(eps[eps.sym == s].eid.tolist()): pos[eid] = (s, i)
ARR = {}
def A(n, s):
    if (n, s) not in ARR: ARR[(n, s)] = np.load(D / f"{n}-{s}.npy")
    return ARR[(n, s)]
si = np.array([pos[e][1] for e in rows.eid]); P = 360 + rows.k.to_numpy()
I = {k: np.zeros(len(rows), dtype=np.int64) for k in ["close", "stop", "c1", "c6", "c12", "min12", "qv", "evS", "evF", "eaS", "eaF"]}
for s in rows.sym.unique():
    mk = (rows.sym == s).to_numpy(); i, p = si[mk], P[mk]
    c = A("closes", s); l = A("lows", s)
    r8 = lambda x: np.round(x * 1e8).astype(np.int64)
    I["close"][mk] = r8(c[i, p]); I["c1"][mk] = r8(c[i, p - 1]); I["c6"][mk] = r8(c[i, p - 6]); I["c12"][mk] = r8(c[i, p - 12])
    I["min12"][mk] = r8(np.min(np.stack([l[i, p - j] for j in range(12)]), 0))
    I["stop"][mk] = r8(rows.stop.to_numpy()[mk])
    I["qv"][mk] = np.round(A("qv", s)[i, p]).astype(np.int64)
    I["evS"][mk] = np.round(A("ev_s", s)[i, p]).astype(np.int64); I["evF"][mk] = np.round(A("ev_f", s)[i, p]).astype(np.int64)
    I["eaS"][mk] = r8(A("ea_s", s)[i, p]); I["eaF"][mk] = r8(A("ea_f", s)[i, p])
cl = I["close"]
safe = lambda x: np.where(x > 0, x, 1)
F = np.stack([
    tdiv((cl - I["stop"]) * M6, I["stop"]), tdiv((cl - I["c1"]) * M6, I["c1"]), tdiv((cl - I["c6"]) * M6, I["c6"]),
    tdiv((cl - I["c12"]) * M6, I["c12"]), tdiv((cl - I["min12"]) * M6, I["min12"]),
    np.where(I["evS"] > 0, tdiv(I["qv"] * M6, safe(I["evS"])), M6), np.where(I["evS"] > 0, tdiv(I["evF"] * M6, safe(I["evS"])), M6),
    np.where(I["eaS"] > 0, tdiv(I["eaF"] * M6, safe(I["eaS"])), M6), tdiv(rows.k.to_numpy() * M6, 12), I["eaS"]], 1)
z = np.clip(tdiv((F - np.array(m.MU)) * M6, np.array(m.SD)), -m.CLIP, m.CLIP)
h = tdiv(z @ np.array(m.W1, dtype=np.int64), M6) + np.array(m.B1)
s = tdiv(np.where(h > 0, h, 0) @ np.array(m.W2, dtype=np.int64), M6) + m.B2
rows["score_vec"] = s
# Exact on-chain path: integer EMAs carried bar by bar from the touch, as Desk.push() does.
from wick.replay import score_all
exact = {}
for eid in rows.eid.unique():
    sy, i = pos[eid]
    c, l, q = A("closes", sy)[i], A("lows", sy)[i], A("qv", sy)[i]
    init = [A("ev_s", sy)[i, 359], A("ev_f", sy)[i, 359], A("ea_s", sy)[i, 359], A("ea_f", sy)[i, 359]]
    st = float(eps.loc[eps.eid == eid, "stop"].iloc[0]) if False else None
    exact[eid] = (sy, i, c[348:], l[348:], q[348:], init)
stops = dict(zip(eps.eid, eps.stop))
ex_scores = {}
for eid, (sy, i, c, l, q, init) in exact.items():
    for k, v in score_all(c, l, q, init, stops[eid], m).items(): ex_scores[(eid, k)] = v
rows["score"] = [ex_scores.get((e, k), sv) for e, k, sv in zip(rows.eid, rows.k, rows.score_vec)]
print("exact on-chain scores for", len(ex_scores), "bars; rows using vector fallback:", int(sum((e, k) not in ex_scores for e, k in zip(rows.eid, rows.k))), flush=True)
rows["depth"] = F[:, 0]
rows["vol"] = F[:, 9]
# spot check against the scalar twin (exactly what the Solidity parity test checks)
for j in rng.choice(len(rows), 300, replace=False):
    f = features(*[int(I[k][j]) for k in ["close", "stop", "c1", "c6", "c12", "min12", "qv", "evS", "evF", "eaS", "eaF"]], int(rows.k[j]))
    assert f == [int(x) for x in F[j]] and m.score(f) == int(s[j]), j
floor_int = tdiv(I["stop"] * 98, 100)
rows["floor_hit_int"] = cl <= floor_int

def split(name):
    lo, hi = (T_VAL, T_TEST) if name == "val" else (T_TEST, 9e12)
    df = rows[(rows.t_touch >= lo) & (rows.t_touch < hi)]
    e = eps[eps.eid.isin(df.eid.unique())].set_index("eid")
    i = np.array([pos[x][1] for x in e.index]); sy = e.sym.to_numpy()
    cH = np.array([A("closes", a)[b, 360 + 720] for a, b in zip(sy, i)])
    fk = df[df.floor_hit_int].groupby("eid").k.min().reindex(e.index)
    return dict(df=df, e=e, i=i, sy=sy, cH=cH, plain=e.c1.to_numpy(), crash=fk.notna().to_numpy(), fk=fk)

def run(S, fire):
    df = S["df"]
    ks = df[fire].groupby("eid").k.min().reindex(S["e"].index).to_numpy()
    px = np.array([S["cH"][n] if np.isnan(k) else A("closes", S["sy"][n])[S["i"][n], 360 + int(k) + 1] for n, k in enumerate(ks)])
    sold = ~np.isnan(ks)
    d = (np.log(px) - np.log(S["plain"])) * 1e4
    return dict(d=d, sold=sold, shake=sold & (S["cH"] > px), crash=S["crash"])

def stats(r):
    d = r["d"]
    return dict(exit_rate=float(r["sold"].mean()), shakeout_rate=float(r["shake"].mean()), shakeouts=int(r["shake"].sum()),
                crash_bps_vs_plain=float(d[r["crash"]].mean()), wick_bps_vs_plain=float(d[~r["crash"]].mean()),
                mean_bps_vs_plain=float(d.mean()), worst_bps_vs_plain=float(d.min()))

RULES = {
    "ai": (lambda df, t: df.floor_hit_int | (df.score > t), np.arange(-3_000_000, 3_000_001, 50_000)),
    "deeper_stop": (lambda df, t: df.floor_hit_int | (df.depth <= -t), np.arange(0, 20_001, 250)),
    "confirm": (lambda df, t: df.floor_hit_int | (df.k >= t), np.array([1, 2, 3, 6, 12, 24, 36, 60, 120, 240, 360, 480, 600])),
    "vol_at_touch": (lambda df, t: df.floor_hit_int | ((df.k == 0) & (df.vol > t)), np.percentile(rows.vol[rows.k == 0], np.arange(2, 100, 2)).astype(np.int64)),
}
V, T = split("val"), split("test")
plain_val = run(V, V["df"].k >= 0)
target = plain_val["shake"].mean() / 2
chosen = {}
for name, (fn, grid) in RULES.items():
    best = min(grid, key=lambda t: abs(run(V, fn(V["df"], t))["shake"].mean() - target))
    chosen[name] = int(best)
res = {"plain": run(T, T["df"].k >= 0), "floor_only": run(T, T["df"].floor_hit_int)}
for name, (fn, _) in RULES.items():
    res[name] = run(T, fn(T["df"], chosen[name]))
def boot(x, n=5000):
    b = [rng.choice(x, len(x)).mean() for _ in range(n)]
    return [float(np.percentile(b, 2.5)), float(np.percentile(b, 97.5))]
def boot_days(x, days, n=5000):
    """Bootstrap that resamples whole UTC days: stop hits on the same day (often several coins in one sell-off) move together."""
    u, inv = np.unique(days, return_inverse=True)
    s = np.bincount(inv, weights=x, minlength=len(u)); c = np.bincount(inv, minlength=len(u))
    b = [(lambda j: s[j].sum() / c[j].sum())(rng.integers(0, len(u), len(u))) for _ in range(n)]
    return [float(np.percentile(b, 2.5)), float(np.percentile(b, 97.5))]
ai, ds = res["ai"], res["deeper_stop"]
DAYS_T = (T["e"].t_touch.to_numpy() // 86400).astype(np.int64)
cr = T["crash"]
crash_diff = ai["d"][cr] - ds["d"][cr]
commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip() or None
out = {
    "what": "Stop-loss touches: first 5 s close at or under a stop set below the prior 60 min high by a per-coin distance (BTC 1.5%, ETH 2%, BNB 2.5%, SOL/XRP/DOGE 3%). Hard floor 2% under the stop. Horizon 60 min. Fills at the next 5 s close.",
    "source": "Binance spot 1 s klines, data.binance.vision, aggregated to 5 s bars; BTC ETH SOL BNB XRP DOGE vs USDT",
    "train": "2022-01..2024-12", "validation": "2025-01..2025-12", "holdout": "2026-01..2026-10",
    "holdout_touches": int(len(T["e"])), "holdout_crashes": int(cr.sum()), "holdout_wicks": int((~cr).sum()),
    "protocol": "Every rule's setting picked on 2025 so it sells into half as many shake-outs as the plain stop; scored once on 2026. Shake-out = sold, and the price 60 min after the touch was above the sale price. Crash = price broke the hard floor within 60 min.",
    "settings": {"ai_threshold_logit_x1e6": chosen["ai"], "deeper_stop_extra_drop_x1e6": chosen["deeper_stop"], "confirm_bars": chosen["confirm"], "vol_at_touch_x1e6": chosen["vol_at_touch"], "val_target_shakeout_rate": float(target)},
    "holdout": {k: stats(v) for k, v in res.items()},
    "ai_vs_deeper_stop": {"crash_bps_mean": float(crash_diff.mean()), "crash_bps_ci95": boot(crash_diff),
                          "crash_bps_ci95_by_day": boot_days(crash_diff, DAYS_T[cr]), "crash_days": int(len(np.unique(DAYS_T[cr]))),
                          "all_bps_mean": float((ai["d"] - ds["d"]).mean()), "all_bps_ci95": boot(ai["d"] - ds["d"]),
                          "shakeouts": [int(ai["shake"].sum()), int(ds["shake"].sum())]},
    "ai_mean_bps_vs_plain_ci95": boot(ai["d"]),
    "validation_at_setting": {k: stats(run(V, fn(V["df"], chosen[k]))) for k, (fn, _) in RULES.items()},
    "parity": "300 sampled rows: vectorised int64 == scalar twin; Solidity parity test checks 200 rows",
    "model": {"inputs": 10, "hidden": m.H, "params": 10 * m.H + m.H + m.H + 1, "threshold_x1e6": chosen["ai"]},
    "commit": commit,
}
nov = D / "numbers-november.json"
if nov.exists(): out["november"] = json.load(open(nov))
json.dump(out, open(OUT, "w"), indent=1)
print(json.dumps({k: out[k] for k in ["holdout_touches", "holdout_crashes", "settings", "holdout", "ai_vs_deeper_stop", "ai_mean_bps_vs_plain_ci95"]}, indent=1))
