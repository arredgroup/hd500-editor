"""Valida el modo SIMD del simulador: cada sección 0x90ADA (biquad SIMD de Line 6, 2 muestras por vuelta
usando PEx y PEy) debe coincidir con un biquad directo calculado en NumPy con sus 5 coeficientes."""
import io, contextlib, sys, numpy as np
from scipy.signal import lfilter
from arranque import boot
from alimentar import palabras, enviar
from sharcsim import L, u2f, f2u
s=boot(verbose=False)
with contextlib.redirect_stdout(io.StringIO()): enviar(s,palabras(sys.argv[1]))
st=0xe0160; n=L.sim_dm_read(st)
E_=[[L.sim_dm_read(st+0x3f+5*i+k) for k in range(5)] for i in range(n)]
BUF=0xB8260
rng=np.random.default_rng(0); x=rng.standard_normal(16*64).astype(np.float32)*0.3
peor=0
for i,(a,pm,bi,bo,fn) in enumerate(E_):
    if fn!=0x90ada: continue
    c=[u2f(L.sim_dm_read(a+k)) for k in range(5)]
    # estado de la sección a cero para comparar desde reposo
    for k in range(5,6): pass
    sv=[L.sim_dm_read(a+k) for k in range(0x14)]
    y=np.zeros_like(x)
    for blk in range(len(x)//16):
        for k in range(16): L.sim_dm_write(BUF+k,f2u(float(x[blk*16+k])))
        s.set('B0',a); s.set('B8',pm); s.set('B1',BUF); s.set('B2',BUF); s.set('I7',0xB8400)
        s.call(fn,100000)
        y[blk*16:blk*16+16]=[u2f(L.sim_dm_read(BUF+k)) for k in range(16)]
    b=[c[4],c[2],c[0]]; aa=[1,-c[3],-c[1]]
    yr=lfilter(b,aa,x.astype(np.float64))
    e=np.linalg.norm(y-yr)/np.linalg.norm(yr); peor=max(peor,e)
    print(f'sección {i:2d} f={u2f(sv[6]):8.1f} Hz  ganancia={u2f(sv[7]):5.1f} dB  Q={u2f(sv[8]):.3f}   error vs biquad NumPy = {e:.1e}')
print('RESULTADO:', 'OK' if peor<1e-4 else 'DIFERENCIA', f'(peor {peor:.1e})')
