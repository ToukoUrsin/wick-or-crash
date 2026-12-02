"""Turn stop-touch episodes into per-bar model rows, using exactly the inputs the
reactive contract sees on chain (see contracts/src/WickOrCrash.sol::features).

For every episode: stop = 2% under the prior 60 min high, floor = 2% under the stop.
Bar k=0 is the first 5 s close at or under the stop. Horizon H = 720 bars (60 min).
Row = one bar k in [0, H) whose close is at or under the stop.
gain = log(sell now, filled at next close) - log(hold: filled the bar after the
floor breaks, else the close at the horizon).
"""
import argparse, json, numpy as np, pandas as pd
from pathlib import Path

H = 720
PRE = 360
FLOOR = 0.98

def episode_arrays(sym, d):
    w = pd.read_parquet(d / sym / f"windows-{sym}.parquet")
    e = pd.read_parquet(d / sym / f"episodes-{sym}.parquet")
    n = w.groupby("eid", sort=False).size()
    full = n[n == PRE + H + 1].index
    w = w[w.eid.isin(full)]
    e = e.set_index("eid").loc[list(full)].reset_index()
    E = len(full)
    A = {c: w[c].to_numpy(np.float64).reshape(E, PRE + H + 1) for c in ["t", "c", "h", "l", "qv", "ev_s", "ev_f", "ea_s", "ea_f"]}
    return e, A

def rows(e, A):
    E = len(e)
    c, l = A["c"], A["l"]
    stop = e.stop.to_numpy()[:, None]
    floor = stop * FLOOR
    K = np.arange(H)                 # bar k
    P = PRE + K                      # array position
    ck = c[:, P]
    zone = ck <= stop
    # value if we hold from bar k: first floor break j>k (fill at c[j+1]) else c at horizon
    cH = c[:, PRE + H]
    hold = np.empty((E, H))
    nxt = cH.copy()
    for k in range(H - 1, -1, -1):
        # nxt = value of holding *after* bar k is decided not to sell
        hold[:, k] = nxt
        j = PRE + k
        brk = c[:, j] <= floor[:, 0]
        nxt = np.where(brk & (k >= 0), c[:, j + 1], nxt)
    sell = c[:, P + 1]
    gain = np.log(sell) - np.log(hold)
    hi_ago = PRE - np.argmax(A["h"][:, :PRE], axis=1)   # bars between the pre-touch high (within 30 min shown) and bar 0
    lo12 = np.stack([l[:, P - i] for i in range(12)], 0).min(0)
    f = np.stack([
        (ck - stop) / stop,
        ck / c[:, P - 1] - 1,
        ck / c[:, P - 6] - 1,
        ck / c[:, P - 12] - 1,
        ck / lo12 - 1,
        A["qv"][:, P] / A["ev_s"][:, P],
        A["ev_f"][:, P] / A["ev_s"][:, P],
        A["ea_f"][:, P] / A["ea_s"][:, P],
        np.broadcast_to(K / 12.0, ck.shape),
        A["ea_s"][:, P] * 1e2,                                   # f9: typical 5 s move, % (volatility level)
        np.broadcast_to(hi_ago[:, None] / 12.0, ck.shape),       # f10: minutes from the 60 min high to the touch
    ], -1)
    ei, ki = np.nonzero(zone)
    df = pd.DataFrame(f[ei, ki], columns=[f"f{i}" for i in range(11)])
    df["eid"] = e.eid.to_numpy()[ei]
    df["k"] = ki
    df["gain"] = gain[ei, ki]
    df["floor_hit"] = (ck <= floor)[ei, ki]
    df["t"] = A["t"][ei, PRE + ki].astype(np.int64)
    ep = pd.DataFrame({
        "eid": e.eid, "sym": e.sym, "t_touch": e.t_touch, "stop": e.stop,
        "c1": c[:, PRE + 1], "cH": cH,
    })
    return df, ep, c

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data")
    ap.add_argument("--syms", default="BTCUSDT,ETHUSDT,SOLUSDT,BNBUSDT,XRPUSDT,DOGEUSDT")
    ap.add_argument("--out", default="data/model")
    a = ap.parse_args()
    d, out = Path(a.data), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    R, EP, PX = [], [], {}
    for s in a.syms.split(","):
        e, A = episode_arrays(s, d)
        df, ep, c = rows(e, A)
        R.append(df); EP.append(ep)
        np.save(out / f"closes-{s}.npy", c.astype(np.float64))
        np.save(out / f"lows-{s}.npy", A["l"].astype(np.float64))
        for col in ["qv", "ev_s", "ev_f", "ea_s", "ea_f", "t"]:
            np.save(out / f"{col}-{s}.npy", A[col].astype(np.float64))
        print(s, "episodes", len(ep), "zone rows", len(df), flush=True)
    pd.concat(R).to_parquet(out / "rows.parquet")
    pd.concat(EP).to_parquet(out / "episodes.parquet")
