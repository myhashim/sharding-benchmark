#!/usr/bin/env bash
# Downloads BlockEmulator, applies the changes in the five patches and builds it in ./emulator
set -euo pipefail
sha256sum -c <<EOF
ef297d0dc68d1fa47768532c946791d1f8226d2efefd912bc1b067f0ca5d51c6  emulator.patch
1d4a1691fadddba721b0dcfafce9d380ae75ad0f9948780c057d47158858d7ce  slowdown.patch
8dcb902bed51f5993efb7e7651d5f73689ba77afc6612634e1feaddf47b44e59  placement-network.patch
c6e9cc2df8896f7194374ac468b318af675c9d18fc6efc37a872aada1820adb8  migration.patch
f75df97a1b81bd8d209cc49e111dbb857c371681c355a8e64440a645ce82da21  accounts-lock.patch
EOF
git clone --quiet https://github.com/HuangLab-SYSU/block-emulator emulator
cd emulator
git checkout --quiet ef9d180
git apply ../emulator.patch ../slowdown.patch ../placement-network.patch ../migration.patch ../accounts-lock.patch
rm networks/download_limit.go networks/upload_limit.go   # replaced by networks/bandwidth.go
cp -r ../bench .
go build -o emulator.bin .
go test ./networks ./partition ./supervisor/measure ./supervisor/committee ./consensus_shard/pbft_all -run 'Bandwidth|Pacer|MustWait|Repeatable|Percentile|QuorumSize' -count=1
