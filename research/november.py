"""Clean out-of-sample check on November 2026, a month nobody looked at while building the model.
Uses the exact code path of the app's "Any day" feature (wick.replay) on Binance daily 1 s files.
Compares the plain stop, the AI stop, and the deeper stop (1% under the stop, setting picked on 2025)."""
import sys, json, io, datetime as dt
from pathlib import Path
import numpy as np, httpx
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from wick.twin import IntModel
from wick import replay as RP

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "numbers-november.json")
CACHE = Path("data/daily"); CACHE.mkdir(parents=True, exist_ok=True)
SYMS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "DOGEUSDT"]
M = IntModel(Path(__file__).resolve().parents[1] / "app/data/model.json")
START, END = dt.date(2026, 11, 1), dt.date(2026, 12, 1)
DEEP = 0.01

def get(sym, d):
    f = CACHE / f"{sym}-{d}.zip"
    if not f.exists():
        r = httpx.get(RP.BASE_URL.format(s=sym, d=d.isoformat()), timeout=120, follow_redirects=True)
        if r.status_code != 200: return None
        f.write_bytes(r.content)
    return f.read_bytes()

rows = []
for sym in SYMS:
    parts = []
    d = START - dt.timedelta(days=1)
    while d <= END:
        raw = get(sym, d)
        if raw is not None: parts.append(RP.parse_day(raw))
        d += dt.timedelta(days=1)
    cols = [np.concatenate([p[i] for p in parts]) for i in range(6)]
    T, C, Hh, L, Q = RP.bars_from_seconds(*cols)
    s0 = dt.datetime.combine(START, dt.time(), tzinfo=dt.timezone.utc).timestamp()
    s1 = dt.datetime.combine(END, dt.time(), tzinfo=dt.timezone.utc).timestamp()
    found, (evS, evF, eaS, eaF) = RP.touches_for_day(T, C, Hh, L, Q, s0, s1, RP.DROPS[sym])
    for f in found:
        if not f["complete"]: continue
        i = f["i"]; sl = slice(i - RP.W, i + RP.H + 1)
        close, low, qv = C[sl], L[sl], Q[sl]
        init = [evS[i - 1], evF[i - 1], eaS[i - 1], eaF[i - 1]]
        r = RP.replay(close, low, qv, init, f["stop"], M)
        o = RP.outcome(close, r, f["stop"])
        c = close[RP.W:]
        stop_i = int(round(f["stop"] * 1e8)); floor_i = stop_i * 98 // 100
        ci = np.round(c * 1e8).astype(np.int64)
        deep = np.where((ci[:RP.H] <= floor_i) | (c[:RP.H] <= f["stop"] * (1 - DEEP)))[0]
        dk = int(deep[0]) if len(deep) else None
        deep_px = float(c[RP.H]) if dk is None else float(c[dk + 1])
        rows.append(dict(sym=sym, t=f["t"], crash=o["crash"], plain_px=o["plain_px"], ai_px=o["ai_px"], deep_px=deep_px, end_px=o["end_px"],
                         ai_sold=r["ai_k"] is not None, deep_sold=dk is not None))
    print(sym, len([x for x in rows if x["sym"] == sym]), flush=True)

def bps(a, b): return np.log(np.array(a) / np.array(b)) * 1e4
cr = np.array([x["crash"] for x in rows]); end = np.array([x["end_px"] for x in rows])
pl = np.array([x["plain_px"] for x in rows]); ai = np.array([x["ai_px"] for x in rows]); dp = np.array([x["deep_px"] for x in rows])
ais = np.array([x["ai_sold"] for x in rows]); dps = np.array([x["deep_sold"] for x in rows])
res = {
    "what": "November 2026, untouched during development. Same rules, same model, same settings as the main test. Code path: the app's Any day feature.",
    "touches": len(rows), "crashes": int(cr.sum()),
    "shakeouts": {"plain": int((end > pl).sum()), "ai": int((ais & (end > ai)).sum()), "deeper_stop": int((dps & (end > dp)).sum())},
    "crash_bps_vs_plain": {"ai": float(bps(ai, pl)[cr].mean()) if cr.any() else None, "deeper_stop": float(bps(dp, pl)[cr].mean()) if cr.any() else None},
    "mean_bps_vs_plain": {"ai": float(bps(ai, pl).mean()), "deeper_stop": float(bps(dp, pl).mean())},
    "ai_vs_deeper_crash_bps": float((bps(ai, pl) - bps(dp, pl))[cr].mean()) if cr.any() else None,
}
_d = (bps(ai, pl) - bps(dp, pl))[cr]; _rng = np.random.default_rng(11)
_b = [_rng.choice(_d, len(_d)).mean() for _ in range(5000)]
res["ai_vs_deeper_crash_bps_ci95"] = [float(np.percentile(_b, 2.5)), float(np.percentile(_b, 97.5))]
# same, resampling whole UTC days (stop hits on one day move together)
_days = (np.array([x["t"] for x in rows]) // 86400).astype(np.int64)[cr]
_u, _inv = np.unique(_days, return_inverse=True)
_s = np.bincount(_inv, weights=_d, minlength=len(_u)); _c = np.bincount(_inv, minlength=len(_u))
_bd = [(lambda j: _s[j].sum() / _c[j].sum())(_rng.integers(0, len(_u), len(_u))) for _ in range(5000)]
res["ai_vs_deeper_crash_bps_ci95_by_day"] = [float(np.percentile(_bd, 2.5)), float(np.percentile(_bd, 97.5))]
res["crash_days"] = int(len(_u))
json.dump(res, open(OUT, "w"), indent=1)
print(json.dumps(res, indent=1))
