#!/usr/bin/env bash
# Deploys Desk (Base Sepolia) and WickOrCrash (Reactive Lasna) bound to each other.
# Needs PK (deployer key) in the environment. Prints both addresses and deploy txs as JSON.
set -euo pipefail
cd "$(dirname "$0")/.."
BASE=${BASE_RPC:-https://sepolia.base.org}
LASNA=${LASNA_RPC:-https://lasna-rpc.rnk.dev/}
PROXY=0x476F44b11F5C942c58f4c8E3d0300E5710743585   # Base Sepolia callback proxy
DESK_ETH=${DESK_ETH:-0.02ether}                    # pays for callbacks on Base
RC_REACT=${RC_REACT:-60ether}                      # pays for reactions on Lasna
ME=$(cast wallet address --private-key "$PK")
NONCE=$(cast nonce "$ME" --rpc-url "$LASNA")
RC=$(cast compute-address "$ME" --nonce "$NONCE" | awk '{print $NF}')
DESK_OUT=$(forge create src/Desk.sol:Desk --rpc-url "$BASE" --private-key "$PK" --broadcast --value "$DESK_ETH" --json --constructor-args "$PROXY" "$RC")
DESK=$(echo "$DESK_OUT" | python3 -c "import json,sys;print(json.load(sys.stdin)['deployedTo'])")
DESK_TX=$(echo "$DESK_OUT" | python3 -c "import json,sys;print(json.load(sys.stdin)['transactionHash'])")
RC_OUT=$(forge create src/WickOrCrash.sol:WickOrCrash --rpc-url "$LASNA" --private-key "$PK" --broadcast --value "$RC_REACT" --json --constructor-args 84532 "$DESK" 84532)
RC_GOT=$(echo "$RC_OUT" | python3 -c "import json,sys;print(json.load(sys.stdin)['deployedTo'])")
RC_TX=$(echo "$RC_OUT" | python3 -c "import json,sys;print(json.load(sys.stdin)['transactionHash'])")
[ "$(echo "$RC_GOT" | tr A-F a-f)" = "$(echo "$RC" | tr A-F a-f)" ] || { echo "reactive address $RC_GOT != predicted $RC" >&2; exit 1; }
printf '{"desk":"%s","deskTx":"%s","reactive":"%s","reactiveTx":"%s"}\n' "$DESK" "$DESK_TX" "$RC_GOT" "$RC_TX"
