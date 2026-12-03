"""Referencia en Python de Ganancia limpia (la usa herramientas/probar_efecto.py)."""
import numpy as np
PARAMS = {1: 2.0, 2: 0.5}

def referencia(x, p):
    g, m = np.float32(p.get(1, 1.0)), np.float32(p.get(2, 1.0))
    k = np.float32(np.float32(g * m) + np.float32(1 - m))
    return np.asarray(x, np.float32) * k
