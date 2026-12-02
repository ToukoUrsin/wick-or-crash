// SPDX-License-Identifier: MIT
pragma solidity ^0.8.29;

import { AbstractReactive } from "reactive-lib/base/AbstractReactive.sol";
import { ISystemContract } from "reactive-lib/interfaces/ISystemContract.sol";
import { Model } from "./Model.sol";

/// @title WickOrCrash: a stop-loss that thinks, running as a reactive contract on Reactive Network.
/// @notice Listens to Zone events (price at or under the stop) from the Desk on another chain.
/// Plain stop: sells at the first touch. AI stop: on every touch bar it computes 10 features from
/// the event and runs a small integer neural network inside react(); it sells when the network
/// says the drop is a crash, or always when price breaks the hard floor. Both decisions go back
/// to the Desk as Reactive Network callbacks.
contract WickOrCrash is AbstractReactive {
    // keccak256("Zone(uint256,uint256,int256,int256,int256,int256,int256,int256,int256,int256,int256,int256,int256,int256)")
    uint256 public constant ZONE_TOPIC = uint256(keccak256("Zone(uint256,uint256,int256,int256,int256,int256,int256,int256,int256,int256,int256,int256,int256,int256)"));
    uint64 public constant CALLBACK_GAS = 300_000;
    uint8 internal constant PLAIN = 1;
    uint8 internal constant AI = 2;
    uint8 internal constant WHY_TOUCH = 1;
    uint8 internal constant WHY_MODEL = 2;
    uint8 internal constant WHY_FLOOR = 3;

    uint256 public immutable originChainId;
    address public immutable desk;
    uint256 public immutable destChainId;
    address public immutable owner;

    struct State { bool plainDone; bool aiDone; uint32 firstIdx; uint32 seen; }
    mapping(uint256 => State) public state;

    /// @notice One per AI evaluation: the score the on-chain network gave this bar.
    event Decision(uint256 indexed runId, uint256 indexed idx, int256 score, bool sell, int256[10] features);
    event ExitRequested(uint256 indexed runId, uint8 indexed strat, uint256 idx, int256 score, uint8 why);

    constructor(uint256 originChainId_, address desk_, uint256 destChainId_) payable {
        originChainId = originChainId_;
        desk = desk_;
        destChainId = destChainId_;
        owner = msg.sender;
        SYSTEM.subscribe(originChainId_, desk_, ZONE_TOPIC, REACTIVE_IGNORE, REACTIVE_IGNORE, REACTIVE_IGNORE);
    }

    function react(LogRecord calldata log_) external onlySystem {
        if (log_.topic0 != ZONE_TOPIC || log_.contractAddress != desk || log_.chainId != originChainId) return;
        uint256 runId = log_.topic1;
        uint256 idx = log_.topic2;
        (int256 close, int256 stop, int256 floor_, int256 c1, int256 c6, int256 c12, int256 min12,
            int256 qv, int256 evS, int256 evF, int256 eaS, int256 eaF) =
            abi.decode(log_.data, (int256, int256, int256, int256, int256, int256, int256, int256, int256, int256, int256, int256));

        State storage s = state[runId];
        s.seen += 1;
        if (!s.plainDone) {
            s.plainDone = true;
            s.firstIdx = uint32(idx);
            _exit(runId, PLAIN, idx, 0, WHY_TOUCH);
        }
        if (s.aiDone) return;
        if (close <= floor_) {
            s.aiDone = true;
            _exit(runId, AI, idx, 0, WHY_FLOOR);
            return;
        }
        int256[10] memory f = features(close, stop, c1, c6, c12, min12, qv, evS, evF, eaS, eaF, idx - s.firstIdx);
        int256 score = Model.score(f);
        bool sell = score > Model.THRESHOLD;
        emit Decision(runId, idx, score, sell, f);
        if (sell) {
            s.aiDone = true;
            _exit(runId, AI, idx, score, WHY_MODEL);
        }
    }

    /// @notice The ten model inputs, all scaled by 1e6. Mirrored exactly in research/twin.py.
    function features(int256 close, int256 stop, int256 c1, int256 c6, int256 c12, int256 min12,
        int256 qv, int256 evS, int256 evF, int256 eaS, int256 eaF, uint256 barsInZone)
        public pure returns (int256[10] memory f)
    {
        int256 M = 1e6;
        f[0] = (close - stop) * M / stop;        // depth under the stop
        f[1] = (close - c1) * M / c1;            // 5 s return
        f[2] = (close - c6) * M / c6;            // 30 s return
        f[3] = (close - c12) * M / c12;          // 60 s return
        f[4] = (close - min12) * M / min12;      // bounce off the 60 s low
        f[5] = evS > 0 ? qv * M / evS : M;       // volume vs 30 min average
        f[6] = evS > 0 ? evF * M / evS : M;      // 1 min vs 30 min volume
        f[7] = eaS > 0 ? eaF * M / eaS : M;      // 1 min vs 30 min volatility
        f[8] = int256(barsInZone) * M / 12;      // minutes since first touch
        f[9] = eaS;                              // typical 5 s move (1e8 = 100%, so 1e6 scale = percent)
    }

    function _exit(uint256 runId, uint8 strat, uint256 idx, int256 score, uint8 why) internal {
        bytes memory payload = abi.encodeWithSignature(
            "exit(address,uint256,uint8,uint256,int256,uint8)", address(0), runId, strat, idx, score, why);
        SYSTEM.requestCallbackV_1_0(ISystemContract.CallbackConfiguration_V_1_0({
            chainId: destChainId, recipient: desk, gasLimit: CALLBACK_GAS, payload: payload }));
        emit ExitRequested(runId, strat, idx, score, why);
    }

    /// @notice Owner can take back unused testnet REACT.
    function sweep(address payable to, uint256 amount) external {
        require(msg.sender == owner, "owner");
        _pay(to, amount);
    }
}
