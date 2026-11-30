#!/usr/bin/env bash
# Executa a bateria completa dos 8 cenários da Parte 2 (2 topologias x 2 algoritmos x 2 experimentos)
# e gera automaticamente todos os gráficos acadêmicos em graficos/.
set -e

mkdir -p logs graficos
rm -f logs/fct_results.csv

cleanup() {
    sudo pkill -f topo_discover.py 2>/dev/null || true
    sudo pkill -f ryu-manager 2>/dev/null || true
    sudo killall -9 bwm-ng iperf 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "=========================================================="
echo " Validando permissão sudo e limpando processos antigos..."
echo "=========================================================="
sudo -v
cleanup

source .venv/bin/activate

TOPOLOGIAS=("torus" "spineleaf")
ALGORITMOS=("ospf" "ecmp")
EXPERIMENTOS=(1 2)

for topo in "${TOPOLOGIAS[@]}"; do
    for algo in "${ALGORITMOS[@]}"; do
        for exp in "${EXPERIMENTOS[@]}"; do
            ryu_log="logs/ryu_${topo}_${algo}_exp${exp}.log"
            mn_log="logs/mininet_${topo}_${algo}_exp${exp}.log"

            echo ""
            echo "=========================================================="
            echo " Cenário: Topologia=${topo} | Rota=${algo} | Exp=${exp}"
            echo "=========================================================="

            cleanup
            sudo mn -c > /dev/null 2>&1 || true
            sleep 1

            # Inicia o controlador Ryu em background
            python3 -u topo_discover.py --routing "${algo}" > "${ryu_log}" 2>&1 &
            RYU_PID=$!
            sleep 2

            # Executa o experimento no Mininet exibindo o progresso ao vivo e salvando o log
            sudo python3 -u fctmain.py --topology "${topo}" --routing "${algo}" --exp "${exp}" 2>&1 | tee "${mn_log}"

            # Encerra o controlador Ryu
            kill "${RYU_PID}" 2>/dev/null || true
            wait "${RYU_PID}" 2>/dev/null || true
            sleep 1

            echo " -> Log Ryu:     ${ryu_log}"
            echo " -> Log Mininet: ${mn_log}"
            echo " -> Log BWM-NG:  logs/bwm_${topo}_${algo}_exp${exp}.csv"
        done
    done
done

cleanup
sudo mn -c > /dev/null 2>&1 || true

echo ""
echo "=========================================================="
echo " Gerando gráficos acadêmicos (Matplotlib)..."
echo "=========================================================="
python3 plot_results.py

echo ""
echo "=========================================================="
echo " Bateria completa (8 cenários + gráficos) concluída!"
echo "=========================================================="
