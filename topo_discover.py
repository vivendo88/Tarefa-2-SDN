#!/usr/bin/env python3
"""Controlador SDN Ryu: Descoberta Dinâmica, Roteamento OSPF/ECMP e Tolerância a Falhas."""

import os
import sys
import networkx as nx

from ryu.base import app_manager
from ryu.controller import ofp_event
from ryu.controller.handler import CONFIG_DISPATCHER, MAIN_DISPATCHER, set_ev_cls
from ryu.lib.packet import arp, ether_types, ethernet, ipv4, packet
from ryu.ofproto import ofproto_v1_3
from ryu.topology import event
from ryu.topology.api import get_link, get_switch


def get_route_ecmp(switch_in, switch_out, paths):
    """Seleciona um entre os múltiplos menores caminhos (ECMP) por função hash."""
    if paths:
        hash_val = hash(switch_in + switch_out)
        choice = hash_val % len(paths)
        path = sorted(paths)[choice]
        return path
    return None


class TopoDiscover(app_manager.RyuApp):
    OFP_VERSIONS = [ofproto_v1_3.OFP_VERSION]
    ROUTING_COOKIE = 0x100

    def __init__(self, *args, **kwargs):
        super(TopoDiscover, self).__init__(*args, **kwargs)
        self.net = nx.DiGraph()     # Grafo direcionado da topologia (nós = DPIDs, arestas = enlaces)
        self.datapaths = {}         # {dpid: objeto_datapath}
        self.switch_ports = set()   # {(dpid, port_no)} das portas entre switches
        self.hosts = {}             # {ip: {'mac': mac, 'dpid': dpid, 'port': port}}
        self.routing_mode = os.environ.get("ROUTING_ALGO", "ospf").lower()
        self.logger.info("Controlador iniciado | Algoritmo: %s", self.routing_mode.upper())

    @set_ev_cls(ofp_event.EventOFPSwitchFeatures, CONFIG_DISPATCHER)
    def switch_features_handler(self, ev):
        """Registra o switch e instala a regra Table-Miss (prioridade 0)."""
        dp = ev.msg.datapath
        self.datapaths[dp.id] = dp
        ofp, parser = dp.ofproto, dp.ofproto_parser
        actions = [parser.OFPActionOutput(ofp.OFPP_CONTROLLER, ofp.OFPCML_NO_BUFFER)]
        inst = [parser.OFPInstructionActions(ofp.OFPIT_APPLY_ACTIONS, actions)]
        dp.send_msg(parser.OFPFlowMod(datapath=dp, priority=0, match=parser.OFPMatch(), instructions=inst))

    def _sync_topology_graph(self):
        """Reconstrói o grafo NetworkX (self.net) com os switches e enlaces ativos."""
        self.net = nx.DiGraph()
        for sw in get_switch(self, None):
            self.net.add_node(sw.dp.id)
        for link in get_link(self, None):
            s, d = link.src.dpid, link.dst.dpid
            sp, dp_port = link.src.port_no, link.dst.port_no
            self.switch_ports.update({(s, sp), (d, dp_port)})
            self.net.add_edge(s, d, src_port=sp, dst_port=dp_port)

    def _clear_routing_flows(self):
        """Remove os fluxos de roteamento (OFPFC_DELETE) para forçar recálculo de rotas."""
        for dp in list(self.datapaths.values()):
            ofp, parser = dp.ofproto, dp.ofproto_parser
            mod = parser.OFPFlowMod(
                datapath=dp, cookie=self.ROUTING_COOKIE, cookie_mask=0xFFFFFFFFFFFFFFFF,
                table_id=ofp.OFPTT_ALL, command=ofp.OFPFC_DELETE,
                out_port=ofp.OFPP_ANY, out_group=ofp.OFPP_ANY, match=parser.OFPMatch(),
            )
            dp.send_msg(mod)

    @set_ev_cls([event.EventSwitchEnter, event.EventLinkAdd])
    def _topology_change_handler(self, ev):
        self._sync_topology_graph()
        self.logger.info("Topologia atualizada: %d switches | %d enlaces", self.net.number_of_nodes(), self.net.number_of_edges())

    @set_ev_cls(ofp_event.EventOFPPortStatus, MAIN_DISPATCHER)
    def _port_status_handler(self, ev):
        """Reage imediatamente à queda/subida de porta, atualiza o grafo e limpa fluxos."""
        msg = ev.msg
        dp, ofp, port_no = msg.datapath, msg.datapath.ofproto, msg.desc.port_no
        is_down = (
            msg.reason == ofp.OFPPR_DELETE
            or bool(msg.desc.state & ofp.OFPPS_LINK_DOWN)
            or bool(msg.desc.config & ofp.OFPPC_PORT_DOWN)
        )

        if is_down and self.net.has_node(dp.id):
            for vizinho in list(self.net.successors(dp.id)):
                if self.net[dp.id][vizinho].get("src_port") == port_no:
                    self.net.remove_edges_from([e for e in [(dp.id, vizinho), (vizinho, dp.id)] if self.net.has_edge(*e)])
                    self.logger.warning("[FALHA] Enlace s%d <-> s%d caiu (porta %s). Limpando fluxos!", dp.id, vizinho, port_no)
                    self._clear_routing_flows()
                    break
        elif not is_down:
            self._sync_topology_graph()
            self._clear_routing_flows()

    def find_route(self, switch_in, switch_out, method):
        """Determina a rota entre dois switches usando OSPF ou ECMP."""
        if switch_in == switch_out:
            return [switch_in]
        try:
            if method == "ecmp":
                paths = list(nx.all_shortest_paths(self.net, switch_in, switch_out))
                return get_route_ecmp(switch_in, switch_out, paths)
            return nx.shortest_path(self.net, switch_in, switch_out)
        except (nx.NetworkXNoPath, nx.NodeNotFound):
            return None

    def add_flow(self, datapath, priority, match, actions):
        """Instala uma regra OpenFlow 1.3 no switch."""
        ofp, parser = datapath.ofproto, datapath.ofproto_parser
        inst = [parser.OFPInstructionActions(ofp.OFPIT_APPLY_ACTIONS, actions)]
        datapath.send_msg(parser.OFPFlowMod(
            datapath=datapath, cookie=self.ROUTING_COOKIE, priority=priority, match=match, instructions=inst,
        ))

    def install_path(self, path, src_ip, dst_ip):
        """Instala regras IPv4 e ARP em todos os switches do caminho calculado."""
        for i in reversed(range(len(path))):
            sw = path[i]
            dp = self.datapaths.get(sw)
            if not dp:
                continue
            out_port = self.net[sw][path[i + 1]]["src_port"] if i < len(path) - 1 else self.hosts[dst_ip]["port"]
            parser = dp.ofproto_parser
            actions = [parser.OFPActionOutput(out_port)]
            self.add_flow(dp, 10, parser.OFPMatch(eth_type=ether_types.ETH_TYPE_IP, ipv4_src=src_ip, ipv4_dst=dst_ip), actions)
            self.add_flow(dp, 10, parser.OFPMatch(eth_type=ether_types.ETH_TYPE_ARP, arp_spa=src_ip, arp_tpa=dst_ip), actions)

    def _flood_to_edge_ports(self, msg):
        """Envia ARP Request apenas pelas portas de borda (evita loops de broadcast)."""
        for sw in get_switch(self, None):
            dp, ofp, parser = sw.dp, sw.dp.ofproto, sw.dp.ofproto_parser
            actions = [
                parser.OFPActionOutput(p.port_no)
                for p in sw.ports
                if not p.is_reserved()
                and (dp.id, p.port_no) not in self.switch_ports
                and not (dp.id == msg.datapath.id and p.port_no == msg.match["in_port"])
            ]
            if actions:
                dp.send_msg(parser.OFPPacketOut(
                    datapath=dp, buffer_id=ofp.OFP_NO_BUFFER,
                    in_port=ofp.OFPP_CONTROLLER, actions=actions, data=msg.data,
                ))

    @set_ev_cls(ofp_event.EventOFPPacketIn, MAIN_DISPATCHER)
    def _packet_in_handler(self, ev):
        """Trata pacotes desconhecidos: aprende hosts, calcula rota e instala fluxos."""
        msg = ev.msg
        dp, ofp, parser = msg.datapath, msg.datapath.ofproto, msg.datapath.ofproto_parser
        in_port = msg.match["in_port"]
        pkt = packet.Packet(msg.data)
        eth = pkt.get_protocol(ethernet.ethernet)
        if not eth or eth.ethertype in (ether_types.ETH_TYPE_LLDP, ether_types.ETH_TYPE_IPV6):
            return

        arp_pkt, ip_pkt = pkt.get_protocol(arp.arp), pkt.get_protocol(ipv4.ipv4)
        if arp_pkt:
            src_ip, dst_ip, src_mac = arp_pkt.src_ip, arp_pkt.dst_ip, arp_pkt.src_mac
        elif ip_pkt:
            src_ip, dst_ip, src_mac = ip_pkt.src, ip_pkt.dst, eth.src
        else:
            return

        # Aprende host somente em portas de borda (não inter-switch)
        if src_ip not in self.hosts and src_ip != "0.0.0.0" and (dp.id, in_port) not in self.switch_ports:
            self.hosts[src_ip] = {"mac": src_mac, "dpid": dp.id, "port": in_port}
            self.logger.info("Host descoberto: %s (%s) -> s%s:%s", src_ip, src_mac, dp.id, in_port)
            self.print_full_topology()

        if arp_pkt and src_ip == dst_ip:
            return  # Gratuitous ARP

        if dst_ip not in self.hosts:
            if arp_pkt:
                self._flood_to_edge_ports(msg)
            return

        if src_ip not in self.hosts:
            return

        path = self.find_route(self.hosts[src_ip]["dpid"], self.hosts[dst_ip]["dpid"], self.routing_mode)
        if not path:
            return

        self.logger.info("[%s] %s -> %s | Rota: %s", self.routing_mode.upper(), src_ip, dst_ip, " -> ".join(f"s{s}" for s in path))
        self.install_path(path, src_ip, dst_ip)

        # Reprocessa o pacote atual na tabela do switch (já atualizada com a nova regra)
        if dp.id in path:
            dp.send_msg(parser.OFPPacketOut(
                datapath=dp, buffer_id=ofp.OFP_NO_BUFFER, in_port=in_port,
                actions=[parser.OFPActionOutput(ofp.OFPP_TABLE)], data=msg.data,
            ))

    def print_full_topology(self):
        self.logger.info("=== TOPOLOGIA (%s) | Switches: %s | Enlaces: %d | Hosts: %d ===",
                         self.routing_mode.upper(), sorted(self.net.nodes()), self.net.number_of_edges(), len(self.hosts))
        for u, v, d in sorted(self.net.edges(data=True)):
            self.logger.info("  Enlace: s%s:%s -> s%s:%s", u, d["src_port"], v, d["dst_port"])
        for ip, info in sorted(self.hosts.items()):
            self.logger.info("  Host %s (%s) -> s%s:%s", ip, info["mac"], info["dpid"], info["port"])


if __name__ == "__main__":
    import argparse
    from ryu.cmd.manager import main as ryu_main

    parser = argparse.ArgumentParser()
    parser.add_argument("--routing", choices=["ospf", "ecmp"], default="ospf")
    args, unknown = parser.parse_known_args()
    os.environ["ROUTING_ALGO"] = args.routing
    sys.argv = ["ryu-manager", "--observe-links", *unknown, os.path.abspath(__file__)]
    ryu_main()
