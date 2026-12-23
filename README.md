# Sharding benchmark

This benchmark compares account placement and cross-shard mechanisms for sharded blockchains under identical conditions.
It uses [BlockEmulator](https://github.com/HuangLab-SYSU/block-emulator) (commit ef9d180, MIT licence, by HuangLab, Sun Yat-sen University).
`setup.sh` downloads that version, applies the changes in `emulator.patch`, builds it and runs the unit tests.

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

Runs with the same seed use the same workload, placement decisions and jitter draws. They are not identical to the millisecond,
because the validators are real processes that the operating system schedules.

## One run

    bash setup.sh
    cd emulator
    python3 bench/run.py --binary ./emulator.bin --method Relay --shards 8 --nodes 8 --out results/example

Linux, Go 1.22 and Python 3 are needed. The result is written to `summary.json` in the output folder.
The workflow *Capacity check* tests whether a standard GitHub machine can run 64 validators without becoming the bottleneck.
