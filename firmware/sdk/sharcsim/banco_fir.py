#!/usr/bin/env python3
"""Banco de pruebas: ejecuta el FIR ensamblado en el simulador y lo compara con NumPy."""
import sys, numpy as np
from sharcsim import Sharc
BIN = sys.argv[1] if len(sys.argv) > 1 else 'demo_fir.bin'
ORG, X, H, N = 0x93E00, 0x0E1000, 0x0BA000, 512   # datos en bloque 3 / bloque 1 (mapa real del 21369)
rng = np.random.default_rng(1)

def run(x, h):
    s = Sharc(); s.load_bin(BIN, ORG)
    s.dm_floats(X, x); s.pm_floats(H, h)
    for r, v in [('I0', X), ('M1', 1), ('L0', 0), ('I8', H), ('M9', 1), ('L8', 0)]: s.set(r, v)
    n = s.call(ORG)
    return s.get('F12'), n

fallas = 0
# 1) impulsos: x = delta en la posición k -> la salida debe ser exactamente h[k]
h = rng.standard_normal(N).astype(np.float32)
for k in (0, 1, 255, 510, 511):
    x = np.zeros(N, np.float32); x[k] = 1.0
    y, n = run(x, h)
    ok = y == h[k]; fallas += not ok
    print(f'impulso en {k:3d}: simulador={y:+.7f}  esperado={h[k]:+.7f}  {"OK" if ok else "FALLA"}')
# 2) vectores aleatorios: comparar con suma secuencial en float32 y con float64
for t in range(20):
    x = rng.standard_normal(N).astype(np.float32); h = rng.standard_normal(N).astype(np.float32)
    y, n = run(x, h)
    ref64 = float(np.dot(x.astype(np.float64), h.astype(np.float64)))
    err = abs(y - ref64) / max(1e-9, np.sum(np.abs(x.astype(np.float64) * h)))
    ok = err < 1e-6; fallas += not ok
    if t < 3 or not ok: print(f'aleatorio {t:2d}: simulador={y:+.6f}  numpy={ref64:+.6f}  error relativo={err:.1e}  {"OK" if ok else "FALLA"}')
print(f'instrucciones por muestra: {n}  (a 333 MHz y 48 kHz hay ~6.940 ciclos por muestra -> {100*n/6940:.1f} %)')
print('RESULTADO:', 'TODO OK' if fallas == 0 else f'{fallas} FALLAS')
sys.exit(1 if fallas else 0)
