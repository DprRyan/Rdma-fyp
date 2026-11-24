"""Bare-metal nodes on a private LAN for a TCP/IP vs RDMA (RoCE) comparison.

Instructions:
Wait until /local/setup-done exists on every node (setup log: /tmp/setup.log).
Then, from your laptop: `ssh -A <you>@<node0-host>` and run
`/local/repository/scripts/run_all.sh --quick` as a smoke test,
then `/local/repository/scripts/run_all.sh` for the full sweep.
"""

import geni.portal as portal
import geni.rspec.pg as pg

pc = portal.Context()

pc.defineParameter(
    "hwtype", "Hardware type", portal.ParameterType.STRING, "c6525-100g",
    [
        ("c6525-100g", "c6525-100g (Utah, 100GbE ConnectX-5, RoCE)"),
        ("xl170", "xl170 (Utah, 25GbE Mellanox, RoCE)"),
        ("c6525-25g", "c6525-25g (Utah, 25GbE Mellanox, RoCE)"),
        ("d6515", "d6515 (Utah, 100GbE Mellanox, RoCE)"),
    ],
    longDescription="Both nodes get the same type so the NICs and CPUs match. "
                    "Confirm the NIC on the CloudLab hardware page and with "
                    "inventory.sh; the methodology follows the node actually used.")
pc.defineParameter(
    "nodes", "Number of nodes", portal.ParameterType.INTEGER, 2,
    longDescription="2 is enough for point-to-point tests; more for scalability work.")

params = pc.bindParameters()
if params.nodes < 2:
    pc.reportError(portal.ParameterError("Need at least 2 nodes.", ["nodes"]))
pc.verifyParameters()

request = pc.makeRequestRSpec()
lan = request.LAN("lan")

for i in range(params.nodes):
    node = request.RawPC("node%d" % i)
    node.hardware_type = params.hwtype
    node.disk_image = "urn:publicid:IDN+emulab.net+image+emulab-ops//UBUNTU22-64-STD"
    iface = node.addInterface("if0")
    iface.addAddress(pg.IPv4Address("10.10.1.%d" % (i + 1), "255.255.255.0"))
    lan.addInterface(iface)
    node.addService(pg.Execute(
        shell="bash",
        command="sudo bash /local/repository/setup.sh > /tmp/setup.log 2>&1"))

pc.printRequestRSpec(request)
