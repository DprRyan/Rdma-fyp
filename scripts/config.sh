# Shared settings. Any value can be overridden from the environment,
# e.g. REPS=10 ./run_all.sh

: "${REPO_DIR:=/local/repository}"
: "${SERVER_HOST:=node1}"          # ssh target for the server side
: "${SERVER_IP:=10.10.1.2}"        # server's experiment-LAN address (set in profile.py);
                                   # preflight.sh verifies it really is on the server
# Local experiment address: derived from the kernel's route to the server,
# not hard-coded. preflight.sh checks it is not the control network.
if [ -z "${CLIENT_IP:-}" ]; then
  CLIENT_IP=$(ip -o route get "$SERVER_IP" 2>/dev/null \
      | awk '{for (i=1;i<=NF;i++) if ($i=="src") print $(i+1)}')
fi

: "${SIZES:=64 256 1024 4096 16384 65536 262144 1048576}"   # bytes
: "${REPS:=5}"                     # repetitions per data point
: "${DURATION:=10}"                # seconds, for duration-based tests
: "${LAT_ITERS:=10000}"            # iterations for RDMA latency tests
: "${CORE:=2}"                     # CPU core to pin benchmark processes to
: "${PARALLEL:=1 2 4 8 16}"        # TCP streams / RDMA QPs for scalability

: "${RDMA_LAT_TESTS:=ib_send_lat ib_write_lat ib_read_lat}"
: "${RDMA_BW_TESTS:=ib_send_bw ib_write_bw ib_read_bw}"
: "${RDMA_TCP_PORT:=18515}"        # perftest's out-of-band TCP port (its -p flag)
