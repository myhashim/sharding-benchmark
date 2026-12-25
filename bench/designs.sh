#!/usr/bin/env bash
# Runs the six designs on one window, one after another on this machine.
# Usage: designs.sh WINDOW_FOLDER SHARDS VALIDATORS RATE SLOWDOWN REPEAT OUTPUT_FOLDER
# Even repeats run in the opposite order, so that the order cannot favour one design.
set -euo pipefail
W=$1; S=$2; N=$3; RATE=$4; SLOW=$5; REPEAT=$6; OUT=$7
HERE=$(cd "$(dirname "$0")/.." && pwd)
DESIGNS=("hash Relay" "hash Broker" "metis Relay" "metis Broker" "metis CLPA" "metis CLPA_Broker")   # CLPA migrates
[ $((REPEAT % 2)) = 1 ] || DESIGNS=("${DESIGNS[5]}" "${DESIGNS[4]}" "${DESIGNS[3]}" "${DESIGNS[2]}" "${DESIGNS[1]}" "${DESIGNS[0]}")
[ "$S" != 1 ] || DESIGNS=("hash Relay")   # one shard is the non-sharded PBFT reference
mkdir -p "$OUT"
for D in "${DESIGNS[@]}"; do
  read -r P M <<< "$D"; O="$OUT/$P-$M"
  FOLDER=$W; [ -d "$W" ] || FOLDER="$W-$P"   # variants.py makes one folder for each starting placement
  python3 "$HERE/bench/run.py" --binary "$HERE/emulator.bin" --method "$M" --placement "$P" --window "$FOLDER" --shards "$S" --nodes "$N" \
    --rate "$RATE" --slow "$SLOW" --set Delay=100 --set JitterRange=50 --set LinkBandwidth=2500000 --set ReconfigTimeGap=50 --out "$O" | tail -1
  gzip "$O/log.txt"
  rm -r "$O/expTest/database"   # frees the disk for the next run
done
