#!/usr/bin/env python3
"""Orquestrador Mininet (fctmain.py) para os Experimentos 1 (FCT) e 2 (Falhas)."""

import argparse
import csv
from functools import partial
import os
import subprocess
import time

from mininet.link import TCLink
from mininet.log import info, setLogLevel
from mininet.net import Mininet
from mininet.node import OVSKernelSwitch, RemoteController

from topologies import TOPOS

SIZE = "5M"       # Bloco fixo de dados por fluxo Iperf
BW = 10           # Largura de banda dos enlaces (Mbps)
FAIL_DELAY = 12   # Segundos após o início do estresse para derrubar o enlace no Exp 2
FAILURE_LINKS = {"torus": ("s4", "s5"), "spineleaf": ("s3", "s1")}


def save_result(topo, routing, exp, fct_seconds, fail_epoch=""):
    """Salva o FCT e o timestamp da falha (Exp 2) em logs/fct_results.csv."""
    os.makedirs("logs", exist_ok=True)
    path = os.path.join("logs", "fct_results.csv")
    exists = os.path.isfile(path)
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if not exists:
            w.writerow(["topology", "routing", "exp", "fct_seconds", "fail_epoch"])
        w.writerow([topo, routing, exp, f"{fct_seconds:.4f}", f"{fail_epoch:.3f}" if fail_epoch else ""])
    info(f"*** [FCT] Total: {fct_seconds:.2f}s (salvo em {path})\n")


def run_experiment(topo, routing, exp):
    # 1. Inicialização: instancia a topologia com enlaces de 10 Mbps e desabilita IPv6
    sw = partial(OVSKernelSwitch, protocols="OpenFlow13")
    net = Mininet(topo=TOPOS[topo](), controller=None, switch=sw, link=partial(TCLink, bw=BW), autoSetMacs=False)
    net.addController("c0", controller=RemoteController, ip="127.0.0.1", port=6633)
    net.start()

    for node in net.hosts + net.switches:
        node.cmd("sysctl -w net.ipv6.conf.all.disable_ipv6=1 net.ipv6.conf.default.disable_ipv6=1")

    time.sleep(3)
    for h in net.hosts:
        h.cmd(f"arping -U -c 1 -I {h.defaultIntf().name} {h.IP()}")
        time.sleep(0.1)

    bwm_proc = None
    try:
        # 2. Descoberta: pingAll() para o controlador aprender todas as rotas
        info("*** Executando net.pingAll()...\n")
        net.pingAll()

        # 3. Monitoramento: inicia bwm-ng em background gravando CSV limpo
        os.makedirs("logs", exist_ok=True)
        bwm_log = f"logs/bwm_{topo}_{routing}_exp{exp}.csv"
        if os.path.exists(bwm_log):
            os.remove(bwm_log)
        bwm_proc = subprocess.Popen(
            ["bwm-ng", "-o", "csv", "-c", "0", "-t", "500", "-u", "bytes", "-T", "rate", "-F", bwm_log],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        time.sleep(1)

        # 4. Estresse (Iperf): sobe servidores e dispara fluxos todos-para-todos
        for h in net.hosts:
            h.cmd("iperf -s -p 5001 > /dev/null 2>&1 &")
        time.sleep(0.5)

        t_start = time.time()
        procs = [
            src.popen(["iperf", "-c", dst.IP(), "-p", "5001", "-n", SIZE], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            for src in net.hosts for dst in net.hosts if src != dst
        ]
        info(f"*** {len(procs)} fluxos Iperf iniciados (bloco={SIZE}, link={BW}Mbps).\n")

        # 5. Execução do Exp 1 (FCT) ou Exp 2 (queda intencional de enlace no meio do estresse)
        fail_epoch = ""
        if exp == 2:
            u, v = FAILURE_LINKS[topo]
            info(f"*** [EXP 2] Aguardando {FAIL_DELAY}s para derrubar {u} <-> {v}...\n")
            time.sleep(FAIL_DELAY)
            fail_epoch = time.time()
            info(f"*** [EXP 2] Derrubando enlace {u} <-> {v}!\n")
            net.configLinkStatus(u, v, "down")

        for p in procs:
            p.wait()
        fct = time.time() - t_start
        time.sleep(1.5)
        save_result(topo, routing, exp, fct, fail_epoch)
    finally:
        # 6. Finalização: encerra bwm-ng, mata processos Iperf e para o Mininet
        if bwm_proc and bwm_proc.poll() is None:
            bwm_proc.terminate()
            bwm_proc.wait()
        for h in net.hosts:
            h.cmd("killall -9 iperf 2>/dev/null || true")
        net.stop()


if __name__ == "__main__":
    setLogLevel("info")
    parser = argparse.ArgumentParser(description="Experimentos SDN Mininet (Parte 2).")
    parser.add_argument("--topology", required=True, choices=["torus", "spineleaf"])
    parser.add_argument("--routing", required=True, choices=["ospf", "ecmp"])
    parser.add_argument("--exp", type=int, required=True, choices=[1, 2])
    args = parser.parse_args()
    run_experiment(args.topology, args.routing, args.exp)
