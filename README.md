# Sharding benchmark

This benchmark compares account placement and cross-shard mechanisms for sharded blockchains under identical conditions.
It uses [BlockEmulator](https://github.com/HuangLab-SYSU/block-emulator) (commit ef9d180, MIT licence, by HuangLab, Sun Yat-sen University).
`setup.sh` downloads that version, applies the changes in `emulator.patch`, `slowdown.patch`, `placement-network.patch`, `migration.patch` and `accounts-lock.patch`, builds it and runs the unit tests.

## Guide for reviewers

**1. Recompute the main numbers of the paper (one second).** This reads the published result tables and needs only Python 3.

    python3 bench/headline.py

It prints the best and the worst design of every era. The gaps are 161%, 15% and 13% with 10 brokers, 181%, 27% and 37% with up to
80 brokers, and 141%, 11% and 16% in the test with token transfers.

**2. Repeat four runs (about one hour).** This needs Ubuntu 24.04 with 4 processor cores, 16 GB of memory, Go 1.22, `python3-venv` and
internet access. Run these commands in the main folder of this repository.

    bash setup.sh
    python3 -m venv env
    env/bin/pip install numpy==2.2.6 pandas==2.2.3 pyarrow==19.0.1 pymetis==2025.2.2
    env/bin/python bench/windows.py --era 2016 --out windows
    env/bin/python bench/windows.py --era 2024 --out windows
    python3 bench/check.py

The last command compares hash placement with relay and with broker processing on one window of 2016 and one of 2024. It prints each
new value beside the published one. Throughput and average latency should be within 5% and the cross-shard ratio within 0.5
percentage points. Broker processing should be much faster than relay processing in 2016 and only slightly faster in 2024.

The values are not identical on every machine, because the validators are real processes. The two repeats of the main comparison differ
by less than 1% in throughput.

**3. Repeat everything.** Copy this repository to your own GitHub account and start the workflows *Main comparison* and *Additional
tests* in the Actions tab. The workflow *Reviewer check* runs steps 1 and 2 on a new GitHub machine.

## Changes to BlockEmulator

| Change | Reason |
|---|---|
| Quorum is ceil((n+f+1)/2) | 2f+1 is unsafe when n is not 3f+1, for example with 8 or 20 validators |
| Votes are counted per validator | They were counted per message, so a repeated vote could count twice |
| `Seed` setting, one random stream per validator | Network jitter was seeded from the clock |
| CLPA visits accounts in a fixed order | Go visits maps in random order, so the same input gave different partitions |
| Second halves of broker transactions are forwarded at once | They passed through the client rate limiter, which paused the supervisor for one second per block |
| Broker first halves keep their place in the workload | They were sent before all other transactions of the batch |
| Latency starts when the client sends | It started when the file was read, up to one batch earlier |
| Latency summary with P50, P95 and P99 | Only averages were reported |
| Message and byte counts per type and validator | Message overhead was not reported |
| `Slowdown` setting | One machine runs all validators, so its processor could limit the result |
| `PlacementFile` setting | Accounts were always placed by address at the start. Static and migration designs now start from the same METIS placement |
| `LinkBandwidth` setting, one queue per link | Only a node limit existed, and one slow message blocked all links of the node |
| Messages to the node itself and to or from the supervisor use no bandwidth | Measurement reports competed with consensus messages |
| Clients follow a fixed schedule in all designs, and latency counts from the time a transaction is due | Clients stopped sending during a migration, which hid the waiting time |
| Votes that arrive early are kept until their round | They were dropped, so a validator that was busy with a migration fell behind for the rest of the run |
| The database is closed after the last block is stored | Validators could crash while they stopped |
| The table of received accounts is locked | Two shards that sent accounts at the same moment could stop the run (once in 948 runs) |

Runs with the same seed use the same workload, placement decisions and jitter draws. They are not identical to the millisecond,
because the validators are real processes that the operating system schedules.

## Slowed clock

With `--slow 4` every wait lasts four times longer (block interval, network delay, jitter, sending, timeouts, epochs) and the
bandwidth is four times lower. The processor then has four times longer for the same work. `run.py` divides the measured times by
the factor, so throughput and latency are in emulated seconds. The CSV files written by the emulator itself are in real time.

## Workload

`bench/windows.py` rebuilds 12 windows of plain Ethereum transfers (2016, 2020 and 2024, four windows each) from the public
[AWS archive](https://registry.opendata.aws/aws-public-blockchain/) and checks them against `bench/windows.sha256`. Each window has
150,000 earlier transfers, used only for the METIS placement and the choice of 10 broker accounts (the busiest ones), and 200,000
transfers to replay. Transfers from an account to itself are left out of the replay.

`bench/variants.py` makes changed copies of a window with a cross-shard ratio of 0.5 or 0.8, or with a hotspot that moves between shards.

## Experiments

The workflow *Main comparison* runs six designs on each window. They combine three placements (hash, METIS, and METIS with migration)
with two cross-shard mechanisms (relay and broker).

| Experiment | Shards x validators | Rate per second | Runs |
|---|---|---|---|
| Non-sharded PBFT reference (slowdown 12) | 1 x 64 | 4000 | 12 |
| Main comparison, two repeats | 8 x 8 | 4000 | 144 |
| Shard count | 4 x 16 and 16 x 4 | 4000 | 144 |
| Load | 8 x 8 | 1000, 2000 and 8000 | 216 |
| Cross-shard ratio 0.5 and 0.8 | 8 x 8 | 4000 | 144 |
| Hotspot that moves every 25 or 5 seconds | 8 x 8 | 4000 | 144 |
| Committee of 4 validators | 4 x 4 and 8 x 4 | 4000 | 144 |

## Additional tests

The workflow *Additional tests* runs three more tests with 8 shards of 8 validators on four windows of each era (240 runs).
`bench/extra_windows.py` builds their workloads and checks them against `bench/extra_windows.sha256`. `bench/extra_designs.sh` runs the designs.

| Test | Setting | Rate per second | Runs |
|---|---|---|---|
| migration | METIS without migration and with migration every 25, 50 or 100 seconds, 400,000 transfers, relay and broker | 2000 | 96 |
| brokers | 20, 40 or 80 brokers with hash and METIS placement | 4000 | 72 |
| tokens | Six designs on plain transfers and direct token transfers | 4000 | 72 |

The 2016 windows of the migration test start at block 1,850,000. The migration test sets `GOGC=50` to use less memory.
The token test assumes that each shard keeps the token balances of its own accounts.

The results of all runs are in `results/all_runs.csv` (948 runs) and `results/additional_runs.csv` (240 runs).

## Load balance

The workflow *Load balance* runs `bench/load.py`. It counts the block entries that each design puts on every shard, without running
the emulator. The result is in `results/load_balance.csv`. The column `max_to_mean` is the load of the busiest shard divided by the
average load. A value of 0 brokers means relay processing. The two migration designs are left out, because their placement changes
during a run.

## Workload measures

The workflow *Workload measures* runs `bench/workload.py`. It measures account reuse and the cross-shard share of each window under
hash placement, METIS from history and METIS with perfect knowledge, without running the emulator. It uses the placement rules of
`bench/windows.py`. The result is in `results/workload.csv`. The rows named `long` use a history of 1,200,000 transfers.

## Throughput

Throughput is the slope of the number of confirmed transactions over time between 10% and 90% of them. The time to the last
confirmation is reported separately as `completion_s`, because it moves in steps of one block interval.

## One run

    bash setup.sh
    cd emulator
    python3 bench/run.py --binary ./emulator.bin --method Relay --shards 8 --nodes 8 --slow 4 --out results/example

Linux, Go 1.22 and Python 3 are needed. The result is written to `summary.json` in the output folder.
The workflow *Capacity check* tests whether a standard GitHub machine can run 64 validators without becoming the bottleneck.
