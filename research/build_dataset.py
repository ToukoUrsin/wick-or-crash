#!/usr/bin/env python3
"""Build the wick-or-crash episode dataset from Binance public 1-second klines.

Source: https://data.binance.vision (spot, monthly, klines, 1s). Real trades, public, no key.
Output: episodes.parquet (one row per 5 s bar inside a stop episode) + bars of each episode window.
An episode starts when a trailing stop (DROP below the 60-min high) is touched.
"""
import io, os, sys, zipfile, json, math, argparse, urllib.request
import numpy as np, pandas as pd

BAR = 5            # seconds per bar
HI_WIN = 720       # 60 min of 5 s bars for the trailing high
PRE = 360          # bars kept before the touch (30 min)
POST = 720         # bars kept after the touch (60 min)

def month_list(a, b):
    y, m = map(int, a.split('-')); y2, m2 = map(int, b.split('-'))
    out = []
    while (y, m) <= (y2, m2):
        out.append(f"{y:04d}-{m:02d}"); m += 1
        if m == 13: y += 1; m = 1
    return out

def load_month(sym, ym, cache):
    fn = os.path.join(cache, f"{sym}-1s-{ym}.zip")
    if not os.path.exists(fn):
        url = f"https://data.binance.vision/data/spot/monthly/klines/{sym}/1s/{sym}-1s-{ym}.zip"
        try:
            urllib.request.urlretrieve(url, fn + '.part'); os.rename(fn + '.part', fn)
        except Exception as e:
            print('miss', url, e, flush=True); return None
    with zipfile.ZipFile(fn) as z:
        name = z.namelist()[0]
        df = pd.read_csv(z.open(name), header=None, usecols=[0,1,2,3,4,7,8],
                         names=['t','o','h','l','c','qv','n'])
    t = df['t'].values.astype(np.int64)
    if t[0] > 1e15: t = t // 1000          # microseconds (2025+) -> ms
    df['t'] = t // 1000                     # seconds
    return df

def to_bars(df):
    b = (df['t'] // BAR) * BAR
    g = df.groupby(b, sort=True)
    bars = pd.DataFrame({'o': g['o'].first(), 'h': g['h'].max(), 'l': g['l'].min(), 'c': g['c'].last(),
                         'qv': g['qv'].sum(), 'n': g['n'].sum()})
    full = np.arange(bars.index.min(), bars.index.max() + BAR, BAR)
    bars = bars.reindex(full)
    bars['c'] = bars['c'].ffill(); 
    for k in ['o','h','l']: bars[k] = bars[k].fillna(bars['c'])
    bars[['qv','n']] = bars[['qv','n']].fillna(0)
    bars.index.name = 't'
    return bars

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--syms', default='ETHUSDT')
    ap.add_argument('--from', dest='a', default='2023-01'); ap.add_argument('--to', dest='b', default='2026-11')
    ap.add_argument('--drop', type=float, default=0.02)
    ap.add_argument('--cache', default='/tmp/bnc'); ap.add_argument('--out', default='data')
    a = ap.parse_args()
    os.makedirs(a.cache, exist_ok=True); os.makedirs(a.out, exist_ok=True)
    wins = []; meta = []
    for sym in a.syms.split(','):
        parts = []
        for ym in month_list(a.a, a.b):
            df = load_month(sym, ym, a.cache)
            if df is None: continue
            parts.append(to_bars(df)); print(sym, ym, len(df), flush=True)
            os.remove(os.path.join(a.cache, f"{sym}-1s-{ym}.zip"))
        bars = pd.concat(parts); bars = bars[~bars.index.duplicated()].sort_index()
        full = np.arange(bars.index.min(), bars.index.max() + BAR, BAR)
        bars = bars.reindex(full); bars['c'] = bars['c'].ffill()
        for k in ['o','h','l']: bars[k] = bars[k].fillna(bars['c'])
        bars[['qv','n']] = bars[['qv','n']].fillna(0)
        r = np.log(bars['c']).diff().fillna(0).values
        av = np.abs(r); qv = bars['qv'].values
        def ema(x, N):
            return pd.Series(x).ewm(alpha=1.0 / N, adjust=False).mean().values
        bars['ev_s'] = ema(qv, 360); bars['ev_f'] = ema(qv, 12)
        bars['ea_s'] = ema(av, 360); bars['ea_f'] = ema(av, 12)
        c = bars['c'].values; hi = pd.Series(bars['h'].values).rolling(HI_WIN, min_periods=HI_WIN).max().shift(1).values
        stop = hi * (1 - a.drop)
        i = HI_WIN + PRE; n = len(c); eid = 0
        while i < n - POST - 1:
            if c[i] <= stop[i]:
                S = stop[i]
                meta.append({'sym': sym, 'eid': f"{sym}-{eid}", 't_touch': int(bars.index[i]), 'stop': float(S), 'hi60': float(hi[i])})
                w = bars.iloc[i - PRE:i + POST + 1].copy(); w['k'] = np.arange(-PRE, POST + 1); w['eid'] = f"{sym}-{eid}"
                wins.append(w.reset_index())
                eid += 1; i += POST   # one episode per 60 min
            else:
                i += 1
        print(sym, 'episodes', eid, flush=True)
    pd.DataFrame(meta).to_parquet(os.path.join(a.out, 'episodes-' + a.syms.replace(',', '_') + '.parquet'))
    pd.concat(wins).to_parquet(os.path.join(a.out, 'windows-' + a.syms.replace(',', '_') + '.parquet'))
    json.dump({'bar_s': BAR, 'hi_win_bars': HI_WIN, 'pre': PRE, 'post': POST, 'drop': a.drop, 'syms': a.syms, 'from': a.a, 'to': a.b,
               'source': 'https://data.binance.vision/data/spot/monthly/klines/<SYM>/1s/'}, open(os.path.join(a.out, 'dataset.json'), 'w'), indent=1)

if __name__ == '__main__':
    main()
