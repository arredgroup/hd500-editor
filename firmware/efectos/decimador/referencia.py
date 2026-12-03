"""Referencia en Python del Decimador (la usa herramientas/probar_efecto.py)."""
import numpy as np
PARAMS = {1: 0.25, 2: 0.75}           # paso (reducción 4x) y mezcla

def referencia(x, p):
    paso, mix = np.float32(p.get(1, 1.0)), p.get(2, 1.0)
    fase, hold, y = np.float32(0), 0.0, np.zeros(len(x))
    for n, v in enumerate(x):
        fase = np.float32(fase + paso)
        if fase - 1 >= 0: fase = np.float32(fase - 1); hold = float(v)
        y[n] = np.float32(np.float32(hold * np.float32(mix)) + np.float32(float(v) * np.float32(1 - mix)))
    return y
