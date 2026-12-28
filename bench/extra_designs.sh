#!/usr/bin/env bash
# Runs one of the additional tests on one window, one design after another on this machine (8 shards of 8 validators).
# Usage: extra_designs.sh TEST WINDOW_FOLDER OUTPUT_FOLDER [PATTERN] [SLOWDOWN]
# PATTERN keeps only the designs whose line below matches it. It is used for trials.
set -euo pipefail
TEST=$1; W=$2; OUT=$3; ONLY=${4:-.}; SLOW=${5:-4}
HERE=$(cd "$(dirname "$0")/.." && pwd)
RATE=4000
# placement, method, number of brokers, seconds between migrations. Only the CLPA methods migrate.
case $TEST in
  migration) RATE=2000
    export GOGC=50   # clears unused memory twice as often, because these long runs came close to the 16 GB of the machine
    DESIGNS=("metis Relay 10 50" "metis CLPA 10 25" "metis CLPA 10 50" "metis CLPA 10 100"
             "metis Broker 10 50" "metis CLPA_Broker 10 25" "metis CLPA_Broker 10 50" "metis CLPA_Broker 10 100") ;;
  brokers) DESIGNS=("hash Broker 20 50" "metis Broker 20 50" "hash Broker 40 50" "metis Broker 40 50" "hash Broker 80 50" "metis Broker 80 50") ;;
  tokens) DESIGNS=("hash Relay 10 50" "hash Broker 10 50" "metis Relay 10 50" "metis Broker 10 50" "metis CLPA 10 50" "metis CLPA_Broker 10 50") ;;
  *) echo "unknown test $TEST"; exit 1 ;;
esac
mkdir -p "$OUT"
for D in "${DESIGNS[@]}"; do
  [[ $D =~ $ONLY ]] || continue
  read -r P M B GAP <<< "$D"; O="$OUT/$P-$M-$B-$GAP"
  python3 "$HERE/bench/run.py" --binary "$HERE/emulator.bin" --method "$M" --placement "$P" --brokers "$B" --window "$W" --shards 8 --nodes 8 \
    --rate "$RATE" --slow "$SLOW" --set Delay=100 --set JitterRange=50 --set LinkBandwidth=2500000 --set ReconfigTimeGap="$GAP" --out "$O" | tail -1
  gzip "$O/log.txt"
  rm -r "$O/expTest/database"   # frees the disk for the next run
done
