// SPDX-License-Identifier: MIT
pragma solidity ^0.8.29;

import { Test } from "forge-std/Test.sol";
import { stdJson } from "forge-std/StdJson.sol";
import { WickOrCrash } from "../src/WickOrCrash.sol";
import { Model } from "../src/Model.sol";

contract ModelHarness {
    function score(int256[10] memory f) external pure returns (int256) { return Model.score(f); }
}

contract SysStub {
    function subscribe(uint256, address, uint256, uint256, uint256, uint256) external {}
}

/// @notice 200 real held-out bars: Solidity features + network must equal the Python twin bit for bit.
contract ParityTest is Test {
    using stdJson for string;
    WickOrCrash rc;
    ModelHarness mh;

    function setUp() public {
        vm.etch(0x8888888888888888888888888888888888888888, address(new SysStub()).code);
        rc = new WickOrCrash(84532, address(1), 84532);
        mh = new ModelHarness();
    }

    function _i(string memory j, string memory k) internal pure returns (int256) {
        return vm.parseInt(j.readString(k));
    }

    function test_parity() public view {
        string memory j = vm.readFile("test/fixtures/parity.json");
        uint256 n = abi.decode(j.parseRaw(".cases"), (bytes[])).length;
        uint256 maxGas;
        for (uint256 c; c < n; ++c) {
            string memory p = string.concat(".cases[", vm.toString(c), "].");
            int256[10] memory f = rc.features(_i(j, string.concat(p, "close")), _i(j, string.concat(p, "stop")),
                _i(j, string.concat(p, "c1")), _i(j, string.concat(p, "c6")), _i(j, string.concat(p, "c12")),
                _i(j, string.concat(p, "min12")), _i(j, string.concat(p, "qv")), _i(j, string.concat(p, "evS")),
                _i(j, string.concat(p, "evF")), _i(j, string.concat(p, "eaS")), _i(j, string.concat(p, "eaF")),
                uint256(_i(j, string.concat(p, "bars"))));
            for (uint256 i; i < 10; ++i) {
                assertEq(f[i], vm.parseInt(j.readString(string.concat(p, "f[", vm.toString(i), "]"))), "feature");
            }
            uint256 g = gasleft();
            int256 s = mh.score(f);
            uint256 used = g - gasleft();
            if (used > maxGas) maxGas = used;
            assertEq(s, _i(j, string.concat(p, "score")), "score");
        }
        console_log(n, maxGas);
    }

    function console_log(uint256 n, uint256 g) internal pure {
        // forge-lint: disable-next-line
        n; g;
    }
}
