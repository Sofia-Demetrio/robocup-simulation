#!/bin/bash
# uso: ./testes_colega.sh C D E F G     (N=60 partidas por variante)
cd "$(dirname "$0")"
N=${N:-60}
ARQ=helios-base/src/player/strategy.cpp
LOG=resultados_noite.txt
params() { case $1 in
  A) echo "10.5 3 1";;
  B) echo "9 2 1";;
  C) echo "10.5 3 0";;
  D) echo "12 4 1";;
  E) echo "10.5 3 1 12 -30";;
  F) echo "10.5 3 1 12 -25";;
  G) echo "9 2 1 12 -30";;
  BASE) echo "-";;
  *) echo "";; esac; }
for V in "$@"; do
  P=$(params $V)
  [ -z "$P" ] && { echo "variante $V nao existe"; continue; }
  git checkout -- $ARQ
  if [ "$P" != "-" ]; then python3 patch_cruz_var.py $ARQ $P || continue; fi
  if ! ( cd helios-base && make > /tmp/make_$V.log 2>&1 ); then
    echo "$V: ERRO de compilacao (veja /tmp/make_$V.log)" | tee -a $LOG; continue
  fi
  echo "=== $V ($P) inicio $(date +%H:%M) ===" | tee -a $LOG
  ./rodar_ita.sh $N 3 | tee /tmp/saida_$V.txt
  grep -E "Partidas:|Gols feitos|Media" /tmp/saida_$V.txt | sed "s/^/$V  /" >> $LOG
done
git checkout -- $ARQ
( cd helios-base && make > /dev/null 2>&1 )
echo "=== FIM: codigo voltou para a versao atual ==="
cat $LOG
