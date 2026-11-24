#!/usr/bin/env bash
# Usage: run_tcp.sh <results-dir>
# TCP/IP baseline: latency (netperf TCP_RR), throughput (netperf TCP_STREAM),
# and multi-stream scalability (iperf3 -P).
set -euo pipefail
source "$(dirname "$0")/config.sh"

out="$1/raw"; mkdir -p "$out"
ssh_s() { ssh -o BatchMode=yes "$SERVER_HOST" "$@"; }

echo "[tcp] starting servers on $SERVER_HOST"
ssh_s "pkill -x netserver; pkill -x iperf3; sleep 1; netserver -p 12865 >/dev/null; iperf3 -s -D -B $SERVER_IP" || true
sleep 1

LAT_KEYS=MIN_LATENCY,MEAN_LATENCY,P50_LATENCY,P90_LATENCY,P99_LATENCY,MAX_LATENCY,STDDEV_LATENCY,THROUGHPUT,THROUGHPUT_UNITS,LOCAL_CPU_UTIL,REMOTE_CPU_UTIL
BW_KEYS=THROUGHPUT,THROUGHPUT_UNITS,LOCAL_CPU_UTIL,REMOTE_CPU_UTIL,LOCAL_SEND_SIZE

for rep in $(seq 1 "$REPS"); do
  for size in $SIZES; do
    echo "[tcp] rep $rep size $size"
    # -T pins both ends to $CORE; -c/-C measure local/remote CPU; -D sets TCP_NODELAY
    netperf -H "$SERVER_IP" -t TCP_RR -l "$DURATION" -T "$CORE,$CORE" -c -C -P 0 \
        -- -r "$size,$size" -D -k "$LAT_KEYS" \
        > "$out/tcp__tcp_rr__s${size}__r${rep}.log"
    netperf -H "$SERVER_IP" -t TCP_STREAM -l "$DURATION" -T "$CORE,$CORE" -c -C -P 0 \
        -- -m "$size" -k "$BW_KEYS" \
        > "$out/tcp__tcp_stream__s${size}__r${rep}.log"
  done
  for p in $PARALLEL; do
    echo "[tcp] rep $rep streams $p"
    iperf3 -c "$SERVER_IP" -B "$CLIENT_IP" -P "$p" -t "$DURATION" -J \
        > "$out/tcp__iperf3__P${p}__r${rep}.json"
  done
done

ssh_s "pkill -x netserver; pkill -x iperf3" || true
echo "[tcp] done"
