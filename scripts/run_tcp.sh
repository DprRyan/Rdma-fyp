#!/usr/bin/env bash
# Usage: run_tcp.sh <results-dir>
# TCP/IP baseline: latency (netperf TCP_RR), throughput (netperf TCP_STREAM),
# and multi-flow scalability (iperf3, one process per flow).
set -euo pipefail
source "$(dirname "$0")/config.sh"
source "$(dirname "$0")/lib.sh"

out="$1/raw"; mkdir -p "$out"

pmax=$(tr ' ' '\n' <<<"$PARALLEL" | sort -n | tail -1)
echo "[tcp] starting servers on $SERVER_HOST (netserver + $pmax iperf3 on ports $IPERF_PORT..$((IPERF_PORT + pmax - 1)))"
ssh_s "pkill -x netserver; pkill -x iperf3; sleep 1; netserver -p 12865 >/dev/null; \
       for i in \$(seq 0 $((pmax - 1))); do iperf3 -s -D -B $SERVER_IP -p \$(( $IPERF_PORT + i )); done" || true
sleep 1

LAT_KEYS=MIN_LATENCY,MEAN_LATENCY,P50_LATENCY,P90_LATENCY,P99_LATENCY,MAX_LATENCY,STDDEV_LATENCY,THROUGHPUT,THROUGHPUT_UNITS,LOCAL_CPU_UTIL,REMOTE_CPU_UTIL
BW_KEYS=THROUGHPUT,THROUGHPUT_UNITS,LOCAL_CPU_UTIL,REMOTE_CPU_UTIL,LOCAL_SEND_SIZE

# iperf3 with <p> flows, one process per flow on ports IPERF_PORT.., merged into
# one JSON with the fields parse_results.py reads (CPU summed across processes).
iperf_multi() {
  local p="$1" base="$2" pids=() i
  cpu_mark "$base.json.cpu" begin
  for i in $(seq 0 $((p - 1))); do
    # -A pins flow i to core CORE+i on both ends (unpinned runs were bimodal: ~21.7 or ~24.2 Gb/s)
    iperf3 -c "$SERVER_IP" -B "$CLIENT_IP" -p $((IPERF_PORT + i)) -t "$DURATION" -J \
        -A $((CORE + i)),$((CORE + i)) > "$base.f$i.json" &
    pids+=($!)
  done
  wait "${pids[@]}" || echo "[tcp] iperf3 FAILED: $base"
  cpu_mark "$base.json.cpu" end
  jq -s '{processes: length,
          end: {sum_received: {bits_per_second: (map(.end.sum_received.bits_per_second) | add)},
                sum_sent: {retransmits: (map(.end.sum_sent.retransmits) | add)},
                cpu_utilization_percent: {
                  host_total: (map(.end.cpu_utilization_percent.host_total) | add),
                  remote_total: (map(.end.cpu_utilization_percent.remote_total) | add)}}}' \
      "$base".f*.json > "$base.json" || { echo "[tcp] merge FAILED: $base"; rm -f "$base.json"; }
}

for rep in $(seq 1 "$REPS"); do
  for size in $SIZES; do
    echo "[tcp] rep $rep size $size"
    # -T pins both ends to $CORE; -c/-C measure local/remote CPU; -D sets TCP_NODELAY
    f="$out/tcp__tcp_rr__s${size}__r${rep}.log"
    cpu_mark "$f.cpu" begin
    netperf -H "$SERVER_IP" -t TCP_RR -l "$DURATION" -T "$CORE,$CORE" -c -C -P 0 \
        -- -r "$size,$size" -D -k "$LAT_KEYS" > "$f"
    cpu_mark "$f.cpu" end
    f="$out/tcp__tcp_stream__s${size}__r${rep}.log"
    cpu_mark "$f.cpu" begin
    netperf -H "$SERVER_IP" -t TCP_STREAM -l "$DURATION" -T "$CORE,$CORE" -c -C -P 0 \
        -- -m "$size" -k "$BW_KEYS" > "$f"
    cpu_mark "$f.cpu" end
  done
  for p in $PARALLEL; do
    echo "[tcp] rep $rep flows $p"
    iperf_multi "$p" "$out/tcp__iperf3__P${p}__r${rep}"
    if [ "$IPERF_SINGLE" = 1 ]; then
      # Original method (one iperf3 process, -P streams), kept to show the tool bottleneck
      f="$out/tcp__iperf3_single__P${p}__r${rep}.json"
      cpu_mark "$f.cpu" begin
      iperf3 -c "$SERVER_IP" -B "$CLIENT_IP" -p "$IPERF_PORT" -P "$p" -t "$DURATION" -J \
          -A "$CORE,$CORE" > "$f" \
          || echo "[tcp] iperf3 FAILED: $f"
      cpu_mark "$f.cpu" end
    fi
  done
done

ssh_s "pkill -x netserver; pkill -x iperf3" || true
echo "[tcp] done"
