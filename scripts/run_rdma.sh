#!/usr/bin/env bash
# Usage: run_rdma.sh <results-dir>
# RDMA verbs via perftest: latency (send/write/read), bandwidth, and QP scaling.
set -euo pipefail
source "$(dirname "$0")/config.sh"

out="$1/raw"; mkdir -p "$out"
ssh_s() { ssh -o BatchMode=yes "$SERVER_HOST" "$@"; }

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
pair() {
  local test="$1" args="$2" logfile="$3"
  ssh_s "pkill -x $test; sleep 0.5; taskset -c $CORE $test $SFLAGS $args" > "$logfile.server" 2>&1 &
  local spid=$!
  sleep 2
  taskset -c "$CORE" "$test" $CFLAGS $args "$SERVER_IP" > "$logfile" 2>&1 || echo "[rdma] FAILED: $logfile"
  wait "$spid" || true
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
  done
  for q in $PARALLEL; do
    echo "[rdma] rep $rep qps $q"
    pair ib_write_bw "-s 65536 -q $q -D $DURATION --report_gbits --cpu_util" \
        "$out/rdma__ib_write_bw__q${q}__r${rep}.log"
  done
done
echo "[rdma] done"
