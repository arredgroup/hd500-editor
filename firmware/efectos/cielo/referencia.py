"""Referencia en Python de la reverb Cielo (la usan herramientas/probar_efecto.py y pruebas/e2e.py).
Reproduce el anillo de 32768 palabras, el orden de las operaciones y el LFO / desplazamientos en float32
(como el DSP); el audio se calcula en float64."""
import numpy as np
PARAMS = {1: 0.4876, 2: 2400.0, 3: 0.3, 4: 0.62, 5: 0.55, 6: 1.0, 7: 12.0, 8: 0.0016755}
DEF = {k: 0.0 for k in range(1, 9)}
N, MASK, PD_SEG, MARGEN = 32768, 0x7FFF, 9632, 32
AP = [241, 421, 613, 887]
LIN = [2423, 2879, 3407, 4027]

def segmentos():
    r, out = PD_SEG, []
    for ln in AP + LIN:
        out.append((r, r + ln)); r = r + ln + MARGEN
    return out[:4], out[4:]

def referencia(x, p):
    q = {**DEF, **p}
    g, pd, c, k, wet, dry, prof, e = (q[i] for i in range(1, 9))
    f = np.float32
    ap, lin = segmentos()
    anillo = np.zeros(N); pos = 0; pdi = int(f(pd))
    sn, cs = f(0), f(1)
    lp = [0.0] * 4
    x = np.asarray(x, np.float64); y = np.zeros(len(x))
    for b in range(len(x) // 16):
        sn = f(sn + f(f(e) * cs)); cs = f(cs - f(f(e) * sn))
        fa, fb = sn, cs; ent, fr = [], []
        for i in range(4):
            v = f(f(f(fa * f(prof)) + f(prof)) + f(lin[i][1]))
            n = int(v); ent.append(n); fr.append(float(f(v - f(n))))
            fa, fb = fb, f(-fa)
        for m in range(16):
            n = 16 * b + m; xv = x[n]
            anillo[pos] = xv
            u = anillo[(pos + pdi) & MASK]
            for w, r in ap:
                d = anillo[(pos + r) & MASK]; wv = u + k * d
                anillo[(pos + w) & MASK] = wv; u = d - k * wv
            for i in range(4):
                a = (pos + ent[i]) & MASK
                s0 = anillo[a]; s1 = anillo[(a + 1) & MASK]
                yv = s0 + (s1 - s0) * fr[i]
                lp[i] = lp[i] + (yv - lp[i]) * c
            a_, b_ = lp[0] + lp[1], lp[0] - lp[1]
            c_, d_ = lp[2] + lp[3], lp[2] - lp[3]
            h = [a_ + c_, b_ + d_, a_ - c_, b_ - d_]
            y[n] = h[3] * wet + xv * dry
            for i in range(4):
                anillo[(pos + lin[i][0]) & MASK] = h[i] * g + u
            pos = (pos - 1) & MASK
    return y
