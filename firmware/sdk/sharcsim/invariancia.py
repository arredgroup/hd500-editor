"""Comprueba que el bloque simulado es lineal e invariante en el tiempo: la respuesta a un impulso
debe ser la misma (desplazada) caiga el impulso en muestra par o impar del bloque de 16 (SIMD procesa
pares de muestras: un error en PEy se vería como respuestas distintas)."""
import sys, numpy as np
from bloque_real import BloqueReal
b=BloqueReal(sys.argv[1]); b.proceso(np.zeros(4800))
N=4096; hs=[]
for off in [0,1,2,7,8,15]:
    b.proceso(np.zeros(3200))           # deja morir la cola anterior
    x=np.zeros(N+16); x[off]=0.5
    y=b.proceso(x)/0.5; hs.append((off,y[off:off+N]))
ref=hs[0][1]
for off,h in hs[1:]:
    print(f'impulso en muestra {off:2d}: diferencia relativa con muestra 0 = {np.linalg.norm(h-ref)/np.linalg.norm(ref):.2e}')
