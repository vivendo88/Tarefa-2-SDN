"""Definições das topologias da Parte 2: Torus 3x3 e Spine-Leaf."""

from mininet.topo import Topo


def _add_switch_and_host(topo, idx, with_host=True):
    """Cria um switch s<idx> e, opcionalmente, seu host h<idx> conectado a ele."""
    sw = topo.addSwitch(f"s{idx}", dpid=f"{idx:016x}")
    if with_host:
        host = topo.addHost(f"h{idx}", ip=f"10.0.0.{idx}/24", mac=f"00:00:00:00:00:{idx:02x}")
        topo.addLink(host, sw)
    return sw


class TorusTopo(Topo):
    """Malha 2D Torus 3x3: 9 switches e 9 hosts com bordas fechadas em anel."""

    def build(self):
        sw = {f"s{i}": _add_switch_and_host(self, i, with_host=True) for i in range(1, 10)}
        links = [
            ("s1", "s2"), ("s2", "s3"), ("s3", "s1"),
            ("s4", "s5"), ("s5", "s6"), ("s6", "s4"),
            ("s7", "s8"), ("s8", "s9"), ("s9", "s7"),
            ("s1", "s4"), ("s4", "s7"), ("s7", "s1"),
            ("s2", "s5"), ("s5", "s8"), ("s8", "s2"),
            ("s3", "s6"), ("s6", "s9"), ("s9", "s3"),
        ]
        for u, v in links:
            self.addLink(sw[u], sw[v])


class SpineLeafTopo(Topo):
    """Datacenter Spine-Leaf: 2 Spines (s1, s2) e 6 Leafs (s3..s8) com hosts h3..h8."""

    def build(self):
        sw = {f"s{i}": _add_switch_and_host(self, i, with_host=(i >= 3)) for i in range(1, 9)}
        for leaf in range(3, 9):
            for spine in (1, 2):
                self.addLink(sw[f"s{leaf}"], sw[f"s{spine}"])


TOPOS = {"torus": TorusTopo, "spineleaf": SpineLeafTopo}
