"""Referencia en Python del motor de overdrive (la usa herramientas/probar_efecto.py y pruebas/e2e.py)."""
import numpy as np
PARAMS = {1: 0.99, 2: 20.0, 3: 0.25, 4: 1.2, 5: 0.5, 6: 0.3, 7: 0.9, 8: 0.8, 9: 1.5}
DEF = {1: 1.0, 2: 1.0, 3: 0.0, 4: 1.0, 5: 1.0, 6: 0.0, 7: 1.0, 8: 1.0, 9: 1.0}

def referencia(x, p):
    q = {**DEF, **p}
    a, g, b, t, c, cb, db, lv, k = (q[i] for i in (1, 2, 3, 4, 5, 6, 7, 8, 9))
    h = x1 = u1 = F1 = lp = o1 = e = 0.0
    y = np.zeros(len(x))
    for n, xv in enumerate(np.asarray(x, np.float64)):
        h = a * (h + xv - x1); x1 = xv
        u = g * h + b
        uc = min(1.0, max(-1.0, u))
        F = uc * uc / 2 - uc ** 4 / 12 + 2 / 3 * (abs(u) - abs(uc))
        d = u - u1
        if abs(d) >= 1e-3: s = (F - F1) / d
        else:
            m = min(1.0, max(-1.0, (u + u1) / 2)); s = m - m ** 3 / 3
        u1, F1 = u, F
        s *= k
        lp += c * (s - lp); z = lp + t * (s - lp)
        o = db * z + cb * xv
        e = o - o1 + 0.995 * e; o1 = o
        y[n] = lv * e
    return y
