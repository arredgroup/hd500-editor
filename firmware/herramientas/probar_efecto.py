#!/usr/bin/env python3
"""Prueba un efecto en el simulador SHARC, SIN el firmware de Line 6: carga su código, inicializa el estado del
sub-bloque como lo haría el motor de modelos, aplica parámetros y procesa audio por bloques de 16 muestras.
Compara con la referencia en Python del propio efecto (referencia.py: PARAMS y referencia(x, params)) y mide
el coste en % del DSP y los conflictos de acceso a memoria.

Uso: python3 probar_efecto.py ../efectos/decimador [--param 1=0.25 --param 2=0.5] [--estado 0xE0160]

Contrato del sub-bloque (lo que el motor de Line 6 hace con la plantilla [param, inic, proceso, estado, pm, nparams]):
  inic(I0 = estado ya a cero, R8 = 1.0)  -> R0 = bloques de 1K de SDRAM a reservar (0 = ninguno)
  param(I0 = estado, R1 = índice, R0 = valor en coma flotante)
  proceso(I0/B0 = estado, I1/B1 = entrada, I2/B2 = salida, 16 muestras; L1 = L2 = 0 al entrar no está garantizado)"""
import argparse, importlib.util, json, os, sys
import numpy as np
AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(AQUI, '..', 'sdk', 'sharcsim'))
from sharcsim import Sharc, L, f2u, u2f

ENT, SAL = 0xB8260, 0xB8270                       # búferes de prueba en el bloque 1
C = 333e6 * 16 / 48000                            # instrucciones disponibles por bloque de 16 muestras

def num(v): return int(v, 16) if isinstance(v, str) else int(v)

SDRAM_BLOQUE = 0x800

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('carpeta'); ap.add_argument('--param', action='append', default=[])
    ap.add_argument('--estado', default='0xE0160', help='dirección del estado (por defecto la del cab del camino A)')
    ap.add_argument('--muestras', type=int, default=9600)
    a = ap.parse_args()
    man = json.load(open(os.path.join(a.carpeta, 'efecto.json'), encoding='utf-8'))
    sim = {k: num(v) for k, v in man['simbolos'].items()}
    sub = next(p for p in man['plantillas'] if p['tipo'] == 'subbloque')['entrada']
    res = lambda v: sim[v[1:]] if isinstance(v, str) and v.startswith('@') else num(v)
    f_param, f_inic, f_proc, tam = res(sub[0]), res(sub[1]), res(sub[2]), res(sub[3])
    ref = None
    rp = os.path.join(a.carpeta, 'referencia.py')
    if os.path.exists(rp):
        spec = importlib.util.spec_from_file_location('referencia', rp); ref = importlib.util.module_from_spec(spec); spec.loader.exec_module(ref)
    params = dict(getattr(ref, 'PARAMS', {}) if ref else {})
    for p in a.param: k, v = p.split('='); params[int(k, 0)] = float(v)

    s = Sharc(); L.sim_set_strict(1)
    s.load_bin(os.path.join(a.carpeta, man['codigo']['archivo']), num(man['codigo']['org']))
    est = int(a.estado, 16)
    for k in range(tam): L.sim_dm_write(est + k, 0)
    # registro de la instancia (I1): DM(0xA) = primer bloque de 1K libre en la SDRAM, como hace el motor de Line 6
    reg = est + 0x100; L.sim_dm_write(reg + 0xA, SDRAM_BLOQUE)
    for k in range(0x8000): L.sim_dm_write((SDRAM_BLOQUE << 10) + k, 0x7FC00000)     # basura: inic debe limpiar
    s.set('B0', est); s.set('B1', reg); s.set('R8', f2u(1.0)); s.call(f_inic, 50_000_000)
    pide = s.get('R0'); assert pide <= 96, f'inic pide {pide} bloques de SDRAM (la Hall de Line 6 usa ~90)'
    if pide: print(f'SDRAM: {pide} bloques de 1K ({pide * 1024} palabras) desde {SDRAM_BLOQUE << 10:#x}')
    for k, v in sorted(params.items()):
        s.set('B0', est); s.set('R1', k); s.set('R0', f2u(v)); s.call(f_param)

    rng = np.random.default_rng(5); T = a.muestras - a.muestras % 16; t = np.arange(T) / 48000
    x = (0.3 * rng.standard_normal(T) + 0.4 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    y = np.zeros(T, np.float32); instr = 0; c0 = L.sim_conflictos()
    for b in range(T // 16):
        for k in range(16): L.sim_dm_write(ENT + k, f2u(float(x[16 * b + k])))
        for r, v in (('B0', est), ('B1', ENT), ('B2', SAL), ('I7', 0xB8400)): s.set(r, v)
        instr += s.call(f_proc, 5_000_000)
        y[16 * b:16 * b + 16] = [u2f(L.sim_dm_read(SAL + k)) for k in range(16)]
    nb = T // 16
    print(f'{man["nombre"]}: {instr / nb:.0f} instrucciones por bloque ({100 * instr / nb / C:.2f} % del DSP), '
          f'{(L.sim_conflictos() - c0) / nb:.1f} conflictos de memoria por bloque')
    if ref is None:
        print('sin referencia.py: no se compara'); return 0
    yr = np.asarray(ref.referencia(x, params), dtype=np.float64)
    err = 20 * np.log10(np.linalg.norm(y - yr) / max(np.linalg.norm(yr), 1e-30) + 1e-30)
    ok = err < -100
    print(f'salida vs referencia.py: {err:.1f} dB -> {"OK" if ok else "REVISAR"}')
    return 0 if ok else 1

if __name__ == '__main__':
    sys.exit(main())
