# Trabalho SDN — Parte 2: Roteamento Dinâmico (OSPF/ECMP), Tolerância a Falhas e Análise de Desempenho

Solução enxuta e didática em **SDN** usando **Ryu (OpenFlow 1.3)**, **NetworkX**, **Mininet**, **Iperf**, **Bwm-ng** e **Matplotlib** para os Experimentos 1 (FCT) e 2 (Reação a Falhas) nas topologias **Torus 3x3** e **Spine-Leaf**.

---

## Estrutura do Projeto (4 scripts principais)

- `topo_discover.py`: Controlador Ryu OpenFlow 1.3 com grafo direcionado `nx.DiGraph`, roteamento **OSPF** (`nx.shortest_path`) e **ECMP** (`nx.all_shortest_paths` + `get_route_ecmp`), `find_route()`, `install_path()`, `add_flow()` e tolerância imediata a falhas via `EventOFPPortStatus` + `OFPFC_DELETE`.
- `topologies.py`: Definições das topologias **Torus 3x3** (`torus`) e **Spine-Leaf** (`spineleaf`).
- `fctmain.py`: Script Mininet unificado que recebe `--topology`, `--routing` e `--exp`, executa IPv6 off, `pingAll()`, monitoramento `bwm-ng`, estresse `iperf` todos-para-todos (5MB em enlaces de 10 Mbps), queda de enlace no Experimento 2 (`s4-s5` no Torus; `s3-s1` no Spine-Leaf) e salva o FCT em `logs/fct_results.csv`.
- `plot_results.py`: Gera os 8 gráficos de linha **Vazão vs. Tempo** por switch (marcando o instante da falha no Exp 2) e o gráfico de barras **Comparação de FCT (Exp 1)** em `graficos/`.
- `run_test_battery.sh`: Executa automaticamente todas as 8 combinações (2 topologias × 2 métodos × 2 experimentos) e chama `plot_results.py` ao final.
- `install.sh` / `requirements.txt`: Instalação das dependências de sistema (`mininet`, `openvswitch`, `iperf`, `bwm-ng`) e ambiente virtual Python 3.9 (`.venv`).

---

## 1. Instalação

```bash
chmod +x install.sh run_test_battery.sh
./install.sh
```

---

## 2. Execução Individual (2 Terminais)

**Terminal 1 — Controlador Ryu:**
```bash
source .venv/bin/activate
python3 topo_discover.py --routing ecmp   # ou ospf
```

**Terminal 2 — Mininet (`fctmain.py`):**
```bash
# Experimento 1 (FCT Clássico)
sudo python3 fctmain.py --topology torus --routing ecmp --exp 1
sudo python3 fctmain.py --topology spineleaf --routing ospf --exp 1

# Experimento 2 (Reação a Falhas)
sudo python3 fctmain.py --topology torus --routing ecmp --exp 2
sudo python3 fctmain.py --topology spineleaf --routing ospf --exp 2
```

---

## 3. Bateria Completa (8 Cenários + Gráficos)

```bash
./run_test_battery.sh
```

Para regerar apenas os gráficos a partir de `logs/`:
```bash
source .venv/bin/activate
python3 plot_results.py
```
