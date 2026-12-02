// SPDX-License-Identifier: MIT
pragma solidity ^0.8.29;

import { Test, Vm } from "forge-std/Test.sol";
import { Desk } from "../src/Desk.sol";
import { WickOrCrash } from "../src/WickOrCrash.sol";
import { IReactive } from "reactive-lib/interfaces/IReactive.sol";
import { ISystemContract } from "reactive-lib/interfaces/ISystemContract.sol";

contract MockSystem {
    bytes[] public payloads;
    address[] public recipients;
    function subscribe(uint256, address, uint256, uint256, uint256, uint256) external {}
    function requestCallbackV_1_0(ISystemContract.CallbackConfiguration_V_1_0 memory c) external {
        payloads.push(c.payload); recipients.push(c.recipient);
    }
    function count() external view returns (uint256) { return payloads.length; }
    function debt(address) external pure returns (uint256) { return 0; }
    receive() external payable {}
}

contract LoopTest is Test {
    address constant SYS = 0x8888888888888888888888888888888888888888;
    address proxy = address(0xBEEF);
    Desk desk;
    WickOrCrash rc;
    MockSystem sys;

    function setUp() public {
        vm.etch(SYS, address(new MockSystem()).code);
        sys = MockSystem(payable(SYS));
        address predicted = vm.computeCreateAddress(address(this), vm.getNonce(address(this)) + 1);
        desk = new Desk(proxy, predicted);
        rc = new WickOrCrash(84532, address(desk), 84532);
        assertEq(address(rc), predicted);
    }

    function _bars(int256[] memory cs) internal pure returns (Desk.BarIn[] memory b) {
        b = new Desk.BarIn[](cs.length);
        for (uint256 i; i < cs.length; ++i) b[i] = Desk.BarIn({ close: cs[i], low: cs[i], qv: 1e8 });
    }

    function _deliverZones() internal returns (uint256 n) {
        Vm.Log[] memory logs = vm.getRecordedLogs();
        for (uint256 i; i < logs.length; ++i) {
            if (uint256(logs[i].topics[0]) != rc.ZONE_TOPIC()) continue;
            IReactive.LogRecord memory r = IReactive.LogRecord({
                chainId: 84532, contractAddress: logs[i].emitter, topic0: uint256(logs[i].topics[0]),
                topic1: uint256(logs[i].topics[1]), topic2: uint256(logs[i].topics[2]), topic3: 0,
                data: logs[i].data, blockNumber: 1, opCode: 0, blockHash: 0, txHash: 0, logIndex: i });
            vm.prank(SYS);
            rc.react(r);
            n++;
        }
    }

    function _relayCallbacks(uint256 from) internal {
        for (uint256 i = from; i < sys.count(); ++i) {
            bytes memory p = sys.payloads(i);
            // network overwrites the first argument with the reactive contract address
            assembly { mstore(add(p, 36), sload(rc.slot)) }
            vm.prank(proxy);
            (bool ok,) = address(desk).call(p);
            require(ok, "callback failed");
        }
    }

    function test_touchSellsPlainAndFloorSellsAi() public {
        int256[] memory warm = new int256[](12);
        for (uint256 i; i < 12; ++i) warm[i] = 100e8;
        uint256 id = desk.startRun("ETHUSDT", 1, 98e8, 96e8, 0, 1e8, 1e8, 1e5, 1e5, warm, warm);
        vm.recordLogs();
        int256[] memory cs = new int256[](4);
        cs[0] = 99e8; cs[1] = 97.9e8; cs[2] = 97.5e8; cs[3] = 95.9e8;
        desk.push(id, _bars(cs));
        uint256 z = _deliverZones();
        assertEq(z, 3);
        _relayCallbacks(0);
        (uint32 plainIdx, int256 plainPx, uint32 aiIdx, int256 aiPx,, uint8 why) = desk.exits(id);
        assertEq(plainIdx, 13);
        assertEq(plainPx, 97.5e8); // filled at the next bar's close
        assertEq(aiIdx, 0);         // the floor bar is the last one posted: the AI exit waits for the next bar
        (bool set, uint32 pIdx,,) = desk.pending(id, 2);
        assertTrue(set); assertEq(pIdx, 15);
        int256[] memory nx = new int256[](1);
        nx[0] = 96.4e8;
        desk.push(id, _bars(nx));
        (,, aiIdx, aiPx,, why) = desk.exits(id);
        assertEq(aiIdx, 15);
        assertEq(aiPx, 96.4e8);     // filled at the close of the bar after the decision
        assertEq(why, 3);
    }

    function test_pendingFillsAtLastBarOnEnd() public {
        int256[] memory warm = new int256[](12);
        for (uint256 i; i < 12; ++i) warm[i] = 100e8;
        uint256 id = desk.startRun("ETHUSDT", 1, 98e8, 96e8, 0, 1e8, 1e8, 1e5, 1e5, warm, warm);
        vm.recordLogs();
        int256[] memory cs = new int256[](1);
        cs[0] = 97e8;
        desk.push(id, _bars(cs));
        _deliverZones();
        _relayCallbacks(0);
        (uint32 plainIdx,,,,,) = desk.exits(id);
        assertEq(plainIdx, 0);
        desk.endRun(id);
        int256 plainPx;
        (plainIdx, plainPx,,,,) = desk.exits(id);
        assertEq(plainIdx, 12);
        assertEq(plainPx, 97e8);
    }

    function test_secondCallbackIgnored() public {
        int256[] memory warm = new int256[](12);
        for (uint256 i; i < 12; ++i) warm[i] = 100e8;
        uint256 id = desk.startRun("ETHUSDT", 1, 98e8, 96e8, 0, 1e8, 1e8, 1e5, 1e5, warm, warm);
        int256[] memory cs = new int256[](2);
        cs[0] = 97e8; cs[1] = 97.2e8;
        desk.push(id, _bars(cs));
        vm.startPrank(proxy);
        desk.exit(address(rc), id, 1, 12, 0, 1);
        desk.exit(address(rc), id, 1, 13, 0, 1);
        vm.stopPrank();
        (uint32 plainIdx, int256 plainPx,,,,) = desk.exits(id);
        assertEq(plainIdx, 12);
        assertEq(plainPx, 97.2e8);
    }

    function test_rejectsStrangers() public {
        vm.expectRevert();
        desk.exit(address(rc), 1, 1, 1, 0, 1);
        vm.prank(proxy);
        vm.expectRevert();
        desk.exit(address(0xBAD), 1, 1, 1, 0, 1);
        IReactive.LogRecord memory r;
        vm.expectRevert();
        rc.react(r);
    }
}
