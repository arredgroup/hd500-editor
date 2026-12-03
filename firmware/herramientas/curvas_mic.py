#!/usr/bin/env python3
"""Genera firmware/herramientas/curvas_mic.json: color medio de cada micrófono del pedal RELATIVO al '57 On Axis'
(dB en bandas de 1/3 de octava), a partir de IR medidas de los cabs GRATUITOS de tu propia pedalera
(sdk/sharcsim/medir_cabs.py; las medidas no se distribuyen). Para cada cab se calcula la diferencia de cada mic
contra el 57 On Axis del mismo cab; se promedia en dB entre cabs y se suaviza entre bandas vecinas.
El editor usa estas curvas para crear, desde UNA IR, las 8 variantes de micrófono de un cab IR.
Uso: python3 curvas_mic.py carpeta_con_wavs_medidos"""
import glob, json, os, re, sys
import numpy as np
from scipy.io import wavfile
MICS = ['57 On Axis', '57 Off Axis', '409 Dyn', '421 Dyn', '4038 Ribbon', '121 Ribbon', '67 Cond', '87 Cond']
PAGO = {0x1070013, 0x1070014, 0x1070015, 0x1070016}          # cabs de los paquetes de pago: no se usan
cab = {}
for f in glob.glob(os.path.join(sys.argv[1], '*.wav')):
    m = re.match(r'([0-9a-f]{8})_.*__(\d)_', os.path.basename(f))
    if m and int(m.group(1), 16) not in PAGO: cab.setdefault(m.group(1), {})[int(m.group(2))] = wavfile.read(f)[1].astype(float)
cab = {k: v for k, v in cab.items() if len(v) == 8}
N = 8192; fr = np.fft.rfftfreq(N, 1 / 48000)
cent = 1000 * 2 ** (np.arange(-15, 14) / 3); cent = cent[cent < 17000]
def bandas(h):
    H = np.abs(np.fft.rfft(h, N)) ** 2
    return np.array([10 * np.log10(np.mean(H[(fr >= c / 2 ** (1 / 6)) & (fr < c * 2 ** (1 / 6))]) + 1e-20) for c in cent])
curvas = []
for k in range(8):
    d = np.mean([bandas(v[k]) - bandas(v[0]) for v in cab.values()], axis=0)
    d = np.convolve(np.pad(d, 1, mode='edge'), [0.25, 0.5, 0.25], mode='valid')       # suavizado entre bandas
    curvas.append([round(float(np.clip(x, -12, 12)), 2) for x in d])
out = {'_nota': f'Generado por curvas_mic.py con {len(cab)} cabs gratuitos medidos en la pedalera. dB relativos al 57 On Axis.',
       'hz': [round(float(c), 1) for c in cent], 'mics': MICS, 'db': curvas}
json.dump(out, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'curvas_mic.json'), 'w'), indent=1)
print(f'{len(cab)} cabs; curvas_mic.json escrito')
