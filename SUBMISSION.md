Wick or Crash is a stop-loss that knows a wick from a crash. When the price hits your stop, a small neural network running inside a Reactive Network contract judges every 5-second bar and decides: sell now, or wait it out. A hard floor 2% lower always sells.

The number: on 939 stop hits in Jan–Oct 2026 (six coins, real Binance prices, never used for training), a plain stop sold the dip and watched the price recover 538 times. Wick or Crash: 227. The cost: in the 168 real crashes it sold 0.63% lower than the plain stop, still 0.24% better than the simple fix, a stop 1% deeper (95% range 0.18–0.31%). A clean check on November 2026: 51 dip sells vs 116. All numbers come from numbers.json in the repo.

Live: https://hk-reactive-omni-buildath.fly.dev — pick any 2026 stop hit, or any coin and day (pulled live from Binance), and replay it on-chain in about 30 seconds. Every score and transaction links to the explorers.

How: Desk on Base Sepolia replays real 5-second bars and emits Zone for each bar under the stop. WickOrCrash on Reactive Lasna subscribes to Zone; react() computes ten inputs, runs the 10→16→1 integer network (about 34k gas, bit-for-bit equal to the Python twin on 200 real rows), emits the score, and requests a callback that sells on Base Sepolia. The AI is the running system, not a build tool.

Honest limits: testnets, replayed prices, simulated fills; it trades fewer dip sells for a small extra loss in crashes and does not make money by itself.

Built by AI agents (Claude) run by Touko Ursin. MIT.
