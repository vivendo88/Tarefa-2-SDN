# Guia Rápido de Entendimento do Projeto (Para Apresentação)

Este guia resume toda a solução da **Parte 2** em 4 etapas diretas, correspondendo exatamente aos **4 arquivos Python principais** do repositório.

---

## 1. Visão Macro (Os 4 Arquivos do Projeto)

| Arquivo | Responsabilidade | O que falar para a professora |
| :--- | :--- | :--- |
| `topo_discover.py` | **Plano de Controle (Ryu + NetworkX)** | Mantém o grafo direcionado `self.net`, calcula rotas OSPF/ECMP (`find_route`), instala regras OpenFlow 1.3 (`install_path`/`add_flow`) e trata queda de enlaces via `EventOFPPortStatus` + `OFPFC_DELETE`. |
| `topologies.py` | **Modelos de Topologia (Mininet)** | Define `TorusTopo` (grade 3x3 fechada em anel, 9 switches/hosts) e `SpineLeafTopo` (2 Spines `s1,s2` no núcleo e 6 Leafs `s3..s8` na borda com hosts `h3..h8`). |
| `fctmain.py` | **Orquestrador de Experimentos** | Recebe `--topology`, `--routing`, `--exp`; instancia links de 10 Mbps (`TCLink`), desabilita IPv6, roda `pingAll()`, liga `bwm-ng`, dispara `iperf` todos-para-todos (5MB), injeta falha no Exp 2 (`s4-s5` ou `s3-s1`) e grava o FCT. |
| `plot_results.py` | **Análise e Gráficos (Matplotlib)** | Lê os CSVs de `logs/` e gera os 8 gráficos de linha **Vazão vs. Tempo por switch** (marcando a queda do enlace no Exp 2) e o gráfico de barras de **FCT do Exp 1** em `graficos/`. |

*(Além deles, `run_test_battery.sh` apenas chama os 8 cenários em sequência e roda `plot_results.py` ao final).*

---

## 2. Pontos de Entrada (Entry Points)

1. **Controlador (`topo_discover.py`):**
   ```bash
   source .venv/bin/activate
   python3 topo_discover.py --routing ecmp   # define ROUTING_ALGO e sobe o ryu-manager --observe-links
   ```
   Dentro dele, existem apenas **4 handlers de eventos (`@set_ev_cls`)**:
   * `EventOFPSwitchFeatures` $\to$ instala a regra *Table-Miss* (prioridade 0).
   * `EventSwitchEnter` / `EventLinkAdd` $\to$ reconstrói o grafo `self.net` via LLDP.
   * `EventOFPPortStatus` $\to$ detecta queda de cabo na hora, remove a aresta do grafo e apaga fluxos com `OFPFC_DELETE`.
   * `EventOFPPacketIn` $\to$ aprende hosts, calcula rota e instala regras.

2. **Experimentos (`fctmain.py`):**
   ```bash
   sudo python3 fctmain.py --topology torus --routing ecmp --exp 2
   ```

---

## 3. Fluxo Completo de Ponta a Ponta (Exemplo de Apresentação)

### A. Fluxo normal (Host `h4` envia pacote para `h5`)
1. `h4` manda o pacote para o switch `s4`.
2. Como não há regra específica, `s4` aplica a regra **Table-Miss** (prioridade 0) e manda `EventOFPPacketIn` ao Ryu.
3. `_packet_in_handler()` lê o IP de origem e destino e chama `find_route(4, 5, method)`:
   * **OSPF:** `nx.shortest_path(self.net, 4, 5)` escolhe sempre o primeiro menor caminho.
   * **ECMP:** `nx.all_shortest_paths(self.net, 4, 5)` lista todos os menores caminhos empatados e `get_route_ecmp()` sorteia um de forma determinística com `hash(switch_in + switch_out) % len(paths)`.
4. `install_path()` chama `add_flow()` em cada switch do caminho (do destino para a origem), gravando regras de prioridade `10` com `cookie=0x100` para IPv4 e ARP.
5. O Ryu envia `OFPPacketOut` com `OFPP_TABLE` para o switch `s4` reprocessar aquele primeiro pacote usando a regra que acabou de ser gravada. Os pacotes seguintes passam direto pelo switch sem ir ao controlador.

### B. Fluxo de Tolerância a Falhas (Experimento 2: `net.configLinkStatus('s4', 's5', 'down')`)
1. O switch detecta a porta fisicamente `DOWN` e envia imediatamente `EventOFPPortStatus`.
2. `_port_status_handler()` encontra o vizinho conectado àquela porta no grafo `self.net` e remove as arestas `(4, 5)` e `(5, 4)`.
3. `_clear_routing_flows()` envia `OFPFlowMod(command=OFPFC_DELETE, cookie=0x100)` a todos os switches — apagando só as rotas antigas e preservando a regra *Table-Miss*.
4. O próximo pacote do `iperf` cai na *Table-Miss*, sobe ao Ryu via `PacketIn`, o `find_route()` calcula automaticamente um caminho alternativo no grafo atualizado e a vazão se recupera!

---

## 4. Como Rodar e Verificar Resultados

* **Bateria completa (8 cenários + todos os gráficos):**
  ```bash
  ./run_test_battery.sh
  ```
* **Arquivos gerados:**
  * Logs de vazão: `logs/bwm_<topo>_<routing>_exp<1|2>.csv`
  * Tabela de tempos FCT e timestamps de falha: `logs/fct_results.csv`
  * Gráficos prontos para o relatório PDF: `graficos/vazao_*.png` e `graficos/exp1_fct_comparacao.png`
