#!/usr/bin/env python3
"""Gera os gráficos da Parte 2: Vazão vs. Tempo por switch (Exp 1 e 2) e Barras de FCT (Exp 1)."""

from collections import defaultdict
import csv
import os
import re

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

LOGS_DIR = "logs"
OUT_DIR = "graficos"
IFACE_RE = re.compile(r"^(s\d+)-eth\d+$")
FAILURE_LABELS = {"torus": "s4 <-> s5", "spineleaf": "s3 <-> s1"}


def load_fct_results():
    """Carrega os resultados de logs/fct_results.csv."""
    path = os.path.join(LOGS_DIR, "fct_results.csv")
    results = {}
    if not os.path.isfile(path):
        return results
    with open(path, "r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            key = (row["topology"], row["routing"], int(row["exp"]))
            results[key] = {
                "fct": float(row["fct_seconds"]),
                "fail_epoch": float(row["fail_epoch"]) if row.get("fail_epoch") else None,
            }
    return results


def parse_bwm_csv(csv_path):
    """Agrupa a vazão (bytes_out/s -> Mbps) por switch ao longo do tempo."""
    series = defaultdict(lambda: defaultdict(float))
    timestamps = []
    with open(csv_path, "r", encoding="utf-8") as f:
        for line in f:
            parts = line.strip().split(";")
            m = IFACE_RE.match(parts[1]) if len(parts) >= 5 else None
            if not m:
                continue
            ts = round(float(parts[0]) * 2) / 2
            bytes_out = float(parts[2])
            series[m.group(1)][ts] += (bytes_out * 8.0) / 1e6
            timestamps.append(ts)
    return (min(timestamps), series) if timestamps else (None, {})


def plot_throughput_graph(topo, routing, exp, meta=None):
    """Plota Vazão vs. Tempo com todos os switches no mesmo gráfico."""
    csv_path = os.path.join(LOGS_DIR, f"bwm_{topo}_{routing}_exp{exp}.csv")
    if not os.path.isfile(csv_path):
        return
    t0, series = parse_bwm_csv(csv_path)
    if not series:
        return

    plt.figure(figsize=(10, 5))
    for sw in sorted(series, key=lambda s: int(s[1:])):
        pts = sorted(series[sw].items())
        plt.plot([t - t0 for t, _ in pts], [mbps for _, mbps in pts], label=sw)

    if exp == 2 and meta and meta.get("fail_epoch"):
        t_fail = meta["fail_epoch"] - t0
        plt.axvline(t_fail, color="red", linestyle="--", label=f"Falha {FAILURE_LABELS[topo]} ({t_fail:.1f}s)")

    plt.title(f"Vazão vs. Tempo — {topo.upper()} | {routing.upper()} (Exp {exp})")
    plt.xlabel("Tempo (s)")
    plt.ylabel("Vazão (Mbps)")
    plt.grid(True, linestyle=":", alpha=0.6)
    plt.legend(ncol=3, fontsize=8)
    plt.tight_layout()
    plt.savefig(os.path.join(OUT_DIR, f"vazao_{topo}_{routing}_exp{exp}.png"), dpi=150)
    plt.close()


def plot_fct_bars(results):
    """Plota gráfico de barras comparando o FCT das 4 combinações do Experimento 1."""
    combos = [
        ("torus", "ospf", "Torus\nOSPF"),
        ("torus", "ecmp", "Torus\nECMP"),
        ("spineleaf", "ospf", "Spine-Leaf\nOSPF"),
        ("spineleaf", "ecmp", "Spine-Leaf\nECMP"),
    ]
    labels = [lbl for t, r, lbl in combos if (t, r, 1) in results]
    values = [results[(t, r, 1)]["fct"] for t, r, _ in combos if (t, r, 1) in results]
    if not values:
        return

    plt.figure(figsize=(8, 5))
    bars = plt.bar(labels, values, width=0.55)
    for bar, val in zip(bars, values):
        plt.text(bar.get_x() + bar.get_width() / 2, val + 0.3, f"{val:.2f}s", ha="center", va="bottom", fontweight="bold")

    plt.title("Experimento 1 — Comparação de FCT (Tempo Total de Conclusão)")
    plt.xlabel("Cenário (Topologia / Roteamento)")
    plt.ylabel("FCT (s)")
    plt.ylim(0, max(values) * 1.15)
    plt.grid(axis="y", linestyle=":", alpha=0.6)
    plt.tight_layout()
    plt.savefig(os.path.join(OUT_DIR, "exp1_fct_comparacao.png"), dpi=150)
    plt.close()


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    results = load_fct_results()
    for topo in ("torus", "spineleaf"):
        for routing in ("ospf", "ecmp"):
            for exp in (1, 2):
                plot_throughput_graph(topo, routing, exp, results.get((topo, routing, exp)))
    plot_fct_bars(results)
    print(f"[OK] Gráficos salvos em {OUT_DIR}/")


if __name__ == "__main__":
    main()
