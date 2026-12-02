"""Market data -> stop touches -> what each rule does, using the exact integer
math of Desk.push() and WickOrCrash.react()."""
import io, json, zipfile, datetime as dt
import numpy as np
from .twin import features

BAR = 5           # seconds per bar
NS, NF = 360, 12  # EMA lengths in bars
HI_WIN = 720      # 60 min high
PRE, H, W = 360, 720, 12
DROP = 0.02
# Stop distance under the 60 min high, per coin, scaled to how much each coin moves (same as research/build_dataset.py --drop).
DROPS = {"BTCUSDT": 0.015, "ETHUSDT": 0.02, "BNBUSDT": 0.025, "SOLUSDT": 0.03, "XRPUSDT": 0.03, "DOGEUSDT": 0.03}

def td(a, b):
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b > 0) else -q

def replay(close, low, qv, init, stop, model, w=W):
    """close/low/qv: arrays from bar k=-w .. k=H (inclusive). init: [evS, evF, eaS, eaF] floats at k=-1.
    Returns dict with plain_k, ai_k, ai_why, scores [[k, score, features]], evaluated like on chain."""
    ci = np.round(np.asarray(close) * 1e8).astype(np.int64)
    li = np.round(np.asarray(low) * 1e8).astype(np.int64)
    stop_i = int(round(stop * 1e8)); floor_i = stop_i * 98 // 100
    S = [int(round(init[0])), int(round(init[1])), int(round(init[2] * 1e8)), int(round(init[3] * 1e8))]
    plain_k = ai_k = ai_why = None; scores = []
    for k in range(0, H):
        p = w + k
        x, x1 = int(ci[p]), int(ci[p - 1]); q = int(round(qv[p]))
        ar = td((x - x1) * 10**8, x1) if x > x1 else td((x1 - x) * 10**8, x1)
        S[0] += td(q - S[0], NS); S[1] += td(q - S[1], NF); S[2] += td(ar - S[2], NS); S[3] += td(ar - S[3], NF)
        if x <= stop_i and ai_k is None:
            if plain_k is None: plain_k = k
            if x <= floor_i:
                ai_k, ai_why = k, "floor"; break
            f = features(x, stop_i, x1, int(ci[p - 6]), int(ci[p - 12]), int(li[p - 11:p + 1].min()), q, S[0], S[1], S[2], S[3], k - plain_k)
            sc = model.score(f); scores.append([k, sc])
            if sc > model.TH:
                ai_k, ai_why = k, "model"; break
    return dict(plain_k=plain_k, ai_k=ai_k, ai_why=ai_why, scores=scores)

def score_all(close, low, qv, init, stop, model, w=W):
    """Every bar at/under the stop (and above the floor) gets the score the contract would give it,
    as if the AI had not sold yet. Used to pick and test thresholds. Returns {k: score}."""
    ci = np.round(np.asarray(close) * 1e8).astype(np.int64)
    li = np.round(np.asarray(low) * 1e8).astype(np.int64)
    stop_i = int(round(stop * 1e8)); floor_i = stop_i * 98 // 100
    S = [int(round(init[0])), int(round(init[1])), int(round(init[2] * 1e8)), int(round(init[3] * 1e8))]
    first = None; out = {}
    for k in range(0, H):
        p = w + k
        x, x1 = int(ci[p]), int(ci[p - 1]); q = int(round(qv[p]))
        ar = td((x - x1) * 10**8, x1) if x > x1 else td((x1 - x) * 10**8, x1)
        S[0] += td(q - S[0], NS); S[1] += td(q - S[1], NF); S[2] += td(ar - S[2], NS); S[3] += td(ar - S[3], NF)
        if x <= stop_i:
            if first is None: first = k
            if x <= floor_i: continue
            f = features(x, stop_i, x1, int(ci[p - 6]), int(ci[p - 12]), int(li[p - 11:p + 1].min()), q, S[0], S[1], S[2], S[3], k - first)
            out[k] = model.score(f)
    return out

def outcome(close, r, stop, w=W):
    c = np.asarray(close)
    fill = lambda k: float(c[w + H]) if k is None else float(c[w + k + 1])
    plain_px, ai_px, end_px = fill(r["plain_k"]), fill(r["ai_k"]), float(c[w + H])
    crash = bool((c[w:w + H] <= stop * 0.98).any())
    return dict(crash=crash, plain_px=plain_px, ai_px=ai_px, end_px=end_px,
                ai_vs_plain_bps=float(np.log(ai_px / plain_px) * 1e4), plain_shakeout=bool(end_px > plain_px),
                ai_shakeout=bool(r["ai_k"] is not None and end_px > ai_px))

# ---------- live data: any day from Binance's public archive ----------
BASE_URL = "https://data.binance.vision/data/spot/daily/klines/{s}/1s/{s}-1s-{d}.zip"

def parse_day(raw):
    z = zipfile.ZipFile(io.BytesIO(raw))
    txt = z.read(z.namelist()[0]).decode()
    a = np.loadtxt(io.StringIO(txt), delimiter=",", usecols=(0, 1, 2, 3, 4, 7), dtype=np.float64, ndmin=2)
    t = a[:, 0]
    t = np.where(t > 1e14, t / 1e6, t / 1e3)  # microseconds since 2025, ms before
    return t, a[:, 1], a[:, 2], a[:, 3], a[:, 4], a[:, 5]

def bars_from_seconds(t, o, h, l, c, qv):
    b = (t // BAR).astype(np.int64)
    start, end = b.min(), b.max()
    n = int(end - start + 1)
    idx = b - start
    C = np.full(n, np.nan); Hh = np.full(n, -np.inf); L = np.full(n, np.inf); Q = np.zeros(n)
    np.maximum.at(Hh, idx, h); np.minimum.at(L, idx, l); np.add.at(Q, idx, qv)
    order = np.argsort(t, kind="stable"); C[idx[order]] = c[order]  # last close in each bar
    # forward-fill empty bars
    m = np.isnan(C)
    if m.any():
        ii = np.where(~m, np.arange(n), 0); np.maximum.accumulate(ii, out=ii); C = C[ii]
        Hh = np.where(np.isinf(Hh), C, Hh); L = np.where(np.isinf(L), C, L)
    T = (start + np.arange(n)) * BAR
    return T, C, Hh, L, Q

def ema(x, n):
    out = np.empty_like(x); e = x[0]; a = 1.0 / n
    for i, v in enumerate(x):
        e = e + a * (v - e); out[i] = e
    return out

def touches_for_day(T, C, Hh, L, Q, day_start, day_end, drop=DROP):
    """Episodes like the training data: first close at/below (1 - drop) of the prior 60 min high, one per hour."""
    r = np.abs(np.diff(np.log(C), prepend=np.log(C[0])))
    evS, evF, eaS, eaF = ema(Q, NS), ema(Q, NF), ema(r, NS), ema(r, NF)
    hi = np.full(len(C), np.nan)
    from numpy.lib.stride_tricks import sliding_window_view
    if len(Hh) > HI_WIN:
        hi[HI_WIN:] = sliding_window_view(Hh, HI_WIN).max(1)[:-1]
    stop = hi * (1 - drop)
    out, i = [], max(HI_WIN, PRE)
    while i < len(C) - 1:
        if T[i] >= day_end: break
        if T[i] >= day_start and C[i] <= stop[i]:
            complete = i + H < len(C)
            out.append(dict(i=i, t=int(T[i]), stop=float(stop[i]), complete=complete))
            i += H
        else:
            i += 1
    return out, (evS, evF, eaS, eaF)
