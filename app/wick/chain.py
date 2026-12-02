"""Talks to Base Sepolia (Desk) and Reactive Lasna (WickOrCrash) over plain JSON-RPC."""
import asyncio, os, time
import httpx
from eth_abi import encode, decode
from eth_utils import keccak

BASE_RPC = os.environ.get("BASE_RPC", "https://sepolia.base.org")
LASNA_RPC = os.environ.get("LASNA_RPC", "https://lasna-rpc.rnk.dev/")
BASE_CHAIN = 84532

def sel(sig): return keccak(text=sig)[:4]
def topic(sig): return "0x" + keccak(text=sig).hex()

T_RUN = topic("RunStarted(uint256,bytes32,uint64,int256,int256,uint32)")
T_ZONE = topic("Zone(uint256,uint256,int256,int256,int256,int256,int256,int256,int256,int256,int256,int256,int256,int256)")
T_EXIT = topic("Exit(uint256,uint8,uint256,uint256,int256,int256,uint8)")
T_END = topic("RunEnded(uint256,uint256,int256,int256,int256)")
T_DEC = topic("Decision(uint256,uint256,int256,bool,int256[10])")
T_REQ = topic("ExitRequested(uint256,uint8,uint256,int256,uint8)")
T_CB = topic("Callback(uint256,uint8,uint256)")
T_ZONE_ = T_ZONE
BLOCKSCOUT = os.environ.get("BLOCKSCOUT", "https://base-sepolia.blockscout.com/api")

class Rpc:
    def __init__(self, url):
        self.url = url; self.c = httpx.AsyncClient(timeout=20); self.i = 0
    async def __call__(self, method, *params):
        self.i += 1
        for attempt in range(4):
            try:
                r = await self.c.post(self.url, json={"jsonrpc": "2.0", "id": self.i, "method": method, "params": list(params)})
                j = r.json()
                if "error" in j: raise RuntimeError(f"{method}: {j['error']}")
                return j["result"]
            except (httpx.HTTPError, ValueError) as e:
                if attempt == 3: raise
                await asyncio.sleep(0.5 * (attempt + 1))

class Chain:
    def __init__(self, desk, reactive, pk):
        self.desk = desk; self.reactive = reactive
        self._pk = pk; self._acct = None
        self.base = Rpc(BASE_RPC); self.lasna = Rpc(LASNA_RPC)
        self.nonce = None; self.lock = asyncio.Lock()

    @property
    def acct(self):
        # eth_account takes ~1 s to import; load it on first use so cold starts stay fast
        if self._acct is None and self._pk:
            from eth_account import Account
            self._acct = Account.from_key(self._pk)
        return self._acct

    async def send(self, sig, types, args, gas):
        data = sel(sig) + encode(types, args)
        async with self.lock:
            if self.nonce is None:
                self.nonce = int(await self.base("eth_getTransactionCount", self.acct.address, "pending"), 16)
            blk = await self.base("eth_getBlockByNumber", "latest", False)
            basefee = int(blk["baseFeePerGas"], 16)
            tip = 1_000_000  # 0.001 gwei
            tx = {"to": self.desk, "data": "0x" + data.hex(), "value": 0, "gas": gas, "nonce": self.nonce, "chainId": BASE_CHAIN,
                  "maxFeePerGas": basefee * 3 + tip, "maxPriorityFeePerGas": tip, "type": 2}
            signed = self.acct.sign_transaction(tx)
            raw = getattr(signed, "raw_transaction", None) or signed.rawTransaction
            try:
                h = await self.base("eth_sendRawTransaction", "0x" + raw.hex().removeprefix("0x"))
            except Exception:
                self.nonce = None
                raise
            self.nonce += 1
            return h

    async def receipt(self, h, timeout=60):
        t0 = time.time()
        while time.time() - t0 < timeout:
            r = await self.base("eth_getTransactionReceipt", h)
            if r: return r
            await asyncio.sleep(0.7)
        raise TimeoutError(h)

    async def base_block(self): return int(await self.base("eth_blockNumber"), 16)
    async def block_ts(self, which, n):
        rpc = self.base if which == "base" else self.lasna
        return int((await rpc("eth_getBlockByNumber", hex(n), False))["timestamp"], 16)
    async def lasna_block_at(self, ts):
        """Lasna block at or just before unix time ts (blocks are ~1 s apart; a few probes)."""
        hi = await self.lasna_block(); hts = await self.block_ts("lasna", hi)
        n = max(0, hi - int((hts - ts) / 1.08))
        for _ in range(6):
            t = await self.block_ts("lasna", n)
            if abs(t - ts) <= 3: break
            n = max(0, n - int((t - ts) / 1.08))
        return n
    async def scout_logs(self, address, topic0, topic1, topic2=None):
        """Base Sepolia logs over all blocks through Blockscout (the public RPC caps ranges at a few hundred blocks)."""
        q = {"module": "logs", "action": "getLogs", "fromBlock": 0, "toBlock": "latest", "address": address,
             "topic0": topic0}
        if topic1: q.update(topic1=topic1, topic0_1_opr="and")
        if topic2: q.update(topic2=topic2, topic0_2_opr="and", topic1_2_opr="and")
        async with httpx.AsyncClient(timeout=20) as c:
            r = await c.get(BLOCKSCOUT, params=q)
        j = r.json()
        return [dict(l, topics=[t for t in l["topics"] if t]) for l in (j.get("result") or [])] if isinstance(j.get("result"), list) else []
    async def lasna_block(self): return int(await self.lasna("eth_blockNumber"), 16)

    async def logs(self, which, frm, to, address, topics):
        rpc = self.base if which == "base" else self.lasna
        out = []
        step = 190 if which == "base" else 20000
        a = frm
        while a <= to:
            b = min(to, a + step)
            out += await rpc("eth_getLogs", {"fromBlock": hex(a), "toBlock": hex(b), "address": address, "topics": topics})
            a = b + 1
        return out

    async def balances(self):
        res = {}
        try:
            res["reactive_react"] = int(await self.lasna("eth_getBalance", self.reactive, "latest"), 16) / 1e18
            res["desk_eth"] = int(await self.base("eth_getBalance", self.desk, "latest"), 16) / 1e18
            if self.acct: res["operator_eth"] = int(await self.base("eth_getBalance", self.acct.address, "latest"), 16) / 1e18
        except Exception as e:
            res["error"] = str(e)[:200]
        return res

def run_id_from(receipt):
    for l in receipt["logs"]:
        if l["topics"][0] == T_RUN: return int(l["topics"][1], 16)
    raise RuntimeError("no RunStarted log")

def decode_decision(l):
    score, sell, feats = decode(["int256", "bool", "int256[10]"], bytes.fromhex(l["data"][2:]))
    return dict(idx=int(l["topics"][2], 16), score=score, sell=sell, tx=l["transactionHash"], block=int(l["blockNumber"], 16))

def decode_exit(l):
    dec, fill, price, score, why = decode(["uint256", "uint256", "int256", "int256", "uint8"], bytes.fromhex(l["data"][2:]))
    return dict(strat=int(l["topics"][2], 16), idx=dec, fill_idx=fill, price=price / 1e8, score=score, why=why, tx=l["transactionHash"], block=int(l["blockNumber"], 16))

def decode_cb(l):
    (idx,) = decode(["uint256"], bytes.fromhex(l["data"][2:]))
    return dict(strat=int(l["topics"][2], 16), idx=idx, tx=l["transactionHash"], block=int(l["blockNumber"], 16))

def decode_req(l):
    idx, score, why = decode(["uint256", "int256", "uint8"], bytes.fromhex(l["data"][2:]))
    return dict(strat=int(l["topics"][2], 16), idx=idx, score=score, why=why, tx=l["transactionHash"], block=int(l["blockNumber"], 16))
