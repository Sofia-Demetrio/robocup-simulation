#!/bin/bash
# Roda varias partidas: seu time x adversario (ITAndroids), rapidas e em paralelo.
# Uso: ./rodar_partidas.sh [TOTAL] [AO_MESMO_TEMPO]
#   ex: ./rodar_partidas.sh 30      (30 partidas)
#       ./rodar_partidas.sh 30 3    (30 partidas, 3 por vez)
 
TOTAL=${1:-30}
NUCLEOS=$(nproc)
PARALELO=${2:-$(( NUCLEOS / 2 > 0 ? NUCLEOS / 2 : 1 ))}
 
MEU_TIME=$HOME/robocup-simulation/helios-base/src/start.sh
BASE=$HOME/itandroids/bin/start_porta.sh
NOME_MEU=RoboticaUFGD
NOME_BASE=ITAndroids
 
PASTA=$HOME/robocup-simulation/resultados/$(date +%Y%m%d-%H%M%S)
mkdir -p "$PASTA"
 
# garante que a configuracao do servidor ja existe (evita conflito entre servidores)
mkdir -p ~/.rcssserver
[ -f ~/.rcssserver/server.conf ] || timeout 3 rcssserver > /dev/null 2>&1
 
partida() {
    i=$1
    porta=$((6000 + i * 10))
    dir="$PASTA/partida_$(printf %02d "$i")"
    mkdir -p "$dir"
 
    # servidor rapido (synch_mode), comeca e termina sozinho (auto_mode),
    # sem prorrogacao nem penaltis (o jogo termina no tempo normal)
    timeout 1800 rcssserver \
        server::port=$porta \
        server::coach_port=$((porta + 1)) \
        server::olcoach_port=$((porta + 2)) \
        server::auto_mode=true \
        server::synch_mode=true \
        server::nr_extra_halfs=0 \
        server::penalty_shoot_outs=false \
        server::text_logging=false \
        server::game_log_dir="$dir" \
        server::text_log_dir="$dir" \
        > "$dir/servidor.txt" 2>&1 &
    srv=$!
    sleep 2
 
    # alterna o lado: nas partidas impares o seu time fica na esquerda
    if [ $((i % 2)) -eq 1 ]; then
        primeiro="$MEU_TIME -t $NOME_MEU"; segundo="$BASE -t $NOME_BASE"
    else
        primeiro="$BASE -t $NOME_BASE"; segundo="$MEU_TIME -t $NOME_MEU"
    fi
    $primeiro -p $porta > "$dir/time1.txt" 2>&1
    sleep 2
    $segundo  -p $porta > "$dir/time2.txt" 2>&1
 
    wait $srv
    # derruba os jogadores e tecnicos desta partida
    pkill -f -- "-p $porta " ; pkill -f -- "-p $((porta + 2)) " ; pkill -f -- "-P $((porta + 2)) "
    echo "Partida $i: $(cd "$dir" && ls *.rcg 2>/dev/null | grep -v incomplete | head -1)"
}
export -f partida
export PASTA MEU_TIME BASE NOME_MEU NOME_BASE
 
echo "Rodando $TOTAL partidas, $PARALELO ao mesmo tempo (seu PC tem $NUCLEOS nucleos)..."
echo "Resultados em: $PASTA"
seq 1 "$TOTAL" | xargs -P "$PARALELO" -I{} bash -c 'partida {}'
 
# ---------- resumo ----------
# Nome do arquivo: AAAAMMDDHHMMSS-TimeA_G-vs-TimeB_G.rcg
# (se houver penaltis: TimeA_G_P-vs-TimeB_G_P.rcg)
ls "$PASTA"/*/*.rcg 2>/dev/null | grep -v incomplete | xargs -n1 basename 2>/dev/null | \
awk -v eu="$NOME_MEU" '
function lado(s, r,   n, partes, k) {
    n = split(s, partes, "_")
    r["pen"] = -1
    if (n >= 3 && partes[n] ~ /^[0-9]+$/ && partes[n-1] ~ /^[0-9]+$/) {
        r["gols"] = partes[n-1]; r["pen"] = partes[n]; n -= 2
    } else {
        r["gols"] = partes[n]; n -= 1
    }
    r["nome"] = partes[1]
    for (k = 2; k <= n; k++) r["nome"] = r["nome"] "_" partes[k]
}
{
    sub(/\.rcg$/, ""); sub(/^[0-9]+-/, "")
    split($0, lados, "-vs-")
    lado(lados[1], A); lado(lados[2], B)
    if (A["nome"] == eu) { meu = A["gols"] + 0; adv = B["gols"] + 0 }
    else                 { meu = B["gols"] + 0; adv = A["gols"] + 0 }
    jogos++; gp += meu; gc += adv
    if (meu > adv) v++; else if (meu < adv) d++; else e++
}
END {
    print ""
    print "=========== RESUMO ==========="
    printf "Partidas: %d\n", jogos
    printf "Vitorias: %d | Empates: %d | Derrotas: %d\n", v, e, d
    printf "Gols feitos: %d | Gols sofridos: %d\n", gp, gc
    if (jogos > 0) printf "Media por jogo: %.2f x %.2f\n", gp/jogos, gc/jogos
    print "=============================="
}'
 