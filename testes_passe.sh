#!/bin/bash
# uso: ./testes_passe.sh P1 P2 P3 P4 P5          (60 partidas cada)
#      SO_COMPILAR=1 ./testes_passe.sh P1 P3     (so confere se compila)
cd "$(dirname "$0")"
N=${N:-60}
PD=helios-base/src/player
ARQS="$PD/planner/actgen_self_pass.cpp $PD/sample_field_evaluator.cpp"
LOG=resultados_passe.txt
params() { case $1 in
  P1) echo "selfpass 0";;
  P2) echo "selfpass 25";;
  P3) echo "pressao 25 4 5";;
  P4) echo "selfpass 0 pressao 25 4 5";;
  P5) echo "pressao 25 6 3";;
  BASE) echo "-";;
  *) echo "";; esac; }
for V in "$@"; do
  P=$(params $V)
  [ -z "$P" ] && { echo "variante $V nao existe"; continue; }
  git checkout -- $ARQS
  if [ "$P" != "-" ]; then python3 patch_passe.py $PD $P || { echo "$V: ERRO no patch" | tee -a $LOG; continue; }; fi
  if ! ( cd helios-base && make > /tmp/make_$V.log 2>&1 ); then
    echo "$V: ERRO de compilacao (veja /tmp/make_$V.log)" | tee -a $LOG; continue
  fi
  if [ -n "$SO_COMPILAR" ]; then echo "$V: compilou OK"; continue; fi
  echo "=== $V ($P) inicio $(date +%H:%M) ===" | tee -a $LOG
  ./rodar_ita.sh $N 3 | tee /tmp/saida_$V.txt
  grep -E "Partidas:|Gols feitos|Media" /tmp/saida_$V.txt | sed "s/^/$V  /" >> $LOG
done
git checkout -- $ARQS
( cd helios-base && make > /dev/null 2>&1 )
echo "=== FIM: codigo voltou para a versao atual ==="
[ -f $LOG ] && cat $LOG
