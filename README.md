# Wick or Crash

A stop-loss that knows a wick from a crash: when the price hits your stop, a small neural network running inside a Reactive Network contract judges each 5-second bar under the stop and decides to sell now or wait it out. A hard floor 2% lower always sells.

**Live:** https://hk-reactive-omni-buildath.fly.dev · **Video (1:34):** https://hk-reactive-omni-buildath.fly.dev/video

## The number

On the **939 stop hits in Jan–Oct 2026** (six coins, real Binance prices, held out from training), a plain stop sold the dip and watched the price recover **538 times**. Wick or Crash did that **227 times**.

That is not free. In the 168 real crashes it sold on average **0.63% lower** than the plain stop, because it waits. The fair comparison is the simplest alternative that also sells the dip less often: a stop set 1% deeper. It sold the dip 237 times and lost **0.88%** in crashes. Wick or Crash lost **0.24% less per crash** while selling the dip 10 fewer times (95% range 0.11% to 0.33%, resampling the 42 crash days whole, because stop hits on one day move together).

| Rule (2026 hold-out, 939 stop hits) | Sold the dip | In crashes vs plain | Overall vs plain |
|---|---:|---:|---:|
| Plain stop | 538 | — | — |
| **Wick or Crash (on-chain model)** | **227** | **−0.63%** | +0.03% |
| Deeper stop (1% lower) | 237 | −0.88% | +0.00% |
| Volatility check at the touch | 165 | −0.96% | +0.07% |
| Wait 50 min | 330 | −1.67% | +0.01% |
| Floor only | 113 | −1.71% | +0.02% |

Every rule's setting was picked on 2025 data alone so it sells the dip about half as often as the plain stop; all were then run once on 2026. The model trained on 2022–2024. Overall, every rule ends up close to the plain stop: this does not make money by itself. It trades fewer dip sells for a smaller extra loss when the crash is real. The volatility check sells the dip less often but loses more in crashes; no rule wins on both.

All numbers come from one file, [app/data/numbers.json](app/data/numbers.json), produced by [research/evaluate.py](research/evaluate.py) with the exact integer math the contract runs.

**Clean check, November 2026** (a month nobody looked at until the end; same model, same settings, same per-coin stops; code path of the app's "Any day" feature): 163 stop hits, 31 crashes. Sold the dip: plain stop 88, deeper stop 45, **Wick or Crash 45**, so here it ties the deeper stop on dip sells. In crashes vs the plain stop: deeper stop −0.75%, **Wick or Crash −0.62%**, so 0.14% better than the deeper stop (95% range 0.06% to 0.26%, resampling the 9 crash days). It is in `november` inside numbers.json.

### Reproduce

```bash
# 1. data: Binance spot 1 s klines (public, no key), 2022-01..2026-10, six coins
# stop distance per coin: BTC 0.015, ETH 0.02, BNB 0.025, SOL/XRP/DOGE 0.03 (app/wick/replay.py DROPS)
for s in BTCUSDT:0.015 ETHUSDT:0.02 BNBUSDT:0.025 SOLUSDT:0.03 XRPUSDT:0.03 DOGEUSDT:0.03; do python research/build_dataset.py --syms ${s%:*} --drop ${s#*:} --from 2022-01 --to 2026-10 --out data/${s%:*}; done
python research/features.py
# 2. model: the shipped weights are committed (app/data/model.json -> contracts/src/Model.sol).
#    They came from an earlier revision of train.py; rerunning it (seed 7) gives a close, not identical, network.
python research/train.py data/model 12 4
python research/export_model.py   # Model.sol + parity fixtures from data/model/model.json
# 3. the numbers (threshold and every baseline setting picked on 2025, scored on 2026)
python research/november.py data/model/numbers-november.json   # clean check, merged into numbers.json next
MODEL=app/data/model.json python research/evaluate.py app/data/numbers.json
# 4. contracts: full loop test + 200 real rows where Solidity equals the Python twin bit for bit
cd contracts && forge test
```

## How it works

```
Desk (Base Sepolia)                WickOrCrash (Reactive Lasna)              Desk (Base Sepolia)
replays real 5 s bars   ── Zone ──▶ react(): 10 inputs → 16 ReLU → 1   ── callback ──▶ exit(): fills at the
emits Zone when price ≤ stop        crash risk > line, or floor hit?                     next bar's close
```

- **contracts/src/Desk.sol** (Base Sepolia, `0xD6701e9fC0B04D009E6499E8DA03dce3DD1b1a88`): takes 5-second bars (close, low, volume), keeps volume and volatility averages in integers, and emits `Zone` for every bar at or under the stop while a position is open. `exit()` only accepts the Reactive callback proxy with our reactive contract as sender, takes one callback per position, and fills at the close of the bar after the decision (if the callback arrives before that bar is posted, the fill waits for it).
- **contracts/src/WickOrCrash.sol** (Reactive Lasna, `0xC328cCc34D9cB6Bb3Dc42589eC257912F543927d`): subscribes to `Zone`. On the first one it sells the plain stop. For the AI stop it computes ten inputs (depth under the stop, 5 s / 30 s / 60 s returns, bounce off the last minute's low, volume vs its 30-minute average, fast vs slow volume and volatility, time since the touch, volatility level), runs the network in `Model.sol`, emits `Decision` with the score and inputs, and requests a callback that sells when the score crosses the line or the floor breaks.
- **contracts/src/Model.sol**: the trained network, generated by `research/export_model.py` as unrolled integer math (scale 1e6, about 34k gas).
- **app/**: Starlette server + one static page. It replays any 2026 test-set stop hit or any day you pick (pulled live from data.binance.vision) through the contracts, and shows every score and transaction with explorer links. Each on-chain score is checked against the page's own preview.

Callbacks land on Base Sepolia 4–8 blocks (0.8–1.6 s) after the bar that triggered them. A one-hour replay (721 bars) takes 20 seconds to 3 minutes, depending on how long the AI waits (bars go in small batches while a position is open) and on testnet speed.

## On-chain proof (one full loop)

Contracts (source verified): Desk on Base Sepolia [`0xD6701e9fC0B04D009E6499E8DA03dce3DD1b1a88`](https://base-sepolia.blockscout.com/address/0xD6701e9fC0B04D009E6499E8DA03dce3DD1b1a88?tab=contract) · WickOrCrash on Reactive Lasna [`0xC328cCc34D9cB6Bb3Dc42589eC257912F543927d`](https://lasna.reactscan.net/address/0xC328cCc34D9cB6Bb3Dc42589eC257912F543927d) ([verified source on Sourcify](https://repo.sourcify.dev/5318007/0xC328cCc34D9cB6Bb3Dc42589eC257912F543927d)). Deployed with [contracts/script/deploy.sh](contracts/script/deploy.sh).

Recorded run 1: Solana, 31 Jan 2026 stop hit (2026 test set), replayed on 2 Dec 2026. Open it on the live page: https://hk-reactive-omni-buildath.fly.dev/?t=568&run=c1

| Step | Chain | Transaction |
|---|---|---|
| Replay starts, position opened | Base Sepolia | [0x587f53a1…](https://sepolia.basescan.org/tx/0x587f53a1419ee54d00c36303015cf479a49fe280a731e03fe30ae1a30c00e009) |
| Bars posted; bar 0 closes under the stop, `Zone` events emitted (origin) | Base Sepolia | [0xfb29580a…](https://sepolia.basescan.org/tx/0xfb29580a04cac74c2051ab869dda88dac4179b7903ba4096e9a66990ec58b2fc) |
| Plain stop: react() requests the sell | Reactive Lasna | [0x0c9126fe…](https://lasna.reactscan.net/tx/0x0c9126fed901757e2bfbb998103153732f29cb8728622538d451b598b6b97333) |
| Plain stop sold (callback, 6 Base blocks after the origin) | Base Sepolia | [0x5deb5fe1…](https://sepolia.basescan.org/tx/0x5deb5fe1e43626ed8f449334959db07a35b7592c8b7bf56fc1361d74a57b6be5) |
| Bar 6: the model's score (−0.247) crosses the sell line (−0.25), react() requests the sell | Reactive Lasna | [0x576eadf0…](https://lasna.reactscan.net/tx/0x576eadf035546894e09aeec253b0bbdd76d6353f4152ccbb99da9954f8c74f97) |
| AI stop sold (callback, 7 Base blocks after the origin) | Base Sepolia | [0x89e0014e…](https://sepolia.basescan.org/tx/0x89e0014e8b129d894d9cc7e0cee2769356be073b97707b9fc3296f96c9771f12) |
| Replay closed | Base Sepolia | [0xdec3fbea…](https://sepolia.basescan.org/tx/0xdec3fbea21cdd593c85798f7d2691acca88c763ae859a7941ba357714d1c0473) |

The Reactscan page of each Lasna transaction shows the callback chain (requested, relayed, sent, included, confirmed). Every run started from the live page lists its own transactions the same way, keeps them in its link (`?run=c<id>`), and shows how long each callback took. Any run can be read back from the chain by id.

## Why a Reactive contract

- **The operator posts prices; it does not decide.** Whether and when each position sells is decided by `WickOrCrash.react()` on Reactive Network, and `Desk.exit()` accepts nothing but the Reactive callback proxy carrying that contract as sender (the operator's own call reverts). The operator does choose which bars to post, so in this demo the price input is trusted; that is the part a production version replaces with a real price event.
- **Every decision is public.** Each judged bar emits `Decision` with all ten inputs and the score, so anyone can recompute it (the page does, and shows that the scores match).
- **No decision keeper, no polling.** The contract wakes on the `Zone` event and answers 4–8 Base Sepolia blocks later (blocks are 200 ms, so 0.8–1.6 s, in the runs so far). Base Sepolia block timestamps are whole seconds, so latency is measured in blocks.
- **In production** the origin would be a DEX swap or oracle price event on mainnet instead of our replay Desk, and the destination the user's vault. Here the origin is our own Desk because the point is to replay real history on a testnet.

## What it costs (testnet, measured 2 Dec 2026)

- Reactive Lasna: about 0.016 lREACT per bar the contract judges (react() is 135–152k gas; the network inside is about 34k). The median 2026 stop hit is judged on about 70 bars (~1.3 lREACT); one that sits under the stop for the whole hour without breaking the floor is judged on up to 720 (~12 lREACT). The site checks this before a run and keeps a reserve. A cheaper production version would score only on new lows or every few bars.
- Base Sepolia: the callbacks cost the Desk under 0.000002 ETH each; posting a one-hour replay (721 bars) costs the operator about 0.0007 ETH.

Dependencies: [reactive-lib-omni](https://github.com/Reactive-Network/reactive-lib-omni) and forge-std (git submodules). Everything else was written during the buildathon.

## What is real, simulated, synthetic

- **Real:** all prices and volumes (Binance spot 1 s klines from data.binance.vision); the contracts, events and callbacks on Base Sepolia and Reactive Lasna testnets.
- **Simulated:** the trades. Fills are at the next 5-second close of the replayed price; no order book, fees or slippage. Nothing trades on a live market.
- **Synthetic:** nothing.

## Limits

- Six large coins, one stop distance per coin (under the last hour's high: Bitcoin 1.5%, Ether 2%, BNB 2.5%, Solana, XRP and Dogecoin 3%, wider for coins that move more; fixed when the dataset was built), one floor (2% under the stop), one horizon (60 minutes).
- Bars are replayed by an operator wallet, not read from a live price feed. A production version would subscribe to a DEX or oracle event on mainnet instead of `Zone`.
- The 2026 Jan–Oct hold-out was looked at while comparing three model variants (the shipped one was the best on 2025 validation). November 2026 is the clean check, and it is small (163 stop hits).
- "Any day" lets you pick days from 2022–2025 too; those were used to build the model, so only 2026 days are a fair test (the page says so).
- The public site limits on-chain runs (6 per network per hour, 60 per day, the daily count read back from the chain) to stay within testnet funds; runs go one at a time, and every run stays viewable by link.

## Run it locally

```bash
cd app && pip install -r requirements.txt
OPERATOR_PK=0x... uvicorn server:app --port 8080   # without OPERATOR_PK the page works, on-chain runs are off
```

Built by Touko Ursin with AI agents (Claude). MIT licence.
