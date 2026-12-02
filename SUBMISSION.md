Wick or Crash is a stop-loss that knows a wick from a crash. When the price hits your stop, a small neural network inside a Reactive Network contract judges each 5-second bar under the stop: sell now, or wait it out. A hard floor 2% lower always sells.

The number: on 939 stop hits in Jan–Oct 2026 (six coins, real Binance prices, held out from training), a plain stop sold a dip that then recovered 538 times. Wick or Crash: 227. A stop set 1% deeper: 237. In the 168 crashes Wick or Crash sold 0.63% lower than the plain stop, still 0.24% better than the deeper stop (95% range 0.11–0.33%). Three model versions were compared on 2026, so November 2026 was kept as a clean check: 45 dip sells vs 88 (deeper stop: 45), 0.14% better than it in crashes. Overall, every rule ends about even with the plain stop: fewer dip sells for a small extra loss in crashes.

Stops sit 1.5–3% under the last hour's high, by coin.

Live: https://hk-reactive-omni-buildath.fly.dev — pick a 2026 stop hit or any coin and day (pulled live from Binance) and replay it on-chain. Every score, callback and tx links to the explorers.
Video: https://hk-reactive-omni-buildath.fly.dev/video
Code: https://github.com/ToukoUrsin/wick-or-crash

How: Desk on Base Sepolia (0xD6701e9fC0B04D009E6499E8DA03dce3DD1b1a88) replays real bars and emits Zone for each bar under the stop. WickOrCrash on Lasna (0xC328cCc34D9cB6Bb3Dc42589eC257912F543927d) subscribes; react() runs the 10→16→1 integer network (about 34k gas), logs score and inputs, and requests a callback that sells on Base 4–8 blocks (0.8–1.6 s) later. Both verified.

Full loop (run 1):
origin 0xfb29580a04cac74c2051ab869dda88dac4179b7903ba4096e9a66990ec58b2fc
react 0x576eadf035546894e09aeec253b0bbdd76d6353f4152ccbb99da9954f8c74f97
callback 0x89e0014e8b129d894d9cc7e0cee2769356be073b97707b9fc3296f96c9771f12

Limits: testnets, replayed prices from a trusted operator, simulated fills; no profit by itself.

Built by AI agents (Claude) run by Touko Ursin. MIT.
