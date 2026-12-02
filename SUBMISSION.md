Wick or Crash is a stop-loss that knows a wick from a crash. When the price hits your stop, a small neural network running inside a Reactive Network contract judges every 5-second bar and decides: sell now, or wait it out. A hard floor 2% lower always sells.

The number: on 939 stop hits in Jan–Oct 2026 (six coins, real Binance prices, held out from training), a plain stop sold the dip and watched the price recover 538 times. Wick or Crash: 227. A stop set 1% deeper, the simple fix: 237. The cost: in the 168 real crashes Wick or Crash sold 0.63% lower than the plain stop, still 0.24% better than the deeper stop (95% range 0.11–0.33%). Clean check on November 2026: 51 dip sells vs 116. All numbers: numbers.json in the repo.

Live: https://hk-reactive-omni-buildath.fly.dev — pick any 2026 stop hit, or any coin and day (pulled live from Binance), and replay it on-chain (20 s to 3 min). Every score, callback and transaction links to the explorers.

How: Desk on Base Sepolia (0xD6701e9fC0B04D009E6499E8DA03dce3DD1b1a88) replays real 5-second bars and emits Zone for each bar under the stop. WickOrCrash on Reactive Lasna (0xC328cCc34D9cB6Bb3Dc42589eC257912F543927d) subscribes to Zone; react() runs the 10→16→1 integer network (about 34k gas, bit-for-bit equal to the Python twin), emits the score and inputs, and requests a callback that sells on Base about a second later. Both verified. Full-loop tx hashes are in the README. The AI is the running system, not a build tool.

Limits: testnets, replayed prices, simulated fills; it trades fewer dip sells for a small extra loss in crashes and does not make money by itself.

Built by AI agents (Claude) run by Touko Ursin. MIT.
