import sys, os
# uso: patch_cruz_var.py ARQ Y_ZAG Y_OUTRO VOLANTE(1/0) [Y_MIN=18] [X_MAX=-30]
arq, yz, yo, vol = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4] == '1'
ymin = sys.argv[5] if len(sys.argv) > 5 else '18.0'
xmax = sys.argv[6] if len(sys.argv) > 6 else '-30.0'
s = open(arq, 'rb').read().decode()
nl = '\r\n' if '\r\n' in s else '\n'
if 'UFGD: guarda do cruzamento' in s:
    print('ja aplicado'); sys.exit(0)
viz = open(os.path.join(os.path.dirname(arq), 'bhv_basic_move.cpp'), 'rb').read().decode()
if 'opponentStep()' in viz:
    o, me, m = 'wm.interceptTable().opponentStep()', 'wm.interceptTable().selfStep()', 'wm.interceptTable().teammateStep()'
else:
    o, me, m = 'wm.interceptTable()->opponentReachCycle()', 'wm.interceptTable()->selfReachCycle()', 'wm.interceptTable()->teammateReachCycle()'
vol_txt = '            M_positions[5] = Vector2D( -42.0, 8.0 * lado );' if vol else ''
bloco = f'''    // UFGD: guarda do cruzamento
    if ( wm.gameMode().type() == GameMode::PlayOn
         && wm.ball().pos().x < {float(xmax)}
         && wm.ball().pos().absY() > {float(ymin)} )
    {{
        const int ufgd_o = {o};
        if ( ufgd_o < std::min( {me}, {m} ) )
        {{
            const double lado = ( wm.ball().pos().y > 0.0 ? 1.0 : -1.0 );
            const int zag = ( lado > 0.0 ? 3 : 2 );
            const int outro = ( zag == 3 ? 2 : 3 );
            M_positions[zag - 1] = Vector2D( -47.5, {float(yz)} * lado );
            M_positions[outro - 1] = Vector2D( -47.5, {float(yo)} * lado );
{vol_txt}
        }}
    }}
'''.replace('\n', nl)
alvo = 'M_position_types.clear();'
i = s.find(alvo)
if i < 0:
    print('ERRO: nao achei', alvo); sys.exit(1)
i = s.rfind(nl, 0, i) + len(nl)
s = s[:i] + bloco + s[i:]
open(arq, 'wb').write(s.encode())
print('guarda aplicada:', yz, yo, 'volante' if vol else 'sem volante', '| liga com |y| >', ymin, 'e x <', xmax)
