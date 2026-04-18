#!/usr/bin/env python3
"""
SDN Path Tracing Tool — Query CLI
===================================
A simple CLI to query the Ryu REST API and display path traces.

Usage:
    python3 query_paths.py                        # Show all paths
    python3 query_paths.py --flows                # Show installed flows
    python3 query_paths.py --mactable             # Show MAC learning table
    python3 query_paths.py --trace 10.0.0.1 10.0.0.3  # Trace specific flow
    python3 query_paths.py --watch                # Live refresh every 2s
"""

import argparse
import json
import sys
import time
import urllib.request
import urllib.error
from datetime import datetime

BASE_URL = "http://127.0.0.1:8080/pathtrace"

# ANSI colors
G  = "\033[92m"   # green
Y  = "\033[93m"   # yellow
B  = "\033[94m"   # blue
R  = "\033[91m"   # red
C  = "\033[96m"   # cyan
W  = "\033[97m"   # white bold
RST = "\033[0m"

HEADER = f"""
{B}╔══════════════════════════════════════════════════════╗
║       SDN Path Tracing Tool  —  Query Interface      ║
║       UE24CS252B  |  Orange Problem #20              ║
╚══════════════════════════════════════════════════════╝{RST}
"""


def fetch(endpoint):
    url = f"{BASE_URL}/{endpoint}"
    try:
        with urllib.request.urlopen(url, timeout=3) as resp:
            return json.loads(resp.read())
    except urllib.error.URLError as e:
        print(f"{R}[ERROR] Cannot reach Ryu REST API at {url}{RST}")
        print(f"        Make sure the controller is running: ryu-manager path_tracer_controller.py")
        sys.exit(1)


def print_paths(paths):
    if not paths:
        print(f"{Y}No path records yet. Generate traffic with 'pingall' or 'ping'.{RST}")
        return
    print(f"\n{W}{'─'*72}{RST}")
    print(f"{C}{'#':<4} {'Time':<21} {'Src IP/MAC':<18} {'Dst IP/MAC':<18} {'dpid':<6} {'In':<5} {'Out':<8} {'Action'}{RST}")
    print(f"{W}{'─'*72}{RST}")
    for i, r in enumerate(paths, 1):
        src = r.get('src_ip') or r.get('src_mac', '?')
        dst = r.get('dst_ip') or r.get('dst_mac', '?')
        act = r.get('action', '?')
        color = G if act == 'FORWARD' else Y
        print(f"{color}{i:<4} {r.get('timestamp',''):<21} {src:<18} {dst:<18} "
              f"{r.get('dpid',''):<6} {r.get('in_port',''):<5} "
              f"{str(r.get('out_port','')):<8} {act}{RST}")
    print(f"{W}{'─'*72}{RST}")
    print(f"Total path records: {len(paths)}\n")


def print_flows(flows):
    if isinstance(flows, dict):
        for dpid, flow_list in flows.items():
            print(f"\n{B}Switch dpid={dpid} — {len(flow_list)} flows installed:{RST}")
            _print_flow_list(flow_list)
    else:
        _print_flow_list(flows)


def _print_flow_list(flow_list):
    if not flow_list:
        print(f"  {Y}No flows installed yet.{RST}")
        return
    print(f"  {C}{'Src IP':<16} {'Dst IP':<16} {'In':<5} {'Out':<6} {'Priority':<10} {'Timeout':<9} {'Time'}{RST}")
    print(f"  {'─'*68}")
    for f in flow_list:
        print(f"  {G}{f.get('src_ip','*'):<16} {f.get('dst_ip','*'):<16} "
              f"{f.get('in_port',''):<5} {f.get('out_port',''):<6} "
              f"{f.get('priority',''):<10} {f.get('idle_timeout',''):<9} "
              f"{f.get('timestamp','')}{RST}")


def print_mactable(table):
    print(f"\n{B}MAC Learning Table:{RST}")
    for dpid, mac_map in table.items():
        print(f"\n  {C}Switch dpid={dpid}:{RST}")
        for mac, port in mac_map.items():
            print(f"    {G}{mac}  →  port {port}{RST}")


def print_trace(src, dst, records):
    print(f"\n{B}Path Trace: {W}{src}{B} → {W}{dst}{RST}")
    if not records:
        print(f"{Y}No path records found for this flow. Try generating traffic first.{RST}")
        return
    print(f"\n  Found {len(records)} forwarding event(s):\n")
    for i, r in enumerate(records, 1):
        print(f"  {G}Step {i}:{RST}")
        print(f"    Switch dpid  : {r.get('dpid')}")
        print(f"    Ingress port : {r.get('in_port')}")
        print(f"    Egress port  : {r.get('out_port')}")
        print(f"    Action       : {r.get('action')}")
        print(f"    Time         : {r.get('timestamp')}")
        print()


def main():
    print(HEADER)

    parser = argparse.ArgumentParser(
        description='SDN Path Tracing Tool — Query CLI',
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument('--paths',    action='store_true', help='Show all path records (default)')
    parser.add_argument('--flows',    action='store_true', help='Show installed flow rules')
    parser.add_argument('--mactable', action='store_true', help='Show MAC learning table')
    parser.add_argument('--trace',    nargs=2, metavar=('SRC','DST'), help='Trace src→dst path')
    parser.add_argument('--watch',    action='store_true', help='Live refresh every 2s (paths)')
    args = parser.parse_args()

    if args.watch:
        print(f"{Y}Live mode — refreshing every 2s. Press Ctrl+C to stop.{RST}\n")
        try:
            while True:
                import os; os.system('clear')
                print(HEADER)
                print(f"  Refreshed at {datetime.now().strftime('%H:%M:%S')}\n")
                print_paths(fetch('paths'))
                time.sleep(2)
        except KeyboardInterrupt:
            print("\nStopped.")
    elif args.flows:
        print_flows(fetch('flows'))
    elif args.mactable:
        print_mactable(fetch('mactable'))
    elif args.trace:
        src, dst = args.trace
        records = fetch(f"trace/{src}/{dst}")
        print_trace(src, dst, records)
    else:
        # Default: show paths
        print_paths(fetch('paths'))


if __name__ == '__main__':
    main()
