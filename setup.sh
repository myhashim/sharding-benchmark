#!/usr/bin/env bash
# Downloads BlockEmulator, applies the changes in emulator.patch and builds it in ./emulator
set -euo pipefail
echo "ef297d0dc68d1fa47768532c946791d1f8226d2efefd912bc1b067f0ca5d51c6  emulator.patch" | sha256sum -c
git clone --quiet https://github.com/HuangLab-SYSU/block-emulator emulator
cd emulator
git checkout --quiet ef9d180
git apply ../emulator.patch
cp -r ../bench .
go build -o emulator.bin .
go test ./partition ./supervisor/measure ./consensus_shard/pbft_all -run 'Repeatable|Percentile|QuorumSize' -count=1
