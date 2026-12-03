"""Carga el programa DSP real de la POD HD (extraído con sharc_ldr.py) en el simulador."""
import os, struct
from sharcsim import Sharc, L
HERE = os.path.dirname(os.path.abspath(__file__))
D = os.environ.get('DSP_OUT', os.path.join(HERE, '..', '..', 'etapa3', 'dsp_out'))      # descomprimir dsp_programa.zip
ARM = os.environ.get('ARM_IMG', os.path.join(HERE, '..', '..', 'ghidra', 'arm_img2.bin'))

def load_flujo(s, path):
    """Carga en el orden real el flujo que el ARM manda al DSP (palabras capturadas con arm_arranque.py):
    núcleo de 0x180 palabras y luego bloques hasta FINAL_INIT, cuyo cuerpo es la tabla de vectores."""
    d = open(path, 'rb').read(); o = 0x600; SZ = {3: 2, 4: 4, 5: 6, 6: 8}
    while True:
        t, c, a = struct.unpack_from('<3I', d, o); o += 12
        if t == 0:
            for k in range(256): L.sim_pm_write48(0x90000 + k, int.from_bytes(d[o + 6 * k:o + 6 * k + 6], 'little'))
            return s
        n = c * SZ.get(t, 0); x = d[o:o + n]
        if t == 5:
            for k in range(c): L.sim_pm_write48(a + k, int.from_bytes(x[6 * k:6 * k + 6], 'little'))
        elif t == 4:
            for k in range(c): L.sim_dm_write(a + k, struct.unpack_from('<I', x, 4 * k)[0])
        elif t == 3:
            for k in range(c): L.sim_dm_write(a + k, struct.unpack_from('<H', x, 2 * k)[0])
        elif t in (1, 2):
            for k in range(c):
                if t == 1: L.sim_dm_write(a + k, 0)
                else: L.sim_pm_write48(a + k, 0)
        o += ((c + 1) // 2) * 12 if t == 5 else (n + 3) & ~3

def load_dsp(s=None):
    s = s or Sharc()
    if os.environ.get('DSP_FLUJO'): return load_flujo(s, os.environ['DSP_FLUJO'])
    img = open(ARM, 'rb').read(); st = 0x805a3448 - 0x80580000
    body = img[st + 0x600: st + 0x600 + 0xc21a * 4]
    ivt = body[-0x600:]                                   # FINAL_INIT -> tabla de vectores en 0x90000
    for k in range(256): L.sim_pm_write48(0x90000 + k, int.from_bytes(ivt[k*6:k*6+6], 'little'))
    for f in sorted(os.listdir(D)):
        if not f.endswith('.bin') or f == 'kernel.bin': continue
        kind, addr = f[:-11], int(f[-10:-4], 16)
        d = open(os.path.join(D, f), 'rb').read()
        if kind == 'INIT_L48':
            for k in range(len(d) // 6): L.sim_pm_write48(addr + k, int.from_bytes(d[k*6:k*6+6], 'little'))
        elif kind == 'INIT_L32':
            for k in range(len(d) // 4): L.sim_dm_write(addr + k, struct.unpack_from('<I', d, k*4)[0])
        elif kind == 'INIT_L16':
            for k in range(len(d) // 2): L.sim_dm_write(addr + k, struct.unpack_from('<H', d, k*2)[0])
    return s
