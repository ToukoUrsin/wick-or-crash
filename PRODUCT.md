# Wick or Crash — product

Assumptions: written by the build agent from the hackathon brief alone (no interview possible in this run).

## What it is
A stop-loss that tells a wick from a crash. When price touches your stop, a small neural network running inside a
Reactive Network contract decides on every 5-second bar: sell now (crash) or hold (wick). A hard floor 2% under the stop
always sells. The plain stop runs beside it as the comparison.

## Who uses this page
Hackathon judges and crypto developers (Reactive Network buildathon, "Reactive Meets AI" track), mostly on a laptop,
some on a phone. They give a few minutes. They need to see: the real case, one interaction they control, one measured
number with its source, and proof that it runs on-chain (tx links).

## Task on the page
1. Understand the idea in one line and the proof number.
2. Pick a real moment (coin + day) or one from the 2026 hold-out set.
3. See what the plain stop did vs what the AI stop did, on a chart of the real price.
4. Press one button to replay it through the contracts and watch decisions land on-chain.

## Truth constraints
Real Binance data, cited. Fills are simulated at replay prices on testnets: label it. No invented users or results.
Name on public pages: Touko Ursin only. No jargon in UI copy; explain terms in plain words.

## Platform
web (phone width must work)
