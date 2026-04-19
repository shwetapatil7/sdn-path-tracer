# SDN Path Tracing Tool


---

## Problem Statement

Design and implement an **SDN-based Path Tracing Tool** using Mininet and the Ryu OpenFlow 1.3 controller. The tool must:

- Track flow rules installed on each switch
- Identify the forwarding path a packet takes through the network
- Display the path (ingress switch, ports, egress switch) for any source→destination pair
- Demonstrate behavior across at least 2 test scenarios

---

## Architecture

```
  h1 (10.0.0.1) ─── s1 ─── s2 ─── s3 ─── h3 (10.0.0.3)
                            │
                      h2 (10.0.0.2)

  Controller: Ryu (OpenFlow 1.3)  │  REST API: localhost:8080
```

### How It Works

1. **Packet-In Event**: When a new flow arrives, the Ryu controller receives a `packet_in`.
2. **MAC Learning**: The controller records `src_mac → ingress_port` for that switch.
3. **Flow Rule Installation**: A proactive `match→action` flow rule is pushed to the switch (`OFPFlowMod`), with idle timeout of 30s.
4. **Path Logging**: Every forwarding decision is recorded: `(dpid, src, dst, in_port, out_port, timestamp)`.
5. **REST API**: Query any path, flow table, or MAC table via HTTP.

---

## File Structure

```
├── path_tracer_controller.py   # Ryu controller (core logic + REST API)
├── topology.py                 # Mininet topology (3 switches, 3 hosts)
├── query_paths.py              # CLI to query the REST API
└── README.md
```

---

## Setup & Execution

### Prerequisites

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install mininet -y
sudo apt install python3-pip -y
pip3 install ryu --break-system-packages
```

> If Ryu pip install fails: `pip3 install ryu eventlet==0.30.2`

### Step 1 — Start the Ryu Controller

Open **Terminal 1**:

```bash
ryu-manager path_tracer_controller.py --observe-links
```

Expected output:
```
=== SDN Path Tracing Tool Started ===
REST API available at http://localhost:8080/pathtrace/
```

### Step 2 — Start the Mininet Topology

Open **Terminal 2**:

```bash
sudo python3 topology.py
```

This creates the topology, runs automated test scenarios, and drops you into the Mininet CLI.

### Step 3 — Query the Path Tracer

Open **Terminal 3** (while network is running):

```bash
# Show all path records
python3 query_paths.py

# Show installed flow rules (all switches)
python3 query_paths.py --flows

# Show MAC learning table
python3 query_paths.py --mactable

# Trace specific flow: h1 → h3
python3 query_paths.py --trace 10.0.0.1 10.0.0.3

# Live refresh mode
python3 query_paths.py --watch
```

---

## Test Scenarios

### Scenario 1: Basic Connectivity (pingall)

```
mininet> pingall
```

**Expected**: All 3 hosts reach each other (0% packet loss). After this, flow rules are installed on all switches and path records are populated.
<img width="452" height="136" alt="image" src="https://github.com/user-attachments/assets/92dc22d0-a18f-4515-a176-93b2ba939ac7" />


### Scenario 2: Multi-hop Path Tracing (h1 → h3)

```
mininet> h1 ping -c 5 10.0.0.3
```

**Expected Path**: `h1 → s1 (port1→port2) → s2 (port1→port2) → s3 (port2→port1) → h3`

Query the trace:
```bash
python3 query_paths.py --trace 10.0.0.1 10.0.0.3
```
<img width="514" height="149" alt="image" src="https://github.com/user-attachments/assets/16e5ec35-be12-48d3-a9b0-26e0ec074faa" />

### Scenario 3: Throughput Measurement (iperf)

```
mininet> h3 iperf -s &
mininet> h1 iperf -c 10.0.0.3 -t 10
```

**Expected**: Reports bandwidth ≈ 9–10 Mbps (limited by the 10 Mbps host link).
<img width="720" height="321" alt="image" src="https://github.com/user-attachments/assets/7131cfd6-1a82-45ba-859e-9f6007613188" />

### Scenario 4: Flow Table Inspection

```bash
# From Mininet CLI:
mininet> sh ovs-ofctl -O OpenFlow13 dump-flows s1
mininet> sh ovs-ofctl -O OpenFlow13 dump-flows s2
```

**Expected**: Explicit match-action rules for each active flow (src_ip, dst_ip, in_port, actions=output:X).

<img width="726" height="245" alt="image" src="https://github.com/user-attachments/assets/a430bfbf-52b2-4bde-a481-88c9471c1435" />
<img width="725" height="380" alt="image" src="https://github.com/user-attachments/assets/fe28dbd1-c909-4819-89fc-85595d32ef1a" />
<img width="729" height="301" alt="image" src="https://github.com/user-attachments/assets/460ace80-a6fa-46cb-b393-c84b7de28b3c" />


---

## Expected Output Examples

### Path Log (`/pathtrace/paths`)

```json
[
  {
    "timestamp": "2025-04-18 10:23:01",
    "dpid": 1,
    "src_mac": "00:00:00:00:00:01",
    "dst_mac": "00:00:00:00:00:03",
    "src_ip": "10.0.0.1",
    "dst_ip": "10.0.0.3",
    "in_port": 1,
    "out_port": 2,
    "action": "FORWARD"
  }
]
```

### Flow Table (`/pathtrace/flows`)

```json
{
  "1": [
    {
      "dpid": 1,
      "src_ip": "10.0.0.1",
      "dst_ip": "10.0.0.3",
      "in_port": 1,
      "out_port": 2,
      "priority": 10,
      "idle_timeout": 30
    }
  ]
}
```

---

## SDN Concepts Demonstrated

| Concept | Implementation |
|---|---|
| Controller–Switch Interaction | Ryu handles `EventOFPSwitchFeatures` and `EventOFPPacketIn` |
| Flow Rule Design | `OFPMatch` (src_ip, dst_ip, in_port) + `OFPActionOutput` |
| Table-Miss Entry | Priority 0 rule sends all unknown packets to controller |
| Proactive Flow Installation | `OFPFlowMod` with priority 10 and idle_timeout=30s |
| Path Tracing | Per-event logging of (dpid, src, dst, in_port, out_port) |
| Observability | REST API + CLI query tool |

---

## Performance Observations

| Metric | Tool | Expected Value |
|---|---|---|
| RTT Latency (h1→h2) | `ping` | < 5ms (emulated) |
| RTT Latency (h1→h3) | `ping` | < 10ms (3 hops) |
| Throughput (h1→h3) | `iperf` | ~9 Mbps (10 Mbps link) |
| Flow table entries | `ovs-ofctl dump-flows` | 1 entry per unique flow |
| First-packet delay | Wireshark/Ryu log | Higher (controller lookup) |
| Subsequent packets | Wireshark | Lower (switch-forwarded) |

---

## Cleanup

```bash
# In Mininet CLI:
mininet> exit

# Clean up leftover state:
sudo mn -c
```

---

## References

1. Mininet Overview — https://mininet.org/overview/
2. Ryu SDN Framework — https://ryu.readthedocs.io/
3. OpenFlow 1.3 Specification — https://opennetworking.org/wp-content/uploads/2014/10/openflow-spec-v1.3.0.pdf
4. Ryu Simple Switch Example — https://github.com/faucetsdn/ryu/blob/master/ryu/app/simple_switch_13.py
5. Mininet Walkthrough — https://mininet.org/walkthrough/
6. OVS Flow Table — http://www.openvswitch.org/support/dist-docs/ovs-ofctl.8.txt
