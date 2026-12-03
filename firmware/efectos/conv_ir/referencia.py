"""Referencia en Python de la convolución (la usa herramientas/probar_efecto.py): IR de prueba con decaimiento."""
import numpy as np
_rng = np.random.default_rng(11)
H = (_rng.standard_normal(384) * np.exp(-np.arange(384) / 60)).astype(np.float32)
PARAMS = {k: float(H[k]) for k in range(384)}

def referencia(x, p):
    h = np.array([p.get(k, 0.0) for k in range(384)], dtype=np.float64)
    return np.convolve(np.asarray(x, np.float64), h)[:len(x)]
