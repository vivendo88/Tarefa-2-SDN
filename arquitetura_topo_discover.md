# Arquitetura e Fluxo do `topo_discover.py` (Versão Enxuta)

Este documento mapeia todos os métodos da versão final e enxuta do controlador [`topo_discover.py`](./topo_discover.py) para facilitar o estudo e a apresentação técnica.

---

## 1. Diagrama Mermaid da Arquitetura

```mermaid
flowchart TD
    subgraph B1["1. Inicializacao"]
        MAIN["__main__ (--routing ospf|ecmp)"] --> INIT["__init__()"]
    end

    subgraph B2["2. Handshake e Table-Miss"]
        EV_FEAT["EventOFPSwitchFeatures"] --> FEAT_H["switch_features_handler()"]
        FEAT_H --> TMISS["Regra Table-Miss (Prioridade 0)"]
    end

    subgraph B3["3. Topologia no NetworkX"]
        EV_TOPO["EventSwitchEnter / EventLinkAdd"] --> TOPO_H["_topology_change_handler()"]
        TOPO_H --> SYNC["_sync_topology_graph()"]
        SYNC --> GRAPH[("self.net (nx.DiGraph)")]
    end

    subgraph B4["4. Tolerancia a Falhas"]
        EV_PORT["EventOFPPortStatus"] --> PORT_H["_port_status_handler()"]
        PORT_H -- "Link DOWN" --> REM["Remove arestas de self.net"]
        PORT_H -- "Link UP" --> SYNC
        REM --> CLEAR["_clear_routing_flows() (OFPFC_DELETE)"]
    end

    subgraph B5["5. PacketIn, Roteamento e Fluxos"]
        EV_PKT["EventOFPPacketIn"] --> PKT_H["_packet_in_handler()"]
        PKT_H --> HOST["Aprende host em self.hosts (porta de borda)"]
        HOST --> DST{"Destino conhecido?"}
        DST -- "Nao (ARP)" --> FLOOD["_flood_to_edge_ports()"]
        DST -- "Sim" --> FIND["find_route(sw_in, sw_out, method)"]
        GRAPH -.-> FIND
        FIND -- "ospf" --> OSPF["nx.shortest_path()"]
        FIND -- "ecmp" --> ECMP["nx.all_shortest_paths() + get_route_ecmp()"]
        OSPF --> INST["install_path() -> add_flow()"]
        ECMP --> INST
        INST --> TABLE["OFPPacketOut -> OFPP_TABLE"]
    end
```

---

## 2. Resumo dos Atributos e Métodos (`TopoDiscover`)

### Atributos em Memória (apenas 5!)
1. `self.net` (`nx.DiGraph`): Grafo direcionado da topologia (nós = switches, arestas = enlaces com `src_port`).
2. `self.datapaths` (`dict`): Canal OpenFlow de cada switch `{dpid: datapath}`.
3. `self.switch_ports` (`set`): Portas que ligam switch a switch `{(dpid, port_no)}` (usado para identificar portas de borda e evitar loops).
4. `self.hosts` (`dict`): Tabela de hosts descobertos `{ip: {'mac', 'dpid', 'port'}}`.
5. `self.routing_mode` (`str`): `"ospf"` ou `"ecmp"`, lido de `ROUTING_ALGO`.

### Métodos (1 para cada requisito do trabalho)
* **`get_route_ecmp(switch_in, switch_out, paths)`**: Função do enunciado que aplica `hash(switch_in + switch_out) % len(paths)` sobre `sorted(paths)`.
* **`switch_features_handler(ev)`**: Registra o switch em `self.datapaths` e instala a regra **Table-Miss** (prioridade `0`), enviando pacotes desconhecidos ao controlador.
* **`_sync_topology_graph()`** (chamado por `_topology_change_handler`): Usa `get_switch()` e `get_link()` do Ryu para reconstruir o grafo `self.net` e registrar as portas inter-switch.
* **`_port_status_handler(ev)`**: Reage imediatamente ao evento OpenFlow `EventOFPPortStatus`. Quando uma porta cai (`OFPPR_DELETE`, `OFPPS_LINK_DOWN` ou `OFPPC_PORT_DOWN`), remove o enlace do grafo `self.net` e chama `_clear_routing_flows()`.
* **`_clear_routing_flows()`**: Envia `OFPFlowMod` com `OFPFC_DELETE` e `cookie=0x100` para todos os switches, apagando rotas antigas sem tocar na regra *Table-Miss*.
* **`find_route(switch_in, switch_out, method)`**: Calcula o menor caminho com `nx.shortest_path` (OSPF) ou todos os menores caminhos com `nx.all_shortest_paths` + `get_route_ecmp` (ECMP).
* **`add_flow(...)`** e **`install_path(path, src_ip, dst_ip)`**: Percorre o caminho do destino à origem e instala as regras de prioridade `10` (IPv4 e ARP) em cada switch.
* **`_flood_to_edge_ports(msg)`**: Envia ARP Request apenas pelas portas de borda (conectadas a hosts), evitando *broadcast storms* em topologias com ciclos.
* **`_packet_in_handler(ev)`**: Ignora LLDP/IPv6, aprende hosts novos em portas de borda, resolve a rota com `find_route()`, instala fluxos com `install_path()` e devolve o pacote ao switch via `OFPP_TABLE` para ser encaminhado pela regra recém-instalada.
* **`print_full_topology()`**: Imprime nós, arestas e hosts descobertos no log.
