"""Wick or Crash web app: static page + JSON API + on-chain replays."""
import asyncio, datetime as dt, json, os, time, uuid
from collections import OrderedDict, defaultdict, deque
from pathlib import Path
import numpy as np
import httpx
from starlette.applications import Starlette
from starlette.responses import JSONResponse, FileResponse, Response
from starlette.routing import Route, Mount
from starlette.staticfiles import StaticFiles
from starlette.middleware import Middleware
from starlette.middleware.gzip import GZipMiddleware
from wick.twin import IntModel
from wick import replay as RP
from wick.chain import Chain, run_id_from, decode_decision, decode_exit, decode_req, decode_cb, T_DEC, T_REQ, T_EXIT, T_CB, T_RUN, T_END, T_ZONE
from eth_abi import decode as abi_decode

HERE = Path(__file__).parent
DATA = HERE / "data"
DEP = json.loads((DATA / "deployments.json").read_text())
DESK = DEP["baseSepolia"]["Desk"]; REACTIVE = DEP["lasna"]["WickOrCrash"]
MODEL = IntModel(DATA / "model.json")
NUMBERS = json.loads((DATA / "numbers.json").read_text()) if (DATA / "numbers.json").exists() else {}
SYMS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "DOGEUSDT"]
chain = Chain(DESK, REACTIVE, os.environ.get("OPERATOR_PK"))

_G = {}
def gallery():
    if not _G:
        _G["meta"] = json.loads((DATA / "gallery.json").read_text())
        z = np.load(DATA / "gallery.npz")
        _G.update({k: z[k] for k in z.files})
    return _G

RECORDED = json.loads((DATA / "runs.json").read_text()) if (DATA / "runs.json").exists() else []
RUNS = OrderedDict((r["id"], r) for r in RECORDED)
QUEUE = deque(); BUSY = {"run": None}
IP_HITS = defaultdict(deque); DAY = {"date": None, "n": 0}
MAX_PER_IP_HOUR, MAX_PER_DAY = 6, 60
DAYS = OrderedDict()

def client_ip(req):
    return req.headers.get("fly-client-ip") or req.headers.get("x-forwarded-for", "").split(",")[0].strip() or (req.client.host if req.client else "?")

def summary(m):
    keys = ["id", "sym", "t", "stop", "floor", "crash", "plain_k", "ai_k", "ai_why", "plain_px", "ai_px", "end_px", "ai_vs_plain_bps", "plain_shakeout", "ai_shakeout"]
    return {k: m.get(k) for k in keys}

def touch_payload(tid):
    """Bars for chart + on-chain replay; None for an unknown or malformed id."""
    try: return _touch_payload(tid)
    except (ValueError, TypeError, IndexError, KeyError): return None

def _touch_payload(tid):
    """Gallery ids are ints; live-day ids are 'SYM:DATE:n'."""
    if isinstance(tid, str) and ":" in tid:
        sym, date, n = tid.split(":"); d = DAYS.get((sym, date))
        if not d: return None
        return d["touches"][int(n)]
    g = gallery(); i = int(tid)
    if i < 0 or i >= len(g["meta"]): return None
    m = dict(g["meta"][i])
    m.update(close=g["close"][i].tolist(), low=g["low"][i].tolist(), qv=g["qv"][i].tolist(), init=g["init"][i].tolist(), ctx=g["ctx"][i][::6].tolist())
    return m

async def api_meta(req):
    g = gallery()
    return JSONResponse({"numbers": NUMBERS, "deployments": DEP, "symbols": SYMS, "drops": RP.DROPS,
                         "gallery": [summary(m) for m in g["meta"]],
                         "runs": [run_public(r, brief=True) for r in list(RUNS.values())[-30:]]})

async def api_touch(req):
    p = touch_payload(req.path_params["tid"])
    if p is None: return JSONResponse({"error": "not found"}, 404)
    return JSONResponse({k: v for k, v in p.items() if k not in ("qv", "init", "low")})

async def fetch_zip(client, sym, day):
    url = RP.BASE_URL.format(s=sym, d=day.isoformat())
    r = await client.get(url)
    if r.status_code != 200: return None
    return r.content

async def api_day(req):
    sym = req.query_params.get("sym", "")
    date = req.query_params.get("date", "")
    if sym not in SYMS: return JSONResponse({"error": "Pick one of " + ", ".join(SYMS)}, 400)
    try: day = dt.date.fromisoformat(date)
    except ValueError: return JSONResponse({"error": "Date must look like 2025-04-07"}, 400)
    if day < dt.date(2022, 1, 2) or day >= dt.date.today(): return JSONResponse({"error": "Pick a day between 2022-01-02 and yesterday"}, 400)
    key = (sym, date)
    if key not in DAYS:
        async with httpx.AsyncClient(timeout=30, follow_redirects=True) as c:
            raws = await asyncio.gather(*(fetch_zip(c, sym, day + dt.timedelta(days=o)) for o in (-1, 0, 1)))
        if raws[1] is None: return JSONResponse({"error": "Binance has not published that day yet"}, 404)
        parts = [RP.parse_day(r) for r in raws if r is not None]
        cols = [np.concatenate([p[i] for p in parts]) for i in range(6)]
        T, C, Hh, L, Q = RP.bars_from_seconds(*cols)
        start = dt.datetime.combine(day, dt.time(), tzinfo=dt.timezone.utc).timestamp()
        found, (evS, evF, eaS, eaF) = RP.touches_for_day(T, C, Hh, L, Q, start, start + 86400, RP.DROPS[sym])
        touches = []
        for n, f in enumerate(found):
            i = f["i"]
            if not f["complete"]: continue
            sl = slice(i - RP.W, i + RP.H + 1)
            close, low, qv = C[sl], L[sl], Q[sl]
            init = [evS[i - 1], evF[i - 1], eaS[i - 1], eaF[i - 1]]
            r = RP.replay(close, low, qv, init, f["stop"], MODEL)
            m = dict(id=f"{sym}:{date}:{len(touches)}", sym=sym, t=f["t"], stop=f["stop"], floor=f["stop"] * 0.98, **r, **RP.outcome(close, r, f["stop"]))
            m.update(close=close.tolist(), low=low.tolist(), qv=qv.tolist(), init=[float(x) for x in init],
                     ctx=C[max(0, i - RP.PRE):i - RP.W][::6].tolist())
            touches.append(m)
        DAYS[key] = {"touches": touches}
        while len(DAYS) > 24: DAYS.popitem(last=False)
    return JSONResponse({"sym": sym, "date": date, "touches": [summary(m) for m in DAYS[key]["touches"]]})

def run_public(r, brief=False):
    keys = ["id", "touch", "sym", "t", "state", "error", "run_id", "created", "finished", "queue", "start_tx", "end_tx", "pushes", "bars_posted",
            "decisions", "requests", "exits", "callbacks", "latency", "expected", "recorded", "from_chain"]
    out = {k: r.get(k) for k in keys}
    if brief:
        out.pop("decisions", None); out["n_decisions"] = len(r.get("decisions") or [])
        out.pop("pushes", None)
    return out

def by_chain_id(n):
    for r in RUNS.values():
        if r.get("run_id") == n: return r
    return None

async def api_run_get(req):
    rid = req.path_params["rid"]
    r = RUNS.get(rid)
    if not r and rid.startswith("c") and rid[1:].isdigit():
        n = int(rid[1:])
        r = by_chain_id(n)
        if not r:
            try: r = await from_chain(n)
            except Exception as e: return JSONResponse({"error": "Could not read run " + str(n) + " from the chain: " + str(e)[:120]}, 502)
            if not r: return JSONResponse({"error": "No run " + str(n) + " on the Desk contract"}, 404)
    if not r: return JSONResponse({"error": "not found"}, 404)
    out = run_public(r)
    out["queue"] = list(QUEUE).index(r["id"]) + 1 if r["id"] in QUEUE else 0
    return JSONResponse(out)

async def api_run_post(req):
    try: body = await req.json()
    except Exception: body = None
    if not isinstance(body, dict): return JSONResponse({"error": "Send JSON like {\"touch\": 471}"}, 400)
    p = touch_payload(body.get("touch"))
    if p is None: return JSONResponse({"error": "Unknown touch"}, 404)
    if not chain.acct: return JSONResponse({"error": "On-chain runs are off on this server"}, 503)
    ip = client_ip(req); now = time.time(); hits = IP_HITS[ip]
    while hits and now - hits[0] > 3600: hits.popleft()
    if len(hits) >= MAX_PER_IP_HOUR: return JSONResponse({"error": f"That is {MAX_PER_IP_HOUR} on-chain runs from your network this hour. Try again within the hour."}, 429)
    today = dt.date.today().isoformat()
    if DAY["date"] != today: DAY.update(date=today, n=await runs_today_on_chain())
    if DAY["n"] >= MAX_PER_DAY: return JSONResponse({"error": "Today's testnet budget is used up. Try again tomorrow (UTC)."}, 429)
    if len(QUEUE) >= 5: return JSONResponse({"error": "Five runs are already waiting. Try again in a few minutes."}, 429)
    bal = await chain.balances()
    if bal.get("reactive_react", 0) < 1.0 or bal.get("operator_eth", 0) < 0.005:
        return JSONResponse({"error": "The testnet wallets are low, so new runs are paused.", "balances": bal}, 503)
    n_judged, cost = run_cost(p)
    if bal.get("reactive_react", 0) - cost < REACT_RESERVE:
        return JSONResponse({"error": f"This replay judges about {n_judged} bars and would use about {cost:.1f} test REACT; the demo keeps a reserve for other visitors. Pick another stop hit, or open a recorded run.", "balances": bal}, 503)
    hits.append(now); DAY["n"] += 1
    rid = uuid.uuid4().hex[:10]
    RUNS[rid] = r = dict(id=rid, touch=p["id"], sym=p["sym"], t=p["t"], state="queued", created=now, pushes=[], decisions=[], requests=[], exits=[],
                         bars_posted=0, expected={k: p.get(k) for k in ["plain_k", "ai_k", "ai_why"]})
    while len(RUNS) > 200: RUNS.popitem(last=False)
    QUEUE.append(rid)
    out = run_public(r); out["queue"] = len(QUEUE) - 1 + (1 if BUSY["run"] else 0)
    return JSONResponse(out)

async def api_status(req):
    today = dt.date.today().isoformat()
    if DAY["date"] != today: DAY.update(date=today, n=await runs_today_on_chain())
    return JSONResponse({"balances": await chain.balances(), "busy": BUSY["run"], "queue": len(QUEUE), "runs_today": DAY["n"]})

def i8(x): return int(round(x * 1e8))

REACT_PER_BAR, REACT_RESERVE = 0.017, 15.0
def run_cost(p):
    """Bars the reactive contract will judge (Zone events), and the test REACT that costs (measured ~0.016 per react())."""
    W = RP.W; c = p["close"][W:]
    if p.get("ai_k") is not None: n = p["ai_k"] + 1
    else: n = sum(1 for x in c if x <= p["stop"])
    return n, REACT_PER_BAR * (n + 2)

async def runs_today_on_chain():
    """Runs started today (UTC), read from the Desk's RunStarted events so the daily cap survives restarts."""
    try:
        start = dt.datetime.combine(dt.date.today(), dt.time(), tzinfo=dt.timezone.utc).timestamp()
        logs = await chain.scout_logs(DESK, T_RUN, None)
        return sum(1 for l in logs if int(l["timeStamp"], 16) >= start)
    except Exception:
        return 0

async def poll_logs(r):
    try:
        bb, lb = await chain.base_block(), await chain.lasna_block()
        rid_topic = "0x" + r["run_id"].to_bytes(32, "big").hex()
        dec = await chain.logs("lasna", r["lasna_from"], lb, REACTIVE, [T_DEC, rid_topic])
        req = await chain.logs("lasna", r["lasna_from"], lb, REACTIVE, [T_REQ, rid_topic])
        ex = await chain.logs("base", r["base_from"], bb, DESK, [T_EXIT, rid_topic])
        cb = await chain.logs("base", r["base_from"], bb, DESK, [T_CB, rid_topic])
        W = RP.W
        r["callbacks"] = [dict(d, k=d["idx"] - W) for d in map(decode_cb, cb)]
        await add_latency(r)
        r["decisions"] = [dict(d, k=d["idx"] - W) for d in map(decode_decision, dec)]
        r["requests"] = [dict(d, k=d["idx"] - W) for d in map(decode_req, req)]
        r["exits"] = [dict(d, k=d["idx"] - W) for d in map(decode_exit, ex)]
    except Exception as e:
        r["log_error"] = str(e)[:200]

PUSH_BLOCK = {}
async def add_latency(r):
    """Seconds from the Base block whose bar triggered a callback to the block where the callback landed."""
    lat = r.setdefault("latency", {})
    for c in r.get("callbacks") or []:
        key = str(c["strat"])
        if key in lat: continue
        k = c["idx"] - RP.W
        origin = r.get("zone_tx", {}).get(c["idx"])
        if not origin:
            push = next((p for p in r.get("pushes") or [] if p["from_k"] <= k < p["from_k"] + p["n"]), None)
            origin = push and push["tx"]
        if not origin: continue
        if origin not in PUSH_BLOCK:
            rc = await chain.receipt(origin, timeout=20)
            PUSH_BLOCK[origin] = int(rc["blockNumber"], 16)
        b0, b1 = PUSH_BLOCK[origin], c["block"]
        t0, t1 = await chain.block_ts("base", b0), await chain.block_ts("base", b1)
        lat[key] = dict(origin_tx=origin, origin_block=b0, callback_tx=c["tx"], callback_block=b1, seconds=t1 - t0)

async def from_chain(n):
    """Rebuild a finished run from its on-chain events (after a server restart, or for any run id)."""
    t1 = "0x" + n.to_bytes(32, "big").hex()
    started, exits, cbs, ended = await asyncio.gather(*(chain.scout_logs(DESK, t, t1) for t in (T_RUN, T_EXIT, T_CB, T_END)))
    if not started: return None
    s = started[0]
    sym_b, t0, stop, floor_, arm = abi_decode(["bytes32", "uint64", "int256", "int256", "uint32"], bytes.fromhex(s["data"][2:]))
    sym = sym_b.rstrip(b"\0").decode()
    g = gallery()
    touch = next((m["id"] for m in g["meta"] if m["sym"] == sym and int(m["t"]) == int(t0)), None)
    ts0 = int(s["timeStamp"], 16)
    ts1 = int(ended[0]["timeStamp"], 16) if ended else ts0 + 600
    W = RP.W
    r = dict(id="c" + str(n), run_id=n, touch=touch, sym=sym, t=int(t0), state="done" if ended else "replaying", created=ts0, finished=ts1 if ended else None,
             start_tx=s["transactionHash"], end_tx=ended[0]["transactionHash"] if ended else None, pushes=[], from_chain=True,
             exits=[dict(d, k=d["idx"] - W) for d in map(decode_exit, exits)], callbacks=[dict(d, k=d["idx"] - W) for d in map(decode_cb, cbs)])
    if ended:
        last_idx, = abi_decode(["uint256"], bytes.fromhex(ended[0]["data"][2:66]))
        r["bars_posted"] = int(last_idx) - W + 1
    lf = await chain.lasna_block_at(ts0 - 5); lt = await chain.lasna_block_at(ts1 + 90)
    dec = await chain.logs("lasna", lf, lt, REACTIVE, [T_DEC, t1])
    req = await chain.logs("lasna", lf, lt, REACTIVE, [T_REQ, t1])
    r["decisions"] = [dict(d, k=d["idx"] - W) for d in map(decode_decision, dec)]
    r["requests"] = [dict(d, k=d["idx"] - W) for d in map(decode_req, req)]
    r["zone_tx"] = {}
    for c in r["callbacks"]:
        z = await chain.scout_logs(DESK, T_ZONE, t1, "0x" + c["idx"].to_bytes(32, "big").hex())
        if z: r["zone_tx"][c["idx"]] = z[0]["transactionHash"]; PUSH_BLOCK[z[0]["transactionHash"]] = int(z[0]["blockNumber"], 16)
    await add_latency(r)
    p = touch_payload(touch) if touch is not None else None
    r["expected"] = {k: p.get(k) for k in ["plain_k", "ai_k", "ai_why"]} if p else None
    if ended:
        RUNS[r["id"]] = r
        while len(RUNS) > 200: RUNS.popitem(last=False)
    return r

async def do_run(r):
    p = touch_payload(r["touch"])
    W = RP.W
    close, low, qv, init = p["close"], p["low"], p["qv"], p["init"]
    r["state"] = "starting"
    r["base_from"] = await chain.base_block(); r["lasna_from"] = max(0, await chain.lasna_block() - 3)
    sym = p["sym"].encode().ljust(32, b"\0")
    stop_i = i8(p["stop"]); floor_i = stop_i * 98 // 100
    h = await chain.send("startRun(bytes32,uint64,int256,int256,uint32,int256,int256,int256,int256,int256[],int256[])",
                         ["bytes32", "uint64", "int256", "int256", "uint32", "int256", "int256", "int256", "int256", "int256[]", "int256[]"],
                         [sym, int(p["t"]), stop_i, floor_i, 0, int(round(init[0])), int(round(init[1])), int(round(init[2] * 1e8)), int(round(init[3] * 1e8)),
                          [i8(x) for x in close[:W]], [i8(x) for x in low[:W]]], 1_500_000)
    r["start_tx"] = h
    rc = await chain.receipt(h)
    r["run_id"] = run_id_from(rc); r["state"] = "replaying"
    k, n = 0, len(close) - W
    pending = []
    while k < n:
        ai_done = any(e["strat"] == 2 for e in r["exits"])
        ahead = close[W + k: W + k + 60]
        size = 120 if ai_done else (60 if all(x > p["stop"] for x in ahead) else 12)
        bars = [(i8(close[W + j]), i8(low[W + j]), int(round(qv[W + j]))) for j in range(k, min(n, k + size))]
        h = await chain.send("push(uint256,(int256,int256,int256)[])", ["uint256", "(int256,int256,int256)[]"], [r["run_id"], bars],
                             6_000_000 if size > 12 else 2_500_000)
        r["pushes"].append({"tx": h, "from_k": k, "n": len(bars)}); pending.append(h)
        k += len(bars); r["bars_posted"] = k
        await asyncio.sleep(1.5)
        await poll_logs(r)
    for h in pending[-3:]:
        await chain.receipt(h)
    h = await chain.send("endRun(uint256)", ["uint256"], [r["run_id"]], 300_000)
    r["end_tx"] = h; await chain.receipt(h)
    r["state"] = "settling"
    t0 = time.time()
    while time.time() - t0 < 45:
        await poll_logs(r)
        need_ai = r["expected"]["ai_k"] is not None
        if any(e["strat"] == 1 for e in r["exits"]) and (not need_ai or any(e["strat"] == 2 for e in r["exits"])): break
        await asyncio.sleep(2)
    await add_latency(r)
    r["state"] = "done"; r["finished"] = time.time()

async def worker():
    while True:
        if QUEUE:
            rid = QUEUE.popleft(); r = RUNS.get(rid)
            if r:
                BUSY["run"] = rid
                try:
                    await do_run(r)
                except Exception as e:
                    r["state"] = "failed"; r["error"] = str(e)[:300]
                    chain.nonce = None
                BUSY["run"] = None
        await asyncio.sleep(0.5)

async def index(req):
    return FileResponse(HERE / "static" / "index.html", headers={"cache-control": "no-cache"})


async def video_page(request):
    return FileResponse(HERE / "static" / "video.html", headers={"cache-control": "no-cache"})

async def health(req): return Response("ok")

from contextlib import asynccontextmanager
@asynccontextmanager
async def lifespan(app):
    task = asyncio.create_task(worker())
    async def warm():
        await asyncio.sleep(0.2)
        await asyncio.to_thread(gallery)
        await asyncio.to_thread(lambda: chain.acct)
    asyncio.create_task(warm())
    yield
    task.cancel()

app = Starlette(routes=[
    Route("/", index), Route("/healthz", health), Route("/video", video_page),
    Route("/api/meta", api_meta), Route("/api/touch/{tid}", api_touch), Route("/api/day", api_day),
    Route("/api/run", api_run_post, methods=["POST"]), Route("/api/run/{rid}", api_run_get), Route("/api/status", api_status),
    Mount("/static", StaticFiles(directory=HERE / "static")),
], lifespan=lifespan, middleware=[Middleware(GZipMiddleware, minimum_size=1000)])
