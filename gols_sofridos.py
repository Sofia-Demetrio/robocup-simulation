import glob, math, sys, analisar as A
pasta = sys.argv[1] if len(sys.argv) > 1 else sorted(glob.glob('resultados/*/'))[-1]
EU = 'RoboticaUFGD'
tot = dict(n=0, dist=0, sem_def=0, gk_linha=0, passou=0, catch=0, gk_dist_bola=0, defs=0)
for arq in sorted(glob.glob(pasta.rstrip('/') + '/*/*.rcg')):
    nomes = None; modo = ''; hist = []
    for ln in open(arq, errors='replace'):
        if ln.startswith('(team '):
            p = ln.split(); nomes = {'l': p[2], 'r': p[3]}; continue
        if ln.startswith('(playmode '):
            p = ln.strip('()\n').split(); t, m = int(p[1]), p[2]
            if m.startswith('goal_') and not m.startswith('goal_kick') and nomes and nomes[m[-1]] != EU:
                uf = 'l' if nomes['l'] == EU else 'r'; op = m[-1]
                chute = None
                for i in range(len(hist) - 1, 0, -1):
                    tt, b, J = hist[i]; tp, bp, Jp = hist[i - 1]
                    for k, (x, y, c) in J.items():
                        if k[0] == op and k in Jp and c[0] > Jp[k][2][0] and math.hypot(Jp[k][0] - bp[0], Jp[k][1] - bp[1]) < 2.5:
                            chute = (tt, bp, J); break
                    if chute: break
                if chute and (uf, 1) in chute[2]:
                    tc, bp, Jc = chute
                    sx, sy = A.norm(uf, bp[0], bp[1])
                    gx, gy = A.norm(uf, Jc[(uf, 1)][0], Jc[(uf, 1)][1])
                    campo = [A.norm(uf, x, y) for (s, u), (x, y, c) in Jc.items() if s == uf and u != 1]
                    atras = sum(1 for x, y in campo if x < sx)
                    minb = 99; catch = 0; ant = None
                    for tt, b, J in hist:
                        if tt < tc or (uf, 1) not in J: continue
                        g = J[(uf, 1)]
                        minb = min(minb, math.hypot(b[0] - g[0], b[1] - g[1]))
                        if ant and g[2][3] > ant[2][3]: catch += 1
                        ant = g
                    tot['n'] += 1; tot['dist'] += math.hypot(-52.5 - sx, sy); tot['sem_def'] += (atras == 0)
                    tot['defs'] += atras; tot['gk_linha'] += 52.5 + gx; tot['passou'] += minb; tot['catch'] += catch
                    tot['gk_dist_bola'] += math.hypot(gx - sx, gy - sy)
            modo = m; continue
        if not ln.startswith('(show '): continue
        t = int(A.RE_SHOW.match(ln).group(1)); mb = A.RE_BOLA.search(ln)
        b = tuple(float(v) for v in mb.groups())
        J = {(mj.group(1), int(mj.group(2))): (float(mj.group(5)), float(mj.group(6)), [int(v) for v in mj.group(8).split()]) for mj in A.RE_JOG.finditer(ln)}
        hist.append((t, b, J)); hist = hist[-80:]
n = max(tot['n'], 1)
print(f"Pasta: {pasta}")
print(f"Gols sofridos analisados: {tot['n']}")
print(f"Distancia media do chute ate o gol:        {tot['dist']/n:5.1f} m")
print(f"Gols sem nenhum defensor na frente:        {tot['sem_def']} ({100*tot['sem_def']/n:.0f}%)")
print(f"Defensores entre chutador e gol (media):   {tot['defs']/n:5.1f}")
print(f"Goleiro: distancia da linha do gol:        {tot['gk_linha']/n:5.1f} m")
print(f"Goleiro: distancia ate o chutador:         {tot['gk_dist_bola']/n:5.1f} m")
print(f"Bola passou do goleiro a (media):          {tot['passou']/n:5.1f} m")
print(f"Tentativas de pegar a bola (total):        {tot['catch']}")
