#!/usr/bin/env python3
"""
SDN Path Tracing Tool — Mininet Topology
=========================================
Project: Orange Problem #20 - Path Tracing Tool
Course:  UE24CS252B - Computer Networks

Topology (Linear, 3 switches, 3 hosts):

    h1 ── s1 ── s2 ── s3 ── h3
               |
               h2

   h1: 10.0.0.1
   h2: 10.0.0.2
   h3: 10.0.0.3

Usage:
    sudo python3 topology.py

Then in Mininet CLI:
    pingall
    h1 ping -c 3 h3
    h2 iperf -s &
    h1 iperf -c h2 -t 5
"""

from mininet.net    import Mininet
from mininet.node   import RemoteController, OVSSwitch
from mininet.cli    import CLI
from mininet.log    import setLogLevel, info
from mininet.link   import TCLink


def build_topology():
    """Build and start the topology, then run demo tests."""

    setLogLevel('info')

    net = Mininet(
        controller=RemoteController,
        switch=OVSSwitch,
        link=TCLink,
        autoSetMacs=True
    )

    info('\n*** Adding Ryu remote controller\n')
    c0 = net.addController(
        'c0',
        controller=RemoteController,
        ip='127.0.0.1',
        port=6633
    )

    info('*** Adding switches\n')
    s1 = net.addSwitch('s1', protocols='OpenFlow13')
    s2 = net.addSwitch('s2', protocols='OpenFlow13')
    s3 = net.addSwitch('s3', protocols='OpenFlow13')

    info('*** Adding hosts\n')
    h1 = net.addHost('h1', ip='10.0.0.1/24')
    h2 = net.addHost('h2', ip='10.0.0.2/24')
    h3 = net.addHost('h3', ip='10.0.0.3/24')

    info('*** Adding links\n')
    # Host-to-switch links (10 Mbps)
    net.addLink(h1, s1, bw=10)
    net.addLink(h2, s2, bw=10)
    net.addLink(h3, s3, bw=10)

    # Switch-to-switch links (100 Mbps backbone)
    net.addLink(s1, s2, bw=100)
    net.addLink(s2, s3, bw=100)

    info('*** Starting network\n')
    net.build()
    c0.start()
    s1.start([c0])
    s2.start([c0])
    s3.start([c0])

    info('\n*** Network topology:\n')
    info('    h1(10.0.0.1) --- s1 --- s2 --- s3 --- h3(10.0.0.3)\n')
    info('                           |               \n')
    info('                     h2(10.0.0.2)          \n\n')

    info('*** Waiting for controller to be ready (3s)...\n')
    import time
    time.sleep(3)

    info('\n=== SCENARIO 1: Basic Connectivity (pingall) ===\n')
    net.pingAll()

    info('\n=== SCENARIO 2: Path Tracing - h1 to h3 (multi-hop) ===\n')
    info('Sending 5 pings from h1 to h3 (path: h1→s1→s2→s3→h3)\n')
    result = h1.cmd('ping -c 5 10.0.0.3')
    print(result)

    info('\n=== SCENARIO 3: Throughput Measurement (iperf) ===\n')
    info('Starting iperf server on h3...\n')
    h3.cmd('iperf -s -u &')
    import time; time.sleep(1)
    info('Running iperf client from h1 to h3 (5 seconds)...\n')
    result = h1.cmd('iperf -c 10.0.0.3 -u -b 5M -t 5')
    print(result)
    h3.cmd('kill %iperf')

    info('\n=== SCENARIO 4: Query Path Trace REST API ===\n')
    info('Fetching path log from Ryu REST API...\n')
    result = h1.cmd('curl -s http://127.0.0.1:8080/pathtrace/paths 2>/dev/null || echo "[REST API not available in this session]"')
    print(result[:1000])   # Print first 1000 chars

    info('\n=== SCENARIO 5: Flow Tables on all switches ===\n')
    for sw in [s1, s2, s3]:
        info(f'\nFlow table on {sw.name}:\n')
        print(sw.cmd('ovs-ofctl -O OpenFlow13 dump-flows ' + sw.name))

    info('\n*** Opening Mininet CLI (type "exit" to quit)\n')
    CLI(net)

    info('*** Stopping network\n')
    net.stop()


if __name__ == '__main__':
    build_topology()
