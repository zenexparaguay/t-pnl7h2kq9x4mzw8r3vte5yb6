#!/usr/bin/env python3
"""Arma data.txt cifrado. Uso: CC_PW=... python3 tools/build.py /tmp/snap
Cada archivo <clave>.json de la carpeta es la respuesta tal cual de una consulta."""
import json, os, sys, glob, time, subprocess
SALT = '92a1455356041e29'
d = sys.argv[1] if len(sys.argv) > 1 else '/tmp/snap'
here = os.path.dirname(os.path.abspath(__file__))
out = os.path.join(here, '..', 'data.txt')
S = {}
for f in sorted(glob.glob(os.path.join(d, '*.json'))):
    k = os.path.basename(f)[:-5]
    try:
        S[k] = json.load(open(f))
    except Exception as e:
        print('salteo', k, e)
# lo que no se pudo traer esta vez se conserva de la copia anterior
try:
    old = subprocess.run(['openssl', 'enc', '-d', '-aes-256-cbc', '-pbkdf2', '-iter', '100000', '-md', 'sha256',
                          '-S', SALT, '-pass', 'env:CC_PW', '-base64', '-A'], input=open(out, 'rb').read().strip(),
                         capture_output=True, check=True).stdout
    for k, v in json.loads(old)['S'].items():
        if k not in S and not k.startswith('rec'):
            S[k] = v
except Exception as e:
    print('sin copia anterior', e)
# limpiar datos que el panel no usa
for k in ('pPend', 'pReg', 'pCam', 'pEnt'):
    for p in (S.get(k) or {}).get('pedidos', []):
        p.pop('telefono', None); p.pop('cliente', None)
for k, v in list(S.items()):
    if k.startswith('rec') and isinstance(v, dict):
        v['puntos'] = [{'lat': round(float(p['lat']), 5), 'lng': round(float(p.get('lng', p.get('lon'))), 5)}
                       for p in (v.get('puntos') or []) if p.get('lat') is not None]
        for x in list(v.keys()):
            if x not in ('puntos', 'km', 'km_recorridos'):
                v.pop(x)
if 'ubic' in S:
    for e in S['ubic'].get('equipos', []):
        e.pop('mapa', None)
plain = json.dumps({'ts': int(time.time() * 1000), 'S': S}, ensure_ascii=False, separators=(',', ':'))
pw = os.environ['CC_PW']
r = subprocess.run(['openssl', 'enc', '-aes-256-cbc', '-pbkdf2', '-iter', '100000', '-md', 'sha256',
                    '-S', SALT, '-pass', 'env:CC_PW', '-base64', '-A'],
                   input=plain.encode(), capture_output=True, check=True)
open(out, 'wb').write(r.stdout + b'\n')
print('ok', len(plain), 'bytes ->', len(r.stdout), 'claves:', ','.join(sorted(S)))
