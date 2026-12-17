#!/usr/bin/env python3
"""Arma /tmp/snap/cont.json para la pantalla de Contenidos.

Uso: CC_PW=... python3 tools/contenidos.py <carpeta_tablero> <pubs.json> <salida> [tiktok.json] [youtube.json]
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
    ('sk', 'Sankom', '#ff4d8d', r'sankom(?! ?global)'),
    ('skg', 'Sankom Global', '#ff9ec0', r'sankom ?global'),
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
TT = sys.argv[4] if len(sys.argv) > 4 else ''
YT = sys.argv[5] if len(sys.argv) > 5 else ''
pub = {}   # dia -> marca -> red -> tipo -> [horas]   (red: Meta, TikTok, YouTube)
def poner(d, b, red, tipo, h):
    pub.setdefault(d, {}).setdefault(b, {}).setdefault(red, {}).setdefault(tipo, []).append(h)
def leer(path):
    try:
        return json.load(open(path, encoding='utf-8')) if path and os.path.exists(path) else {}
    except Exception as e:
        print('sin leer', path, e); return {}
def marca_de(txt):
    txt = (txt or '').lower()
    return next((k for k, n, c, rx in MARCAS if re.search(rx, txt)), None)
def local(ts, utc):
    t = datetime.datetime.fromisoformat(str(ts).replace('Z', '').replace('T', ' ')[:19])
    if utc:
        t = t.replace(tzinfo=datetime.timezone.utc).astimezone(TZ)
    return t.strftime('%Y-%m-%d'), t.strftime('%H:%M')

# Meta: Facebook e Instagram suelen llevar la misma pieza; por día y tipo se toma la red que más tenga
# Meta: Facebook e Instagram suelen llevar la misma pieza. Por día y marca se toma la fuente que más publicaciones vea:
# Facebook o Instagram según el NAS, o el perfil público de Instagram revisado en el navegador (tools/ig.json).
feed, hist = {}, {}
TIPO = {'reel': 'Reel', 'video': 'Reel', 'carrusel': 'Carrusel', 'p': 'Posteo'}
for x in leer(PUBS).get('publicaciones') or []:
    b = marca_de(x.get('cuenta'))
    if not b or not x.get('publicada'):
        continue
    d, h = x['publicada'][:10], x['publicada'][11:16]
    if x.get('tipo') == 'historia':
        hist.setdefault((d, b), {}).setdefault(x.get('red') or '', []).append(h)
    else:
        feed.setdefault((d, b), {}).setdefault(x.get('red') or '', []).append((TIPO.get(x.get('tipo'), 'Posteo'), h))
IG = leer(os.path.join(HERE, 'ig.json'))
IG_HANDLES = {'lahoradelascompras': 'lhc', 'sankomflorida': 'sk', 'powerfit.paraguay': 'pf', 'newagesystem': 'na',
              'multigympy': 'mg', 'zenexpy': 'zx', 'bitacora.py': 'bit', 'amar.studio.py': 'amar', 'plaquiapy': 'pq', 'trustvaultpy': 'tv', 'sankomglobal': 'skg'}
for hd, v in (IG.get('cuentas') or {}).items():
    b = IG_HANDLES.get(hd.lower().strip('@'))
    if not b:
        continue
    for tp, ts in v.get('posts') or []:
        feed.setdefault((ts[:10], b), {}).setdefault('igweb', []).append((TIPO.get(tp, 'Posteo'), ts[11:16]))
    for ts in v.get('hist') or []:
        hist.setdefault((ts[:10], b), {}).setdefault('igweb', []).append(ts[11:16])
for (d, b), porred in feed.items():
    for tipo, h in sorted(max(porred.values(), key=len), key=lambda x: x[1]):
        poner(d, b, 'Meta', tipo, h)
for (d, b), porred in hist.items():
    for h in sorted(max(porred.values(), key=len)):
        poner(d, b, 'Meta', 'Historia', h)
# TikTok y YouTube (hoy el NAS solo tiene los de La Hora)
TTJ = leer(TT)
for v in TTJ.get('videos') or []:
    ts = v.get('create_time') or v.get('fecha') or v.get('publicado') or v.get('created_at')
    if not ts: continue
    try: d, h = local(ts, False)
    except Exception: continue
    b = marca_de(v.get('cuenta') or v.get('nombre_cuenta')) or 'lhc'
    poner(d, b, 'TikTok', 'Video', h)
for v in leer(YT).get('videos') or []:
    if v.get('visibilidad') not in ('public', 'unlisted') or not v.get('publicado'): continue
    try: d, h = local(v['publicado'], True)
    except Exception: continue
    poner(d, 'lhc', 'YouTube', 'Short' if (v.get('duracion_seg') or 999) <= 180 else 'Video', h)
VERIF = {'Meta': CONECTADAS | set(IG_HANDLES.values()), 'TikTok': {'lhc'}, 'YouTube': {'lhc'}}

def redes(i):
    """En qué redes sale cada pieza del plan (lo que pide el Tablero: FB+IG, TikTok y Shorts)."""
    t = (i['t'] or '').lower()
    if i['b'] == 'amar':
        return [('Meta', i['f'])]
    if 'solo youtube' in t:
        return [('YouTube', 'Video')]
    out = [('Meta', i['f']), ('TikTok', 'Carrusel' if i['f'] == 'Carrusel' else 'Video')]
    if i['f'] != 'Carrusel':
        out.append(('YouTube', 'Short'))
    if 'linkedin' in t or i['b'] in ('na',) and 'linkedin' in (i.get('p') or '').lower():
        out.append(('LinkedIn', 'Posteo'))
    return out

def dia(d, detalle):
    out = {}
    for k, n, c, rx in MARCAS:
        items = [i for i in plan.get(d, []) if i['b'] == k]
        P = pub.get(d, {}).get(k, {})
        # lo publicado en cada red, para ir tildando las piezas en orden
        resto = {red: sorted(h for tipo, hs in tps.items() if tipo != 'Historia' for h in hs) for red, tps in P.items()}
        L, n_tot, n_ok = [], 0, 0
        for i in items:
            lines = []
            for red, tipo in redes(i):
                h = resto.get(red, []).pop(0) if resto.get(red) else None
                via = 'nas' if h else ('mano' if i['chk'] else None)
                lines.append({'r': red, 'f': tipo, 'ok': bool(via), 'h': h, 'v': k in VERIF.get(red, set())})
            n_tot += len(lines); n_ok += sum(1 for x in lines if x['ok'])
            L.append({'t': i['t'], 'p': i['p'], 'f': i['f'], 'lines': lines})
        extra = [{'r': red, 'f': ('Posteo' if red == 'Meta' else red), 'h': h} for red, hs in resto.items() for h in hs]
        hist = sorted(P.get('Meta', {}).get('Historia', []))
        meta_h = META_HIST.get(k, 0)
        out[k] = {'plan': L if detalle else None, 'n': n_tot + meta_h, 'ok': n_ok + min(len(hist), meta_h),
                  'extra': extra if detalle else len(extra), 'hist': hist if detalle else len(hist),
                  'metaH': meta_h, 'nas': k in VERIF['Meta']}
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
    x = dia(d.isoformat(), False)
    res['semana'].append({'d': d.isoformat(), 'tot': sum(v['n'] for v in x.values()), 'ok': sum(v['ok'] for v in x.values())})
os.makedirs(os.path.dirname(OUT), exist_ok=True)
json.dump(res, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False)
print('cont ok', H, {k: (v['ok'], v['n']) for k, v in res['hoy'].items() if v['n']})
