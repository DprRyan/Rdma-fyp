#!/usr/bin/env bash
# Usage: run_rdma.sh <results-dir>
# RDMA verbs via perftest: latency (send/write/read), bandwidth, QP scaling,
# and event-driven (-e) send tests for a fair CPU comparison with TCP.
set -euo pipefail
source "$(dirname "$0")/config.sh"
source "$(dirname "$0")/lib.sh"

out="$1/raw"; mkdir -p "$out"

# Each side uses its OWN detected GID index (-x is local); both are recorded.
read -r CDEV CPORT CGID CGV CLL < <("$REPO_DIR/scripts/detect_rdma.sh" "$CLIENT_IP")
read -r SDEV SPORT SGID SGV SLL < <(ssh_s "$REPO_DIR/scripts/detect_rdma.sh $SERVER_IP")
[ -n "${CLL:-}" ] && [ -n "${SLL:-}" ] || { echo "[rdma] device detection failed"; exit 1; }
echo "[rdma] client $CDEV/$CPORT gid[$CGID]=$CGV ($CLL) | server $SDEV/$SPORT gid[$SGID]=$SGV ($SLL)"
{ echo "role dev port gid_idx gid link_layer ip"
  echo "client $CDEV $CPORT $CGID $CGV $CLL $CLIENT_IP"
  echo "server $SDEV $SPORT $SGID $SGV $SLL $SERVER_IP"; } > "$1/rdma_devices.txt"

gidflag() { [ "$1" = "-" ] && echo "" || echo "-x $1"; }
CFLAGS="-d $CDEV -i $CPORT $(gidflag "$CGID") -p $RDMA_TCP_PORT -F"
SFLAGS="-d $SDEV -i $SPORT $(gidflag "$SGID") -p $RDMA_TCP_PORT -F"

# Start the server side over ssh, run the client, wait for both.
# CPU on both ends is sampled around the client run only (not the 2 s start-up).
pair() {
  local test="$1" args="$2" logfile="$3"
  ssh_s "pkill -x $test; sleep 0.5; taskset -c $CORE $test $SFLAGS $args" > "$logfile.server" 2>&1 &
  local spid=$!
  sleep 2
  cpu_mark "$logfile.cpu" begin
  taskset -c "$CORE" "$test" $CFLAGS $args "$SERVER_IP" > "$logfile" 2>&1 || echo "[rdma] FAILED: $logfile"
  cpu_mark "$logfile.cpu" end
  wait "$spid" || true
}

ev_iters() {  # clamp(EV_BYTES / size, LAT_ITERS, EV_MAX_ITERS)
  local n=$(( EV_BYTES / $1 ))
  (( n < LAT_ITERS )) && n=$LAT_ITERS
  (( n > EV_MAX_ITERS )) && n=$EV_MAX_ITERS
  echo "$n"
}

for rep in $(seq 1 "$REPS"); do
  for size in $SIZES; do
    echo "[rdma] rep $rep size $size"
    for t in $RDMA_LAT_TESTS; do
      pair "$t" "-s $size -n $LAT_ITERS" "$out/rdma__${t}__s${size}__r${rep}.log"
    done
    for t in $RDMA_BW_TESTS; do
      pair "$t" "-s $size -D $DURATION --report_gbits --cpu_util" "$out/rdma__${t}__s${size}__r${rep}.log"
    done
    if [ "$RDMA_EV" = 1 ]; then
      # Named ib_send_ev_{lat,bw} in the results; the binary is ib_send_{lat,bw} -e
      pair ib_send_lat "-e -s $size -n $LAT_ITERS" "$out/rdma__ib_send_ev_lat__s${size}__r${rep}.log"
      pair ib_send_bw "-e -s $size -n $(ev_iters "$size") --report_gbits" \
          "$out/rdma__ib_send_ev_bw__s${size}__r${rep}.log"
    fi
  done
  for q in $PARALLEL; do
    echo "[rdma] rep $rep qps $q"
    pair ib_write_bw "-s 65536 -q $q -D $DURATION --report_gbits --cpu_util" \
        "$out/rdma__ib_write_bw__q${q}__r${rep}.log"
  done
done
echo "[rdma] done"
