#!/usr/bin/env python3
"""Arma /tmp/snap/cont.json para la pantalla de Contenidos.

Uso: CC_PW=... python3 tools/contenidos.py <carpeta_tablero> <pubs.json> [salida]
  carpeta_tablero: index.html y datos.js del Tablero de Contenidos y db/{cambios,checks,notas}.txt
                   (una línea JSON por documento, como las guarda db_list as_file)
  pubs.json: respuesta de NAS publicaciones_redes (lunes de esta semana .. hoy)
El plan de cada día sale del propio Tablero (se ejecuta su código en un navegador sin pantalla),
así respeta las fechas que Mati mueve. Lo publicado sale del NAS; lo marcado a mano en el Tablero también cuenta.
"""
import json, os, sys, re, asyncio, datetime, zoneinfo, subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
TAB, PUBS = sys.argv[1], sys.argv[2]
OUT = sys.argv[3] if len(sys.argv) > 3 else '/tmp/snap/cont.json'
TZ = zoneinfo.ZoneInfo('America/Asuncion')
now = datetime.datetime.now(TZ)
hoy = now.date()
lunes = hoy - datetime.timedelta(days=hoy.weekday())
dias = [lunes + datetime.timedelta(days=k) for k in range(7)]
manana = hoy + datetime.timedelta(days=1)
if manana not in dias:
    dias.append(manana)
ISO = [d.isoformat() for d in dias]

# Todas las cuentas que se trabajan. nas = cómo se llama la cuenta en el NAS (si está conectada).
MARCAS = [
    ('lhc', 'La Hora', '#0097cb', r'hora de las compras|lahoradelascompras'),
    ('sk', 'Sankom', '#ff4d8d', r'sankom'),
    ('pf', 'Power Fit', '#ff8a1f', r'power ?fit'),
    ('na', 'New Age', '#b388ff', r'new ?age'),
    ('mg', 'MultiGym', '#ff4b4b', r'multi ?gym'),
    ('zx', 'Zenex', '#a3f833', r'zenex'),
    ('bit', 'Bitácora', '#ff6a13', r'bit[aá]cora'),
    ('amar', 'amar', '#e8b4c8', r'^amar|amar\.py'),
    ('pq', 'Plaquia', '#2ee6c5', r'plaquia'),
    ('tv', 'Trust Vault', '#ffd23f', r'trust ?vault'),
]
# Cuentas conectadas al NAS hoy (las demás se marcan a mano en el Tablero)
CONECTADAS = {'lhc', 'sk', 'pf', 'pq'}
# Meta diaria de historias por marca (se puede cambiar acá)
META_HIST = {'lhc': 2, 'sk': 1, 'pf': 1}

# ---------- plan del Tablero ----------
def leer_db(nombre):
    p = os.path.join(TAB, 'db', nombre + '.txt')
    out = []
    if os.path.exists(p):
        for l in open(p, encoding='utf-8'):
            l = l.strip()
            if l:
                try:
                    o = json.loads(l)
                    out.append({'id': o['id'], 'data': o['data']})
                except Exception:
                    pass
    return out

async def plan_tablero():
    from playwright.async_api import async_playwright
    db = {c: leer_db(c) for c in ('cambios', 'checks', 'notas')}
    html = open(os.path.join(TAB, 'index.html'), encoding='utf-8').read()
    stub = open(os.path.join(HERE, 'tab_stub.js'), encoding='utf-8').read()
    inj = '<script>window.__DB=' + json.dumps(db) + '</script><script>' + stub + '</script><script src="datos.js"></script>'
    html = html.replace('<script src="datos.js"></script>', inj, 1)
    run = os.path.join(TAB, '_run.html')
    open(run, 'w', encoding='utf-8').write(html)
    async with async_playwright() as p:
        b = await p.chromium.launch()
        pg = await b.new_page()
        await pg.goto('file://' + os.path.abspath(run))
        await pg.wait_for_timeout(3000)
        r = await pg.evaluate('''(days)=>{const out={};days.forEach(d=>{out[d]=(AGENDA[d]||[]).filter(t=>t.k==='publicar').map(t=>({id:t.item.id,b:t.item.b,t:t.item.t,p:(PILS[t.item.b]?.[t.item.p]||{}).n||t.item.p||'',f:/^Carrusel/.test(t.item.t)?'Carrusel':'Reel',chk:!!checks[d+'~'+t.item.id+'~publicar~day']}));});return out;}''', ISO)
        await b.close()
    return r

plan = asyncio.run(plan_tablero())

# amar (calendario propio, guardado cifrado en el repo)
try:
    raw = subprocess.run(['openssl', 'enc', '-d', '-aes-256-cbc', '-pbkdf2', '-iter', '100000', '-md', 'sha256',
                          '-S', '92a1455356041e29', '-pass', 'env:CC_PW', '-base64', '-A'],
                         input=open(os.path.join(HERE, 'amar.txt'), 'rb').read().strip(), capture_output=True, check=True).stdout
    for x in json.loads(raw):
        if x['d'] in plan:
            plan[x['d']].append({'id': 'amar-' + x['d'], 'b': 'amar', 't': x['t'], 'p': x['p'], 'f': x['f'], 'chk': False})
except Exception as e:
    print('amar sin leer', e)

# ---------- lo publicado (NAS) ----------
pub = {}   # dia -> marca -> {'feed':[horas], 'hist':[horas]}
try:
    P = json.load(open(PUBS, encoding='utf-8'))
    rows = P.get('publicaciones') or []
except Exception as e:
    print('pubs sin leer', e)
    rows = []
for x in rows:
    cu = (x.get('cuenta') or '').lower()
    b = next((k for k, n, c, rx in MARCAS if re.search(rx, cu)), None)
    if not b or not x.get('publicada'):
        continue
    d, h = x['publicada'][:10], x['publicada'][11:16]
    red = x.get('red') or ''
    slot = pub.setdefault(d, {}).setdefault(b, {'feed': {}, 'hist': {}})
    kind = 'hist' if x.get('tipo') == 'historia' else 'feed'
    slot[kind].setdefault(red, []).append(h)

def cuenta(d, b, kind):
    """Facebook e Instagram suelen llevar la misma pieza: se cuenta la red que más tenga."""
    s = pub.get(d, {}).get(b, {}).get(kind, {})
    best = max(s.values(), key=len) if s else []
    return sorted(best)

# ---------- armar el día ----------
def dia(d, detalle):
    out = {}
    for k, n, c, rx in MARCAS:
        items = [i for i in plan.get(d, []) if i['b'] == k]
        feed = cuenta(d, k, 'feed')
        hechos = len(feed)
        L = []
        for j, i in enumerate(items):
            via = 'nas' if j < hechos else ('mano' if i['chk'] else None)
            L.append({'t': i['t'], 'p': i['p'], 'f': i['f'], 'ok': bool(via), 'via': via,
                      'h': feed[j] if via == 'nas' else None})
        extra = max(0, hechos - len(items))
        hist = cuenta(d, k, 'hist')
        out[k] = {'plan': L if detalle else None, 'n': len(L), 'ok': sum(1 for x in L if x['ok']),
                  'extra': extra, 'extraH': feed[len(items):] if detalle else None,
                  'hist': len(hist), 'histH': hist if detalle else None,
                  'metaH': META_HIST.get(k, 0), 'nas': k in CONECTADAS}
    return out

H = hoy.isoformat()
res = {
    'fecha': H,
    'marcas': [{'k': k, 'n': n, 'c': c} for k, n, c, rx in MARCAS],
    'hoy': dia(H, True),
    'semana': [],
    'manana': [{'b': i['b'], 't': i['t'], 'f': i['f']} for i in plan.get(manana.isoformat(), [])],
    'ts': int(now.timestamp() * 1000),
}
for d in dias[:7]:
    di = d.isoformat()
    x = dia(di, False)
    tot = sum(v['n'] + v['metaH'] for v in x.values())
    ok = sum(v['ok'] + min(v['hist'], v['metaH']) for v in x.values())
    res['semana'].append({'d': di, 'tot': tot, 'ok': ok, 'pub': sum(v['ok'] + v['extra'] for v in x.values())})
os.makedirs(os.path.dirname(OUT), exist_ok=True)
json.dump(res, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False)
print('cont ok', H, {k: (v['ok'], v['n'], v['hist']) for k, v in res['hoy'].items() if v['n'] or v['hist'] or v['extra']})
