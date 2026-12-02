"""Pack every 2026 hold-out touch for the web app: the bars the Desk needs, the
chart context, and what each rule did (scored with the integer twin)."""
import json, sys, numpy as np, pandas as pd
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from wick.twin import IntModel, features
from wick.replay import DROPS

D = Path("data/model"); OUT = Path("app/data"); OUT.mkdir(parents=True, exist_ok=True)
m = IntModel(D / "model.json")
eps = pd.read_parquet(D / "episodes.parquet")
eps = eps[eps.t_touch >= 1767225600].reset_index(drop=True)
allE = pd.read_parquet(D / "episodes.parquet")
pos = {}
for s in allE.sym.unique():
    for i, eid in enumerate(allE[allE.sym == s].eid.tolist()): pos[eid] = (s, i)
ARR = {}
def A(n, s):
    if (n, s) not in ARR: ARR[(n, s)] = np.load(D / f"{n}-{s}.npy")
    return ARR[(n, s)]
PRE, H, W = 360, 720, 12
meta = []
pack = {"close": [], "low": [], "qv": [], "init": []}
for n, e in eps.iterrows():
    s, i = pos[e.eid]
    c, l, qv = A("closes", s)[i], A("lows", s)[i], A("qv", s)[i]
    evS, evF, eaS, eaF = (A(x, s)[i] for x in ["ev_s", "ev_f", "ea_s", "ea_f"])
    stop = e.stop; stop_i = round(stop * 1e8); floor_i = stop_i * 98 // 100
    ci = np.round(c * 1e8).astype(np.int64); li = np.round(l * 1e8).astype(np.int64)
    # integer replay exactly like Desk.push + WickOrCrash.react
    S = [int(round(evS[PRE - 1])), int(round(evF[PRE - 1])), int(round(eaS[PRE - 1] * 1e8)), int(round(eaF[PRE - 1] * 1e8))]
    def td(a, b): q = abs(a) // abs(b); return q if (a >= 0) == (b > 0) else -q
    ai_k = None; ai_why = None; scores = []; plain_k = None
    for k in range(0, H):
        p = PRE + k
        x = int(ci[p]); x1 = int(ci[p - 1]); q = int(round(qv[p]))
        ar = td((x - x1) * 10**8, x1) if x > x1 else td((x1 - x) * 10**8, x1)
        S[0] += td(q - S[0], 360); S[1] += td(q - S[1], 12); S[2] += td(ar - S[2], 360); S[3] += td(ar - S[3], 12)
        if x <= stop_i and ai_k is None:
            if plain_k is None: plain_k = k
            if x <= floor_i:
                ai_k, ai_why = k, "floor"; break
            f = features(x, stop_i, x1, int(ci[p - 6]), int(ci[p - 12]), int(min(li[p - 11:p + 1])), q, S[0], S[1], S[2], S[3], k - plain_k)
            sc = m.score(f); scores.append([k, sc])
            if sc > m.TH:
                ai_k, ai_why = k, "model"; break
    fill = lambda k: float(c[PRE + H]) if k is None else float(c[PRE + k + 1])
    plain_px, ai_px, end_px = fill(plain_k), fill(ai_k), float(c[PRE + H])
    crash = bool((c[PRE:PRE + H] <= stop * 0.98).any())
    meta.append(dict(id=n, sym=s, t=int(e.t_touch), stop=float(stop), floor=float(stop * 0.98), hi=float(stop / (1 - DROPS[s])),
                     crash=crash, plain_k=plain_k, ai_k=ai_k, ai_why=ai_why, plain_px=plain_px, ai_px=ai_px, end_px=end_px,
                     ai_vs_plain_bps=float(np.log(ai_px / plain_px) * 1e4), plain_shakeout=bool(end_px > plain_px),
                     ai_shakeout=bool(ai_k is not None and end_px > ai_px), scores=scores[:400]))
    pack["close"].append(c[PRE - W:PRE + H + 1]); pack["low"].append(l[PRE - W:PRE + H + 1]); pack["qv"].append(qv[PRE - W:PRE + H + 1])
    pack["init"].append([evS[PRE - 1], evF[PRE - 1], eaS[PRE - 1], eaF[PRE - 1]])
    pack.setdefault("ctx", []).append(c[0:PRE - W])  # chart context before the warm bars
np.savez_compressed(OUT / "gallery.npz", **{k: np.array(v, dtype=np.float64) for k, v in pack.items()})
json.dump(meta, open(OUT / "gallery.json", "w"))
df = pd.DataFrame(meta)
print(len(df), "touches;", "plain shakeouts", int(df.plain_shakeout.sum()), "ai shakeouts", int(df.ai_shakeout.sum()), "crashes", int(df.crash.sum()),
      "mean ai vs plain bps", round(df.ai_vs_plain_bps.mean(), 2))
