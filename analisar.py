#!/usr/bin/env python3
"""
Analisa as partidas (.rcg) de uma rodada e gera um relatorio completo.

Uso:
    python3 analisar.py                         -> rodada mais recente em ~/robocup-simulation/resultados
    python3 analisar.py PASTA                   -> uma rodada especifica
    python3 analisar.py PASTA --time NOME       -> se o seu time tiver outro nome (padrao: RoboticaUFGD)
    python3 analisar.py PASTA --comparar OUTRA  -> compara esta rodada com uma rodada anterior

O relatorio aparece no terminal e tambem fica salvo em PASTA/relatorio.txt
"""
import argparse
import glob
import math
import os
import re
import sys
from multiprocessing import Pool, cpu_count

PASTA_PADRAO = os.path.expanduser('~/robocup-simulation/resultados')
TIME_PADRAO = 'RoboticaUFGD'

GOL_X = 52.5
TERCO = 17.5            # linha dos tercos: x < -17.5 defesa, x > 17.5 ataque
ANCHO_GOL = 7.01        # metade da largura do gol
DECAI_BOLA = 0.94
CANSADO = 2400          # abaixo disso o jogador comeca a perder rendimento
CICLOS_RAPIDO = 50      # 5 segundos

RE_SHOW = re.compile(r'^\(show (\d+) ')
RE_BOLA = re.compile(r'\(\(b\) (\S+) (\S+) (\S+) (\S+)\)')
RE_JOG = re.compile(
    r'\(\((l|r) (\d+)\) (\S+) (\S+) (\S+) (\S+) [^(]*'
    r'\(v [^)]*\)(?:\s*\((?!s )[^()]*\))*\s*\(s ([^)]*)\)(?:\s*\((?!c )[^()]*\))*\s*\(c ([^)]*)\)'
)
OUTRO = {'l': 'r', 'r': 'l'}


# ---------------------------------------------------------------- leitura

def novo_lado():
    return dict(
        ciclos=0, posse=0, bola_def=0, bola_meio=0, bola_ata=0,
        toques=0, passes_tent=0, passes_ok=0,
        perdas=0, perdas_def=0, perdas_meio=0, perdas_ata=0,
        finalizacoes=0, no_alvo=0, desarmes=0, defesas_goleiro=0,
        def_ciclos=0, def_atras=0.0, def_pressao=0.0,
        ata_ciclos=0, ata_apoio=0.0,
        impedimentos=0, faltas=0, escanteios=0, tiros_livres=0,
        stamina_1t=None, stamina_2t=None, cansado=0, jog_ciclos_2t=0,
        gols=[],
    )


def norm(lado, x, y):
    """Coordenadas vistas pelo time `lado`: ele sempre ataca para +x."""
    return (x, y) if lado == 'l' else (-x, -y)


def zona(nx):
    if nx < -TERCO:
        return 'def'
    if nx > TERCO:
        return 'ata'
    return 'meio'


def lado_campo(ny):
    if ny < -10:
        return 'esquerda'
    if ny > 10:
        return 'direita'
    return 'meio'


def analisar_partida(caminho):
    with open(caminho, 'rb') as f:
        cab = f.read(4)
    if cab not in (b'ULG6', b'ULG5', b'ULG4', b'ULG3'):
        return {'arquivo': caminho, 'erro': f'formato nao suportado ({cab!r})'}

    nomes = {'l': '?', 'r': '?'}
    placar = {'l': 0, 'r': 0}
    L = {'l': novo_lado(), 'r': novo_lado()}
    modo = 'before_kick_off'
    ultimo_lance = None            # (ciclo, modo, lado) da ultima bola parada
    ultimo_toque = None            # dict(lado, unum, ciclo, x, y, chute)
    ultimo_chute_lado = {'l': None, 'r': None}   # (x, y) do ultimo chute de cada lado
    entrada_def = {'l': None, 'r': None}         # (ciclo, ny) em que a bola entrou no terco de defesa
    perda_def = {'l': -9999, 'r': -9999}         # ciclo da ultima perda de bola perto do proprio gol
    cont_ant = {}
    pos_ant = {}
    bola_ant = None
    ultimo_t = -1
    stam_media = {'l': None, 'r': None}
    shows_lidos = 0
    shows_sem_jogador = 0
    exemplo = None

    with open(caminho, errors='replace') as f:
        for linha in f:
            c0 = linha[1:6]
            if c0 == 'team ':
                p = linha.strip().strip('()').split()
                nomes['l'], nomes['r'] = p[2], p[3]
                placar['l'], placar['r'] = int(p[4]), int(p[5])
                continue
            if c0 == 'playm':
                p = linha.strip().strip('()').split()
                t, novo = int(p[1]), p[2]
                if novo != modo:
                    tratar_modo(novo, t, L, ultimo_toque, ultimo_chute_lado, entrada_def,
                                perda_def, ultimo_lance)
                    suf = novo[-1] if novo[-2:] in ('_l', '_r') else None
                    if suf and (novo.startswith(('corner_kick', 'free_kick_', 'indirect_free_kick',
                                                 'kick_in'))):
                        ultimo_lance = (t, novo, suf)
                modo = novo
                continue
            if c0 != 'show ':
                continue

            m = RE_SHOW.match(linha)
            t = int(m.group(1))
            mb = RE_BOLA.search(linha)
            if not mb:
                continue
            bx, by, bvx, bvy = (float(v) for v in mb.groups())

            jog = []
            soma_st = {'l': [0.0, 0], 'r': [0.0, 0]}
            shows_lidos += 1
            if '((l ' in linha and not RE_JOG.search(linha):
                shows_sem_jogador += 1
                if exemplo is None:
                    exemplo = linha[:600]
            for mj in RE_JOG.finditer(linha):
                lado, unum = mj.group(1), int(mj.group(2))
                try:
                    estado = int(mj.group(4), 16)
                except ValueError:
                    estado = 1
                if estado == 0:
                    continue
                x, y = float(mj.group(5)), float(mj.group(6))
                st = float(mj.group(7).split()[0])
                c = [int(v) for v in mj.group(8).split()]
                jog.append((lado, unum, x, y, st, c))
                if unum != 1:
                    soma_st[lado][0] += st
                    soma_st[lado][1] += 1
            for lado in 'lr':
                if soma_st[lado][1]:
                    stam_media[lado] = soma_st[lado][0] / soma_st[lado][1]
            if t <= 3000:
                for lado in 'lr':
                    L[lado]['stamina_1t'] = stam_media[lado]
            else:
                for lado in 'lr':
                    L[lado]['stamina_2t'] = stam_media[lado]

            em_jogo = (modo == 'play_on')

            # ---- toques na bola (chute, defesa do goleiro, desarme)
            for lado, unum, x, y, st, c in jog:
                chave = (lado, unum)
                ant = cont_ant.get(chave)
                cont_ant[chave] = c
                if ant is None or len(c) < 9 or len(ant) < 9:
                    continue
                if c[8] > ant[8]:
                    L[lado]['desarmes'] += 1
                chutou = c[0] > ant[0]
                pegou = c[3] > ant[3]
                if not (chutou or pegou):
                    continue
                px, py = pos_ant.get(chave, (x, y))
                if bola_ant is not None and math.hypot(px - bola_ant[0], py - bola_ant[1]) > 2.5:
                    continue
                ox, oy = bola_ant if bola_ant is not None else (bx, by)
                if pegou:
                    L[lado]['defesas_goleiro'] += 1
                chute = False
                if chutou:
                    L[lado]['toques'] += 1
                    nx, ny = norm(lado, ox, oy)
                    nvx, nvy = norm(lado, bvx, bvy)
                    vel = math.hypot(nvx, nvy)
                    if nx > GOL_X - 32 and nvx > 0.3 and vel > 0:
                        yg = ny + nvy * (GOL_X - nx) / nvx
                        caminho_ate_gol = (GOL_X - nx) / nvx * vel
                        if vel / (1 - DECAI_BOLA) >= caminho_ate_gol * 0.9 and abs(yg) < ANCHO_GOL + 2:
                            chute = True
                            L[lado]['finalizacoes'] += 1
                            if abs(yg) < ANCHO_GOL:
                                L[lado]['no_alvo'] += 1
                    ultimo_chute_lado[lado] = (ox, oy)
                # quem tocou antes?
                if ultimo_toque is not None and not (ultimo_toque['lado'] == lado
                                                     and ultimo_toque['unum'] == unum):
                    la = ultimo_toque['lado']
                    if not ultimo_toque['chute']:
                        L[la]['passes_tent'] += 1
                        if la == lado:
                            L[la]['passes_ok'] += 1
                    if la != lado:
                        L[la]['perdas'] += 1
                        z = zona(norm(la, ox, oy)[0])
                        L[la]['perdas_' + z] += 1
                        if z == 'def':
                            perda_def[la] = t
                ultimo_toque = dict(lado=lado, unum=unum, ciclo=t, x=ox, y=oy, chute=chute)

            for lado, unum, x, y, st, c in jog:
                pos_ant[(lado, unum)] = (x, y)
            bola_ant = (bx, by)

            if not em_jogo or t == ultimo_t:
                ultimo_t = t
                continue
            ultimo_t = t

            # ---- estatisticas por ciclo de bola rolando
            for lado in 'lr':
                d = L[lado]
                d['ciclos'] += 1
                if ultimo_toque is not None and ultimo_toque['lado'] == lado:
                    d['posse'] += 1
                nbx, nby = norm(lado, bx, by)
                z = zona(nbx)
                d['bola_' + z] += 1

                meus = [norm(lado, x, y) for (ld, un, x, y, st, c) in jog if ld == lado and un != 1]
                if z == 'def':
                    if entrada_def[lado] is None:
                        entrada_def[lado] = (t, nby)
                    if meus:
                        d['def_ciclos'] += 1
                        d['def_atras'] += sum(1 for (x, y) in meus if x < nbx)
                        d['def_pressao'] += min(math.hypot(x - nbx, y - nby) for (x, y) in meus)
                else:
                    entrada_def[lado] = None
                if z == 'ata' and meus:
                    d['ata_ciclos'] += 1
                    d['ata_apoio'] += sum(1 for (x, y) in meus if math.hypot(x - nbx, y - nby) < 15)
                if t > 3000:
                    for (ld, un, x, y, st, c) in jog:
                        if ld == lado and un != 1:
                            d['jog_ciclos_2t'] += 1
                            if st < CANSADO:
                                d['cansado'] += 1

    if shows_lidos and shows_sem_jogador > shows_lidos / 2:
        return {'arquivo': caminho, 'erro': 'nao consegui ler os jogadores neste formato',
                'exemplo': exemplo}
    return {'arquivo': caminho, 'nomes': nomes, 'placar': placar, 'lados': L}


def tratar_modo(novo, t, L, ultimo_toque, ultimo_chute_lado, entrada_def, perda_def, ultimo_lance):
    if novo.startswith('goal_') and novo[-2:] in ('_l', '_r') and not novo.startswith('goal_kick'):
        autor = novo[-1]
        sofreu = OUTRO[autor]
        g = dict(ciclo=t, periodo=min(t // 1000, 5))
        g['contra'] = ultimo_toque is not None and ultimo_toque['lado'] == sofreu
        chute = ultimo_chute_lado[autor]
        if chute is not None:
            nx, ny = norm(autor, *chute)
            g['dist'] = math.hypot(GOL_X - nx, ny)
        else:
            g['dist'] = None
        ent = entrada_def[sofreu]
        if ent is not None:
            g['tempo_area'] = t - ent[0]
            g['lado'] = lado_campo(ent[1])
        else:
            g['tempo_area'] = 0
            g['lado'] = 'meio'
        g['rapido'] = g['tempo_area'] <= CICLOS_RAPIDO
        g['apos_perda'] = (t - perda_def[sofreu]) <= 150
        g['bola_parada'] = (ultimo_lance is not None and ultimo_lance[2] == autor
                            and t - ultimo_lance[0] <= 150)
        L[autor]['gols'].append(g)
        return
    if novo[-2:] not in ('_l', '_r'):
        return
    lado = novo[-1]
    if novo.startswith('offside'):
        L[lado]['impedimentos'] += 1
    elif novo.startswith(('foul', 'free_kick_fault', 'back_pass', 'catch_fault', 'illegal_defense')):
        L[lado]['faltas'] += 1
    elif novo.startswith('corner_kick'):
        L[lado]['escanteios'] += 1
    elif novo.startswith(('free_kick_', 'indirect_free_kick')):
        L[lado]['tiros_livres'] += 1


# ---------------------------------------------------------------- soma

def somar(partidas, eu):
    soma = {'eu': novo_lado(), 'adv': novo_lado()}
    for k in ('stamina_1t', 'stamina_2t'):
        soma['eu'][k] = []
        soma['adv'][k] = []
    jogos = []
    nome_adv = None
    for p in partidas:
        if 'erro' in p:
            continue
        if eu not in p['nomes'].values():
            continue
        le = 'l' if p['nomes']['l'] == eu else 'r'
        la = OUTRO[le]
        nome_adv = nome_adv or p['nomes'][la]
        ge, ga = p['placar'][le], p['placar'][la]
        jogos.append(dict(arquivo=p['arquivo'], ge=ge, ga=ga, lado=le))
        for quem, lado in (('eu', le), ('adv', la)):
            src, dst = p['lados'][lado], soma[quem]
            for k, v in src.items():
                if k == 'gols':
                    dst['gols'].extend(v)
                elif k in ('stamina_1t', 'stamina_2t'):
                    if v is not None:
                        dst[k].append(v)
                else:
                    dst[k] += v
    return jogos, soma, nome_adv


# ---------------------------------------------------------------- relatorio

class Saida:
    def __init__(self):
        self.linhas = []

    def __call__(self, texto=''):
        print(texto)
        self.linhas.append(texto)


def pct(a, b):
    return 100.0 * a / b if b else 0.0


def media(lista):
    return sum(lista) / len(lista) if lista else 0.0


def estat(jogos):
    n = len(jogos)
    v = sum(1 for j in jogos if j['ge'] > j['ga'])
    e = sum(1 for j in jogos if j['ge'] == j['ga'])
    d = n - v - e
    saldos = [j['ge'] - j['ga'] for j in jogos]
    m = media(saldos)
    dp = math.sqrt(sum((s - m) ** 2 for s in saldos) / (n - 1)) if n > 1 else 0.0
    ep = dp / math.sqrt(n) if n else 0.0
    return dict(n=n, v=v, e=e, d=d, saldo=m, dp=dp, ep=ep,
                gf=sum(j['ge'] for j in jogos), gs=sum(j['ga'] for j in jogos))


def metricas(soma, n):
    """Numeros principais de um time, ja divididos por jogo / em porcentagem."""
    d = soma
    gols = d['gols']
    return {
        'Posse de bola (%)': pct(d['posse'], d['ciclos']),
        'Bola no proprio terco de defesa (%)': pct(d['bola_def'], d['ciclos']),
        'Bola no meio de campo (%)': pct(d['bola_meio'], d['ciclos']),
        'Bola no terco de ataque (%)': pct(d['bola_ata'], d['ciclos']),
        'Chutes na bola por jogo': d['toques'] / n,
        'Passes tentados por jogo': d['passes_tent'] / n,
        'Passes certos (%)': pct(d['passes_ok'], d['passes_tent']),
        'Bolas perdidas por jogo': d['perdas'] / n,
        '  ...perto do proprio gol': d['perdas_def'] / n,
        '  ...no meio de campo': d['perdas_meio'] / n,
        '  ...no ataque': d['perdas_ata'] / n,
        'Finalizacoes por jogo': d['finalizacoes'] / n,
        'Finalizacoes no gol (%)': pct(d['no_alvo'], d['finalizacoes']),
        'Aproveitamento (gols / finalizacoes, %)': pct(len(gols), d['finalizacoes']),
        'Tentativas de desarme por jogo': d['desarmes'] / n,
        'Defesas do goleiro por jogo': d['defesas_goleiro'] / n,
        'Jogadores entre a bola e o gol (defesa)*': d['def_atras'] / d['def_ciclos'] if d['def_ciclos'] else 0,
        'Distancia do marcador mais perto (m)*': d['def_pressao'] / d['def_ciclos'] if d['def_ciclos'] else 0,
        'Companheiros perto da bola no ataque**': d['ata_apoio'] / d['ata_ciclos'] if d['ata_ciclos'] else 0,
        'Impedimentos por jogo': d['impedimentos'] / n,
        'Faltas cometidas por jogo': d['faltas'] / n,
        'Escanteios a favor por jogo': d['escanteios'] / n,
        'Stamina media no intervalo': media(d['stamina_1t']),
        'Stamina media no fim do jogo': media(d['stamina_2t']),
        'Tempo cansado no 2o tempo (%)': pct(d['cansado'], d['jog_ciclos_2t']),
    }


def perfil_gols(gols):
    n = len(gols)
    if n == 0:
        return None
    lados = {'esquerda': 0, 'meio': 0, 'direita': 0}
    for g in gols:
        lados[g['lado']] += 1
    dists = [g['dist'] for g in gols if g['dist'] is not None]
    per = [0] * 6
    for g in gols:
        per[g['periodo']] += 1
    return dict(
        n=n,
        lados={k: pct(v, n) for k, v in lados.items()},
        rapido=pct(sum(g['rapido'] for g in gols), n),
        apos_perda=pct(sum(g['apos_perda'] for g in gols), n),
        bola_parada=pct(sum(g['bola_parada'] for g in gols), n),
        contra=sum(g['contra'] for g in gols),
        dist=media(dists),
        tempo=media([g['tempo_area'] for g in gols]) / 10.0,
        periodos=per,
    )


def barra(valor, maximo, largura=20):
    if maximo <= 0:
        return ''
    return '#' * int(round(largura * valor / maximo))


def relatorio(pasta, jogos, soma, eu, adv, out):
    n = len(jogos)
    s = estat(jogos)
    ME, MA = metricas(soma['eu'], n), metricas(soma['adv'], n)

    out('=' * 72)
    out(f'  RELATORIO: {eu} x {adv}')
    out(f'  {n} partidas  |  pasta: {pasta}')
    out('=' * 72)

    # 1. resultado
    out()
    out('1) RESULTADO GERAL')
    out('-' * 72)
    out(f'  Vitorias: {s["v"]} ({pct(s["v"], n):.0f}%)   Empates: {s["e"]} ({pct(s["e"], n):.0f}%)   '
        f'Derrotas: {s["d"]} ({pct(s["d"], n):.0f}%)')
    out(f'  Gols feitos: {s["gf"]} ({s["gf"] / n:.2f} por jogo)   '
        f'Gols sofridos: {s["gs"]} ({s["gs"] / n:.2f} por jogo)')
    lo, hi = s['saldo'] - 1.96 * s['ep'], s['saldo'] + 1.96 * s['ep']
    out(f'  Saldo medio por jogo: {s["saldo"]:+.2f}  (margem de erro: de {lo:+.2f} a {hi:+.2f})')
    for lado, txt in (('l', 'esquerda'), ('r', 'direita')):
        sub = [j for j in jogos if j['lado'] == lado]
        if sub:
            ss = estat(sub)
            out(f'  Jogando na {txt:<8}: {ss["v"]}V {ss["e"]}E {ss["d"]}D  |  saldo medio {ss["saldo"]:+.2f}')
    out()
    if lo > 0:
        out(f'  >> CONCLUSAO: o {eu} e MELHOR que o {adv}. A diferenca e real, nao e sorte.')
    elif hi < 0:
        out(f'  >> CONCLUSAO: o {eu} e PIOR que o {adv}. A diferenca e real, nao e sorte.')
    else:
        out('  >> CONCLUSAO: ainda NAO da para dizer quem e melhor; a diferenca pode ser sorte.')
        if abs(s['saldo']) > 0.01 and s['dp'] > 0:
            precisa = int(math.ceil((1.96 * s['dp'] / abs(s['saldo'])) ** 2))
            if precisa > n:
                out(f'     Se essa diferenca for real, seriam precisas umas {precisa} partidas para confirmar.')

    placares = {}
    for j in jogos:
        k = f'{j["ge"]} x {j["ga"]}'
        placares[k] = placares.get(k, 0) + 1
    comuns = sorted(placares.items(), key=lambda kv: -kv[1])[:5]
    out('  Placares mais comuns: ' + ',  '.join(f'{k} ({v}x)' for k, v in comuns))

    # 2. comparacao
    out()
    out('2) COMO OS TIMES JOGAM (media por partida)')
    out('-' * 72)
    out(f'  {"":<44}{eu[:12]:>12}{adv[:12]:>12}')
    for k in ME:
        ve, va = ME[k], MA[k]
        fmt = '{:.0f}' if ('(%)' in k or 'Stamina' in k) else '{:.1f}'
        out(f'  {k:<44}{fmt.format(ve):>12}{fmt.format(va):>12}')
    out('   * quando a bola esta no terco de defesa do time')
    out('  ** quando a bola esta no terco de ataque do time (num raio de 15 m)')

    # 3 e 4. gols
    for titulo, gols, quem in (('3) COMO O SEU TIME FAZ GOLS', soma['eu']['gols'], 'feitos'),
                               ('4) COMO O SEU TIME SOFRE GOLS', soma['adv']['gols'], 'sofridos')):
        out()
        out(titulo)
        out('-' * 72)
        pg = perfil_gols(gols)
        if pg is None:
            out(f'  Nenhum gol {quem}.')
            continue
        out(f'  Total: {pg["n"]} gols {quem}')
        out(f'  Por onde a jogada entrou na area de defesa: esquerda {pg["lados"]["esquerda"]:.0f}%  |  '
            f'meio {pg["lados"]["meio"]:.0f}%  |  direita {pg["lados"]["direita"]:.0f}%')
        out('     (lados vistos do gol de quem defende, olhando para o campo)')
        out(f'  Jogada rapida (ate 5 s perto do gol): {pg["rapido"]:.0f}%   |   '
            f'tempo medio perto do gol antes do gol: {pg["tempo"]:.1f} s')
        out(f'  Depois de roubar/perder a bola perto do gol: {pg["apos_perda"]:.0f}%')
        out(f'  De bola parada (escanteio, falta, lateral): {pg["bola_parada"]:.0f}%')
        out(f'  Distancia media do chute ate o gol: {pg["dist"]:.1f} m')
        if pg['contra']:
            out(f'  Gols contra: {pg["contra"]}')
        out('  Quando acontecem (o jogo tem 6000 ciclos; o 2o tempo comeca no 3000):')
        mx = max(pg['periodos'])
        for i, v in enumerate(pg['periodos']):
            tempo = '1o tempo' if i < 3 else '2o tempo'
            out(f'     ciclos {i * 1000:>4}-{(i + 1) * 1000:<4} ({tempo})  {v:>4}  {barra(v, mx)}')

    # 5. destaques
    out()
    out('5) O QUE CHAMA ATENCAO')
    out('-' * 72)
    dicas = destaques(ME, MA, soma, eu, adv, n)
    if dicas:
        for d in dicas:
            out('  - ' + d)
    else:
        out('  Nenhuma diferenca grande entre os dois times nos numeros acima.')

    # 6. partidas para assistir
    out()
    out('6) PARTIDAS PARA ASSISTIR NO MONITOR (rcssmonitor -> File -> Open)')
    out('-' * 72)
    ordenados = sorted(jogos, key=lambda j: j['ge'] - j['ga'])
    out('  Piores resultados:')
    for j in ordenados[:3]:
        out(f'     {j["ge"]} x {j["ga"]}   {j["arquivo"]}')
    out('  Melhores resultados:')
    for j in ordenados[::-1][:3]:
        out(f'     {j["ge"]} x {j["ga"]}   {j["arquivo"]}')
    return s, ME


def destaques(ME, MA, soma, eu, adv, n):
    dicas = []

    def dif(k):
        return ME[k] - MA[k]

    if dif('Posse de bola (%)') <= -5:
        dicas.append(f'O {adv} fica mais com a bola ({MA["Posse de bola (%)"]:.0f}% x {ME["Posse de bola (%)"]:.0f}%).')
    elif dif('Posse de bola (%)') >= 5:
        dicas.append(f'Seu time fica mais com a bola ({ME["Posse de bola (%)"]:.0f}% x {MA["Posse de bola (%)"]:.0f}%).')
    if dif('Bola no proprio terco de defesa (%)') >= 4:
        dicas.append('A bola passa mais tempo perto do SEU gol do que perto do gol deles: '
                     'seu time esta sendo empurrado para tras.')
    if dif('Passes certos (%)') <= -5:
        dicas.append(f'Seu time erra mais passes ({ME["Passes certos (%)"]:.0f}% certos x '
                     f'{MA["Passes certos (%)"]:.0f}%). Olhe as decisoes de passe.')
    if ME['  ...perto do proprio gol'] > MA['  ...perto do proprio gol'] * 1.2 and ME['  ...perto do proprio gol'] >= 2:
        dicas.append('Seu time perde mais bolas perto do proprio gol. Isso costuma virar gol do adversario.')
    if dif('Finalizacoes por jogo') <= -2:
        dicas.append(f'Seu time finaliza menos ({ME["Finalizacoes por jogo"]:.1f} x {MA["Finalizacoes por jogo"]:.1f} por jogo).')
    if ME['Finalizacoes por jogo'] > 0 and dif('Aproveitamento (gols / finalizacoes, %)') <= -8:
        dicas.append('Seu time chega, mas aproveita mal as finalizacoes. Talvez esteja chutando de longe '
                     'ou com angulo ruim.')
    if dif('Distancia do marcador mais perto (m)*') >= 1.5:
        dicas.append('Na defesa, seus jogadores ficam mais longe de quem tem a bola: '
                     'o adversario tem mais espaco para jogar.')
    if dif('Jogadores entre a bola e o gol (defesa)*') <= -0.7:
        dicas.append('Quando a bola chega perto do seu gol, sobram menos jogadores protegendo o gol.')
    if dif('Tempo cansado no 2o tempo (%)') >= 5:
        dicas.append('Seus jogadores ficam mais cansados no 2o tempo. Correr demais no 1o tempo pode custar gols no fim.')
    if dif('Impedimentos por jogo') >= 1:
        dicas.append('Seu time cai mais em impedimento.')
    if dif('Faltas cometidas por jogo') >= 1:
        dicas.append('Seu time comete mais faltas.')

    pg = perfil_gols(soma['adv']['gols'])
    if pg:
        for lado, v in pg['lados'].items():
            if v >= 50:
                onde = {'esquerda': 'pela ESQUERDA', 'meio': 'pelo MEIO', 'direita': 'pela DIREITA'}[lado]
                dicas.append(f'Metade ou mais dos gols sofridos ({v:.0f}%) vem {onde} da sua defesa.')
        if pg['rapido'] >= 40:
            dicas.append(f'{pg["rapido"]:.0f}% dos gols sofridos sao jogadas rapidas: a defesa esta sendo pega desarrumada '
                         '(contra-ataque).')
        if pg['apos_perda'] >= 30:
            dicas.append(f'{pg["apos_perda"]:.0f}% dos gols sofridos vem logo depois de perder a bola perto do gol.')
        if pg['bola_parada'] >= 25:
            dicas.append(f'{pg["bola_parada"]:.0f}% dos gols sofridos sao de bola parada.')
        tarde = sum(pg['periodos'][4:]) / max(pg['n'], 1)
        if tarde >= 0.45:
            dicas.append('Boa parte dos gols sofridos acontece no fim do jogo (ultimo terco). Pode ser cansaco.')
    return dicas


def comparar(pasta_a, sa, ma, pasta_b, sb, mb, eu, out):
    out()
    out('=' * 72)
    out('  COMPARACAO ENTRE RODADAS (so o seu time)')
    out(f'  ANTES: {pasta_b}')
    out(f'  AGORA: {pasta_a}')
    out('=' * 72)
    out(f'  {"":<44}{"antes":>9}{"agora":>9}{"mudou":>9}')
    linhas = [
        ('Vitorias (%)', pct(sb['v'], sb['n']), pct(sa['v'], sa['n'])),
        ('Gols feitos por jogo', sb['gf'] / sb['n'], sa['gf'] / sa['n']),
        ('Gols sofridos por jogo', sb['gs'] / sb['n'], sa['gs'] / sa['n']),
        ('Saldo medio', sb['saldo'], sa['saldo']),
    ] + [(k, mb[k], ma[k]) for k in ma]
    for k, vb, va in linhas:
        out(f'  {k:<44}{vb:>9.1f}{va:>9.1f}{va - vb:>+9.1f}')
    dif = sa['saldo'] - sb['saldo']
    ep = math.sqrt(sa['ep'] ** 2 + sb['ep'] ** 2)
    out()
    if dif - 1.96 * ep > 0:
        out(f'  >> A versao AGORA e MELHOR que a de ANTES (saldo {dif:+.2f} por jogo). Diferenca real.')
    elif dif + 1.96 * ep < 0:
        out(f'  >> A versao AGORA e PIOR que a de ANTES (saldo {dif:+.2f} por jogo). Diferenca real.')
    else:
        out(f'  >> Nao da para dizer se melhorou ou piorou (saldo mudou {dif:+.2f}, '
            f'margem de erro +-{1.96 * ep:.2f}).')


# ---------------------------------------------------------------- main

def ler_pasta(pasta):
    arquivos = sorted(glob.glob(os.path.join(pasta, '**', '*.rcg'), recursive=True))
    arquivos = [a for a in arquivos if 'incomplete' not in os.path.basename(a)]
    if not arquivos:
        sys.exit(f'Nenhum arquivo .rcg encontrado em {pasta}')
    res = []
    with Pool(max(1, min(cpu_count(), 8))) as pool:
        for i, r in enumerate(pool.imap_unordered(analisar_partida, arquivos), 1):
            res.append(r)
            print(f'\r  Lendo partidas... {i}/{len(arquivos)}', end='', file=sys.stderr, flush=True)
    print(file=sys.stderr)
    erros = [r for r in res if 'erro' in r]
    if erros:
        print(f'  Aviso: {len(erros)} arquivo(s) ignorado(s): {erros[0]["erro"]}', file=sys.stderr)
        if len(erros) == len(res):
            ex = erros[0].get('exemplo')
            if ex:
                print('  Trecho do arquivo (mande para o Claude):', file=sys.stderr)
                print('  ' + ex, file=sys.stderr)
            sys.exit('  Nenhuma partida pode ser lida.')
    return res


def rodada_mais_recente():
    pastas = sorted(p for p in glob.glob(os.path.join(PASTA_PADRAO, '*')) if os.path.isdir(p))
    if not pastas:
        sys.exit(f'Nenhuma rodada encontrada em {PASTA_PADRAO}')
    return pastas[-1]


def main():
    ap = argparse.ArgumentParser(description='Relatorio das partidas RoboCup 2D')
    ap.add_argument('pasta', nargs='?', help='pasta da rodada (padrao: a mais recente)')
    ap.add_argument('--time', default=TIME_PADRAO, help=f'nome do seu time (padrao: {TIME_PADRAO})')
    ap.add_argument('--comparar', help='pasta de uma rodada anterior para comparar')
    a = ap.parse_args()

    pasta = os.path.abspath(a.pasta or rodada_mais_recente())
    print(f'Analisando {pasta}', file=sys.stderr)
    partidas = ler_pasta(pasta)
    jogos, soma, adv = somar(partidas, a.time)
    if not jogos:
        nomes = sorted({n for p in partidas if 'nomes' in p for n in p['nomes'].values()})
        sys.exit(f'O time "{a.time}" nao aparece nas partidas. Times encontrados: {", ".join(nomes)}\n'
                 f'Use --time NOME')

    out = Saida()
    sa, ma = relatorio(pasta, jogos, soma, a.time, adv, out)

    if a.comparar:
        pb = os.path.abspath(a.comparar)
        print(f'Analisando {pb}', file=sys.stderr)
        jb, somab, _ = somar(ler_pasta(pb), a.time)
        if jb:
            sb = estat(jb)
            mb = metricas(somab['eu'], len(jb))
            comparar(pasta, sa, ma, pb, sb, mb, a.time, out)

    destino = os.path.join(pasta, 'relatorio.txt')
    with open(destino, 'w') as f:
        f.write('\n'.join(out.linhas) + '\n')
    print(f'\n(Relatorio salvo em {destino})')


if __name__ == '__main__':
    main()