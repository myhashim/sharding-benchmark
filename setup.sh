#!/usr/bin/env bash
# Downloads BlockEmulator, applies the changes in the two patches and builds it in ./emulator
set -euo pipefail
sha256sum -c <<EOF
ef297d0dc68d1fa47768532c946791d1f8226d2efefd912bc1b067f0ca5d51c6  emulator.patch
1d4a1691fadddba721b0dcfafce9d380ae75ad0f9948780c057d47158858d7ce  slowdown.patch
EOF
git clone --quiet https://github.com/HuangLab-SYSU/block-emulator emulator
cd emulator
git checkout --quiet ef9d180
git apply ../emulator.patch ../slowdown.patch
cp -r ../bench .
go build -o emulator.bin .
go test ./partition ./supervisor/measure ./consensus_shard/pbft_all -run 'Repeatable|Percentile|QuorumSize' -count=1
