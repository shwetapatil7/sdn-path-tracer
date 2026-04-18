"""
SDN Path Tracing Tool - Ryu Controller
=======================================
Project: Orange Problem #20 - Path Tracing Tool
Course: UE24CS252B - Computer Networks
Controller: Ryu OpenFlow 1.3
Description:
    - Learns MAC-to-port mappings (Learning Switch)
    - Installs explicit flow rules per flow
    - Tracks and logs the forwarding path for each packet flow
    - Exposes a REST API for path queries
Usage:
    ryu-manager path_tracer_controller.py --observe-links
"""

from ryu.base import app_manager
from ryu.controller import ofp_event
from ryu.controller.handler import CONFIG_DISPATCHER, MAIN_DISPATCHER
from ryu.controller.handler import set_ev_cls
from ryu.ofproto import ofproto_v1_3
from ryu.lib.packet import packet, ethernet, ether_types, ipv4, tcp, udp
from ryu.app.wsgi import ControllerBase, WSGIApplication, route
from ryu.lib import dpid as dpid_lib
import json
import logging
from collections import defaultdict
import time

LOG = logging.getLogger('path_tracer')
LOG.setLevel(logging.DEBUG)

# Simple name for REST routing
PATH_TRACER_INSTANCE_NAME = 'path_tracer_api_app'


class PathTracerController(app_manager.RyuApp):
    """
    Learning Switch + Path Tracer Controller.

    For every new flow (packet_in), the controller:
      1. Learns the source MAC → ingress port mapping
      2. Looks up the destination MAC → egress port
      3. Installs a proactive flow rule on the switch
      4. Records the path entry: (src_mac, dst_mac, dpid, in_port, out_port, timestamp)
    """

    OFP_VERSIONS = [ofproto_v1_3.OFP_VERSION]
    _CONTEXTS = {'wsgi': WSGIApplication}

    def __init__(self, *args, **kwargs):
        super(PathTracerController, self).__init__(*args, **kwargs)

        # mac_to_port[dpid][mac] = port
        self.mac_to_port = defaultdict(dict)

        # path_log: list of path records
        # Each record: {src_mac, dst_mac, dpid, in_port, out_port, timestamp, src_ip, dst_ip}
        self.path_log = []

        # flow_table[dpid] = list of installed flow summaries
        self.flow_table = defaultdict(list)

        # Register REST API
        wsgi = kwargs['wsgi']
        wsgi.register(PathTracerRestAPI,
                      {PATH_TRACER_INSTANCE_NAME: self})

        self.logger.info("=== SDN Path Tracing Tool Started ===")
        self.logger.info("REST API available at http://localhost:8080/pathtrace/")

    # ------------------------------------------------------------------
    # OpenFlow Handshake: install table-miss flow entry
    # ------------------------------------------------------------------
    @set_ev_cls(ofp_event.EventOFPSwitchFeatures, CONFIG_DISPATCHER)
    def switch_features_handler(self, ev):
        datapath = ev.msg.datapath
        ofproto  = datapath.ofproto
        parser   = datapath.ofproto_parser

        # Table-miss: send all unmatched packets to controller
        match  = parser.OFPMatch()
        actions = [parser.OFPActionOutput(ofproto.OFPP_CONTROLLER,
                                          ofproto.OFPCML_NO_BUFFER)]
        self._add_flow(datapath, priority=0, match=match, actions=actions)
        self.logger.info("Switch %s connected — table-miss flow installed", datapath.id)

    # ------------------------------------------------------------------
    # Packet-In Handler: core learning + path tracing logic
    # ------------------------------------------------------------------
    @set_ev_cls(ofp_event.EventOFPPacketIn, MAIN_DISPATCHER)
    def packet_in_handler(self, ev):
        msg      = ev.msg
        datapath = msg.datapath
        ofproto  = datapath.ofproto
        parser   = datapath.ofproto_parser
        in_port  = msg.match['in_port']
        dpid     = datapath.id

        # Parse packet
        pkt = packet.Packet(msg.data)
        eth = pkt.get_protocols(ethernet.ethernet)[0]

        # Ignore LLDP
        if eth.ethertype == ether_types.ETH_TYPE_LLDP:
            return

        src_mac = eth.src
        dst_mac = eth.dst

        # --- Step 1: Learn source MAC ---
        self.mac_to_port[dpid][src_mac] = in_port
        self.logger.debug("LEARN  dpid=%s  src=%s  port=%s", dpid, src_mac, in_port)

        # --- Step 2: Determine output port ---
        if dst_mac in self.mac_to_port[dpid]:
            out_port = self.mac_to_port[dpid][dst_mac]
        else:
            out_port = ofproto.OFPP_FLOOD   # unknown dst → flood

        actions = [parser.OFPActionOutput(out_port)]

        # --- Step 3: Extract IP info if available ---
        src_ip, dst_ip, proto = None, None, None
        ip_pkt = pkt.get_protocol(ipv4.ipv4)
        if ip_pkt:
            src_ip = ip_pkt.src
            dst_ip = ip_pkt.dst
            proto  = ip_pkt.proto

        # --- Step 4: Install proactive flow rule (only for unicast) ---
        if out_port != ofproto.OFPP_FLOOD:
            if ip_pkt:
                match = parser.OFPMatch(
                    in_port=in_port,
                    eth_dst=dst_mac,
                    eth_src=src_mac,
                    eth_type=ether_types.ETH_TYPE_IP,
                    ipv4_src=src_ip,
                    ipv4_dst=dst_ip
                )
            else:
                match = parser.OFPMatch(
                    in_port=in_port,
                    eth_dst=dst_mac,
                    eth_src=src_mac
                )

            # Install flow with idle timeout
            if msg.buffer_id != ofproto.OFP_NO_BUFFER:
                self._add_flow(datapath, priority=10, match=match,
                               actions=actions, idle_timeout=30,
                               buffer_id=msg.buffer_id)
            else:
                self._add_flow(datapath, priority=10, match=match,
                               actions=actions, idle_timeout=30)

            # Record in flow_table summary
            flow_entry = {
                'dpid'     : dpid,
                'src_mac'  : src_mac,
                'dst_mac'  : dst_mac,
                'src_ip'   : src_ip,
                'dst_ip'   : dst_ip,
                'in_port'  : in_port,
                'out_port' : out_port,
                'priority' : 10,
                'idle_timeout': 30,
                'timestamp': time.strftime('%H:%M:%S')
            }
            self.flow_table[dpid].append(flow_entry)
            self.logger.info(
                "FLOW   dpid=%s  %s->%s  port %s->%s",
                dpid, src_mac, dst_mac, in_port, out_port
            )

        # --- Step 5: Record path trace entry ---
        path_record = {
            'timestamp': time.strftime('%Y-%m-%d %H:%M:%S'),
            'dpid'     : dpid,
            'src_mac'  : src_mac,
            'dst_mac'  : dst_mac,
            'src_ip'   : src_ip,
            'dst_ip'   : dst_ip,
            'in_port'  : in_port,
            'out_port' : out_port if out_port != ofproto.OFPP_FLOOD else 'FLOOD',
            'proto'    : proto,
            'action'   : 'FORWARD' if out_port != ofproto.OFPP_FLOOD else 'FLOOD'
        }
        self.path_log.append(path_record)
        self.logger.info(
            "PATH   %s → %s  via dpid=%s  port %s→%s  [%s]",
            src_ip or src_mac,
            dst_ip or dst_mac,
            dpid, in_port,
            path_record['out_port'],
            path_record['action']
        )

        # --- Step 6: Send packet out ---
        if msg.buffer_id == ofproto.OFP_NO_BUFFER:
            data = msg.data
        else:
            data = None

        out = parser.OFPPacketOut(
            datapath=datapath,
            buffer_id=msg.buffer_id,
            in_port=in_port,
            actions=actions,
            data=data
        )
        datapath.send_msg(out)

    # ------------------------------------------------------------------
    # Helper: add a flow entry to the switch
    # ------------------------------------------------------------------
    def _add_flow(self, datapath, priority, match, actions,
                  idle_timeout=0, hard_timeout=0, buffer_id=None):
        ofproto = datapath.ofproto
        parser  = datapath.ofproto_parser

        inst = [parser.OFPInstructionActions(
            ofproto.OFPIT_APPLY_ACTIONS, actions
        )]

        kwargs = dict(
            datapath=datapath,
            priority=priority,
            match=match,
            instructions=inst,
            idle_timeout=idle_timeout,
            hard_timeout=hard_timeout
        )
        if buffer_id and buffer_id != ofproto.OFP_NO_BUFFER:
            kwargs['buffer_id'] = buffer_id

        mod = parser.OFPFlowMod(**kwargs)
        datapath.send_msg(mod)

    # ------------------------------------------------------------------
    # Public helpers (used by REST API)
    # ------------------------------------------------------------------
    def get_path_log(self):
        return list(self.path_log)

    def get_flow_table(self, dpid=None):
        if dpid:
            return list(self.flow_table.get(int(dpid), []))
        # Return all
        result = {}
        for d, flows in self.flow_table.items():
            result[str(d)] = flows
        return result

    def get_mac_table(self):
        result = {}
        for dpid, mac_map in self.mac_to_port.items():
            result[str(dpid)] = {mac: port for mac, port in mac_map.items()}
        return result

    def trace_path(self, src, dst):
        """
        Return all path records matching src→dst (by IP or MAC).
        """
        matches = []
        for rec in self.path_log:
            if ((rec['src_mac'] == src or rec['src_ip'] == src) and
                    (rec['dst_mac'] == dst or rec['dst_ip'] == dst)):
                matches.append(rec)
        return matches


# ----------------------------------------------------------------------
# REST API Controller
# ----------------------------------------------------------------------
class PathTracerRestAPI(ControllerBase):
    """
    Endpoints:
      GET /pathtrace/paths              → full path log
      GET /pathtrace/flows              → all installed flows
      GET /pathtrace/flows/<dpid>       → flows for one switch
      GET /pathtrace/mactable           → MAC learning table
      GET /pathtrace/trace/<src>/<dst>  → trace src→dst path
    """

    def __init__(self, req, link, data, **config):
        super(PathTracerRestAPI, self).__init__(req, link, data, **config)
        self.app = data[PATH_TRACER_INSTANCE_NAME]

    @route('pathtrace', '/pathtrace/paths', methods=['GET'])
    def get_paths(self, req, **kwargs):
        body = json.dumps(self.app.get_path_log(), indent=2)
        return self._ok(body)

    @route('pathtrace', '/pathtrace/flows', methods=['GET'])
    def get_all_flows(self, req, **kwargs):
        body = json.dumps(self.app.get_flow_table(), indent=2)
        return self._ok(body)

    @route('pathtrace', '/pathtrace/flows/{dpid}', methods=['GET'])
    def get_switch_flows(self, req, **kwargs):
        body = json.dumps(self.app.get_flow_table(kwargs['dpid']), indent=2)
        return self._ok(body)

    @route('pathtrace', '/pathtrace/mactable', methods=['GET'])
    def get_mac_table(self, req, **kwargs):
        body = json.dumps(self.app.get_mac_table(), indent=2)
        return self._ok(body)

    @route('pathtrace', '/pathtrace/trace/{src}/{dst}', methods=['GET'])
    def trace(self, req, **kwargs):
        result = self.app.trace_path(kwargs['src'], kwargs['dst'])
        body   = json.dumps(result, indent=2)
        return self._ok(body)

    def _ok(self, body):
        from webob import Response
        return Response(content_type='application/json', body=body)
