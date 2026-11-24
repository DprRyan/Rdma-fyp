# RDMA bring-up log (COM3001)

## Methodology decision

The primary comparison uses RoCE because TCP and RDMA traverse the same Ethernet-based
experiment network and NIC class. Native InfiniBand/IPoIB is treated as optional
supplementary work because it would introduce a different network baseline (TCP over IPoIB
rather than TCP over Ethernet). Its availability (e.g. the Apt cluster) is to be verified
before any work depends on it.

## Bring-up record

| Field | Value |
|---|---|
| Date/time (UTC) | |
| CloudLab project | surrey-rdma-fyp |
| Experiment name and URL | |
| Site | |
| Node type, node names | |
| OS and kernel | (inventory.txt: OS, kernel) |
| CPU | (inventory.txt: CPU) |
| NIC model and firmware | (lspci, ethtool -i, ibv_devinfo fw_ver) |
| RDMA device and port | client: / server: |
| Link layer / transport | Ethernet → RoCE v2 / InfiniBand |
| Experiment interface and IPs | client: / server: |
| MTU (netdev / RDMA active_mtu) | |
| GID index and value | client: / server: |
| GID selection method | rdma link show + sysfs gid_attrs (RoCE v2, IPv4-mapped), cross-checked with ibv_devinfo -v |
| Commands executed | (commands.txt) |
| Result | success / failure + exact summary line |
| Experiment-path evidence | NIC RDMA counter deltas (bringup.txt) + Portstats screenshot |
| Evidence files copied off-node | |
| Problems and fixes | |
| Interpretation | confirms / does not yet confirm technical feasibility. One run is a feasibility result, not a performance result. |
| Next action | run_all.sh --quick |
