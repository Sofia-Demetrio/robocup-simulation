import sys, re
# uso: patch_passe.py PLAYER_DIR [selfpass X] [pressao X RAIO PESO]
d = sys.argv[1].rstrip('/')
args = sys.argv[2:]

def ler(p):
    s = open(p, 'rb').read().decode()
    return s, ('\r\n' if '\r\n' in s else '\n')

i = 0
while i < len(args):
    if args[i] == 'selfpass':
        x = float(args[i+1]); i += 2
        p = d + '/planner/actgen_self_pass.cpp'
        s, nl = ler(p)
        if 'UFGD: sem self pass' in s:
            print('selfpass ja aplicado'); continue
        m = re.search(r'ActGen_SelfPass::generate\s*\((.*?)\)\s*const\s*\{', s, re.S)
        if not m:
            m = re.search(r'ActGen_SelfPass::generate\s*\((.*?)\)\s*\{', s, re.S)
        if not m:
            print('ERRO: nao achei ActGen_SelfPass::generate'); sys.exit(1)
        pm = re.search(r'const\s+PredictState\s*&\s*(\w+)', m.group(1))
        wm = re.search(r'const\s+WorldModel\s*&\s*(\w+)', m.group(1))
        if pm:
            cond = f'{pm.group(1)}.ball().pos().x < {x}'
        elif wm:
            cond = f'{wm.group(1)}.ball().pos().x < {x}'
        else:
            print('ERRO: nao achei o nome do parametro state/wm'); sys.exit(1)
        ins = f'{nl}    if ( {cond} ) return; // UFGD: sem self pass atras de x={x}{nl}'
        s = s[:m.end()] + ins + s[m.end():]
        open(p, 'wb').write(s.encode())
        print('self pass desligado com bola em x <', x)
    elif args[i] == 'pressao':
        x, raio, peso = float(args[i+1]), float(args[i+2]), float(args[i+3]); i += 4
        p = d + '/sample_field_evaluator.cpp'
        s, nl = ler(p)
        if 'UFGD: pressao no recebedor' in s:
            print('pressao ja aplicada'); continue
        alvo = '    //' + nl + '    // add bonus for goal, free situation near offside line'
        k = s.find(alvo)
        if k < 0:
            print('ERRO: nao achei o ponto do bonus de gol no avaliador'); sys.exit(1)
        bloco = f'''    // UFGD: pressao no recebedor
    if ( state.ball().pos().x < {x} )
    {{
        const auto ufgd_opps = state.getPlayers( new OpponentOrUnknownPlayerPredicate( state.ourSide() ) );
        double ufgd_min = 1000.0;
        for ( const auto * o : ufgd_opps )
        {{
            if ( ! o ) continue;
            const double dd = o->pos().dist( state.ball().pos() );
            if ( dd < ufgd_min ) ufgd_min = dd;
        }}
        if ( ufgd_min < {raio} )
        {{
            point -= ( {raio} - ufgd_min ) * {peso};
        }}
    }}

'''.replace('\n', nl)
        s = s[:k] + bloco + s[k:]
        open(p, 'wb').write(s.encode())
        print(f'pressao aplicada: x<{x} raio={raio} peso={peso}')
    else:
        print('argumento desconhecido', args[i]); sys.exit(1)
