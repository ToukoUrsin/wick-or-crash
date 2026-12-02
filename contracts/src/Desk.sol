// SPDX-License-Identifier: MIT
pragma solidity ^0.8.29;

import { AbstractCallback } from "reactive-lib/base/AbstractCallback.sol";
import { IPayable } from "reactive-lib/interfaces/IPayable.sol";

/// @title Desk: replays real exchange bars on a testnet and holds two simulated long positions.
/// @notice The operator posts 5-second bars taken from public Binance trade data. While a bar
/// closes at or under the stop, the desk emits a Zone event that the reactive contract on
/// Reactive Network listens to. The reactive contract answers with callbacks that close the
/// "plain stop" position and, when its on-chain model says so, the "AI" position.
/// Fills are simulated at the close of the bar after the decision bar. If the callback lands before
/// that bar is posted, the exit waits and fills when the bar arrives (or at the last bar when the run ends).
contract Desk is AbstractCallback {
    uint8 public constant PLAIN = 1;
    uint8 public constant AI = 2;

    struct Run {
        bytes32 symbol;
        uint64 t0;        // unix seconds of bar 0
        int256 stop;      // price, 1e8
        int256 floor;     // price, 1e8
        uint32 armIdx;    // first bar index that may trigger the stop
        uint32 n;         // bars posted
        bool ended;
        // indicator state (integer EMAs, see README)
        int256 evS; int256 evF; int256 eaS; int256 eaF;
        // exits
        uint32 plainIdx; int256 plainPx;
        uint32 aiIdx; int256 aiPx; int256 aiScore; uint8 aiWhy;
    }

    struct BarIn { int256 close; int256 low; int256 qv; }

    /// @dev A callback that arrived before the bar it fills at.
    struct Pending { bool set; uint32 idx; int256 score; uint8 why; }

    address public immutable operator;
    uint256 public runCount;
    mapping(uint256 => Run) public runs;
    mapping(uint256 => int256[]) internal closes;
    mapping(uint256 => int256[]) internal lows;
    mapping(uint256 => mapping(uint8 => Pending)) public pending;
    /// @dev bit 1 = plain callback received, bit 2 = AI callback received.
    mapping(uint256 => uint8) public called;

    int256 internal constant NS = 360; // slow EMA length, bars
    int256 internal constant NF = 12;  // fast EMA length, bars
    int256 internal constant ONE = 1e8;

    event RunStarted(uint256 indexed runId, bytes32 symbol, uint64 t0, int256 stop, int256 floor, uint32 armIdx);
    /// @notice Emitted for bars at or under the stop while a position is still open. Reactive contract subscribes.
    event Zone(uint256 indexed runId, uint256 indexed idx, int256 close, int256 stop, int256 floor,
        int256 c1, int256 c6, int256 c12, int256 min12, int256 qv, int256 evS, int256 evF, int256 eaS, int256 eaF);
    event Tick(uint256 indexed runId, uint256 indexed idx, int256 close);
    event Exit(uint256 indexed runId, uint8 indexed strat, uint256 decisionIdx, uint256 fillIdx, int256 price, int256 score, uint8 why);
    /// @notice Emitted in the callback transaction itself, so its block measures the Reactive loop latency.
    event Callback(uint256 indexed runId, uint8 indexed strat, uint256 decisionIdx);
    event RunEnded(uint256 indexed runId, uint256 lastIdx, int256 lastClose, int256 plainPx, int256 aiPx);

    error OnlyOperator();
    error BadRun();

    constructor(address callbackProxy_, address reactive_)
        payable AbstractCallback(IPayable(payable(callbackProxy_)), reactive_)
    {
        operator = msg.sender;
    }

    modifier onlyOperator() {
        if (msg.sender != operator) revert OnlyOperator();
        _;
    }

    /// @dev warmC/warmL: closes and lows of the 12 bars before bar 0 (oldest first) to seed returns.
    function startRun(bytes32 symbol, uint64 t0, int256 stop, int256 floor_, uint32 armIdx,
        int256 evS, int256 evF, int256 eaS, int256 eaF, int256[] calldata warmC, int256[] calldata warmL)
        external onlyOperator returns (uint256 runId)
    {
        runId = ++runCount;
        Run storage r = runs[runId];
        r.symbol = symbol; r.t0 = t0; r.stop = stop; r.floor = floor_; r.armIdx = armIdx + uint32(warmC.length);
        r.evS = evS; r.evF = evF; r.eaS = eaS; r.eaF = eaF;
        for (uint256 i; i < warmC.length; ++i) { closes[runId].push(warmC[i]); lows[runId].push(warmL[i]); }
        r.n = uint32(warmC.length);
        emit RunStarted(runId, symbol, t0, stop, floor_, r.armIdx);
    }

    function push(uint256 runId, BarIn[] calldata bars) external onlyOperator {
        Run storage r = runs[runId];
        if (r.t0 == 0 || r.ended) revert BadRun();
        int256[] storage cs = closes[runId];
        int256[] storage ls = lows[runId];
        for (uint256 b; b < bars.length; ++b) {
            int256 c = bars[b].close;
            uint256 n = cs.length;
            int256 c1 = cs[n - 1];
            int256 ar = c > c1 ? (c - c1) * ONE / c1 : (c1 - c) * ONE / c1; // |simple return|, 1e8
            // integer EMAs: e += (x - e) / N  (Solidity division truncates toward zero)
            r.evS += (bars[b].qv - r.evS) / NS;
            r.evF += (bars[b].qv - r.evF) / NF;
            r.eaS += (ar - r.eaS) / NS;
            r.eaF += (ar - r.eaF) / NF;
            cs.push(c); ls.push(bars[b].low);
            uint256 idx = n; // index of this bar
            _fillPending(runId, r, idx, c);
            bool open = (called[runId] & 3) != 3;
            if (idx >= r.armIdx && c <= r.stop && open) {
                int256 m = bars[b].low;
                for (uint256 k = 1; k < 12; ++k) { int256 l = ls[idx - k]; if (l < m) m = l; }
                _zone(runId, idx, c, r, cs[idx - 1], cs[idx - 6], cs[idx - 12], m, bars[b].qv);
            } else {
                emit Tick(runId, idx, c);
            }
        }
        r.n = uint32(cs.length);
    }

    function _zone(uint256 runId, uint256 idx, int256 c, Run storage r, int256 c1, int256 c6, int256 c12, int256 m, int256 qv) internal {
        emit Zone(runId, idx, c, r.stop, r.floor, c1, c6, c12, m, qv, r.evS, r.evF, r.eaS, r.eaF);
    }

    function endRun(uint256 runId) external onlyOperator {
        Run storage r = runs[runId];
        if (r.t0 == 0 || r.ended) revert BadRun();
        r.ended = true;
        int256[] storage cs = closes[runId];
        uint256 last = cs.length - 1;
        for (uint8 s = PLAIN; s <= AI; ++s) {
            Pending storage p = pending[runId][s];
            if (p.set) _fill(runId, r, s, p.idx, last, cs[last], p.score, p.why);
        }
        emit RunEnded(runId, cs.length - 1, cs[cs.length - 1], r.plainPx, r.aiPx);
    }

    /// @notice Callback from Reactive Network. First argument is overwritten by the network with the
    /// address of the reactive contract that asked for it; msg.sender is the callback proxy.
    function exit(address sender, uint256 runId, uint8 strat, uint256 idx, int256 score, uint8 why)
        external onlyServiceProvider onlyCallbackSender(sender)
    {
        Run storage r = runs[runId];
        if (r.t0 == 0 || (strat != PLAIN && strat != AI) || called[runId] & strat != 0) return;
        called[runId] |= strat;
        emit Callback(runId, strat, idx);
        int256[] storage cs = closes[runId];
        if (idx + 1 < cs.length) {
            _fill(runId, r, strat, idx, idx + 1, cs[idx + 1], score, why);
        } else if (r.ended) {
            _fill(runId, r, strat, idx, cs.length - 1, cs[cs.length - 1], score, why);
        } else {
            pending[runId][strat] = Pending({ set: true, idx: uint32(idx), score: score, why: why });
        }
    }

    function _fillPending(uint256 runId, Run storage r, uint256 idx, int256 c) internal {
        for (uint8 s = PLAIN; s <= AI; ++s) {
            Pending storage p = pending[runId][s];
            if (p.set && uint256(p.idx) + 1 == idx) _fill(runId, r, s, p.idx, idx, c, p.score, p.why);
        }
    }

    function _fill(uint256 runId, Run storage r, uint8 strat, uint256 idx, uint256 fillIdx, int256 px, int256 score, uint8 why) internal {
        delete pending[runId][strat];
        if (strat == PLAIN) { r.plainIdx = uint32(idx); r.plainPx = px; }
        else { r.aiIdx = uint32(idx); r.aiPx = px; r.aiScore = score; r.aiWhy = why; }
        emit Exit(runId, strat, idx, fillIdx, px, score, why);
    }

    function closeAt(uint256 runId, uint256 idx) external view returns (int256) { return closes[runId][idx]; }
    function exits(uint256 runId) external view returns (uint32 plainIdx, int256 plainPx, uint32 aiIdx, int256 aiPx, int256 aiScore, uint8 aiWhy) {
        Run storage r = runs[runId];
        return (r.plainIdx, r.plainPx, r.aiIdx, r.aiPx, r.aiScore, r.aiWhy);
    }
    function barCount(uint256 runId) external view returns (uint256) { return closes[runId].length; }

    /// @notice Lets the operator take back unused testnet ETH.
    function sweep(address payable to, uint256 amount) external onlyOperator { _pay(to, amount); }
}
