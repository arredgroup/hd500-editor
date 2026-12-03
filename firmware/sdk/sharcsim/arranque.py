import re, ctypes
from dspimage import load_dsp
from sharcsim import L
L.sim_pc.restype = ctypes.c_uint32
import os
HERE = os.path.dirname(os.path.abspath(__file__))
import sys
sys.path.insert(0, os.path.join(HERE, '..', 'sharcasm'))
L.sim_pm_read48.restype = ctypes.c_uint64

def llamadas_reset():
    """Rutinas de inicialización que llama el código de reset (0x901CF-0x901E3), leídas del programa ya
    cargado con el desensamblador del SDK (no se distribuye ningún listado del programa de Line 6)."""
    import sharcasm as S
    out = []
    for a in range(0x901cf, 0x901e4):
        out += [int(m, 16) for m in re.findall(r'CALL \(0x([0-9A-F]+)\)', S.oracle(a, L.sim_pm_read48(a)))]
    return out
def boot(verbose=True):
    s = load_dsp()
    s.set('I7', 0)
    for c in llamadas_reset():
        if c == 0x90202:      # configura la SDRAM y la borra (4,16 M palabras): la memoria simulada ya empieza en cero
            if verbose: print(f'{c:06X}: omitida (borrado de SDRAM)')
            continue
        try:
            n = s.call(c, 3_000_000)
            if verbose: print(f'{c:06X}: OK  {n} instrucciones')
        except RuntimeError as e:
            if verbose: print(f'{c:06X}: {e}')
    return s
if __name__ == '__main__': boot()
