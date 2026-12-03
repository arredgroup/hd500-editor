#!/usr/bin/env python3
"""sharcsim – ejecuta binarios SHARC (palabras de 6 bytes LE) con el intérprete de MAME (BSD-3)."""
import ctypes, os, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__))
_p = next((os.path.join(HERE, n) for n in ('libsharcsim.dylib', 'libsharcsim.so')
           if os.path.exists(os.path.join(HERE, n))), None)
if _p is None:
    sys.exit('Falta libsharcsim: c++ -O2 -std=c++20 -fPIC -shared -o libsharcsim.dylib sim.cpp sharcops_table_min.cpp')
L = ctypes.CDLL(_p)
L.sim_pm_write48.argtypes = [ctypes.c_uint32, ctypes.c_uint64]
L.sim_pm_read48.argtypes = [ctypes.c_uint32]; L.sim_pm_read48.restype = ctypes.c_uint64
L.sim_simd_count.restype = ctypes.c_long; L.sim_mode1.restype = ctypes.c_uint32; L.sim_set_strict.argtypes = [ctypes.c_int]; L.sim_conflictos.restype = ctypes.c_long
L.sim_pm_write32.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
L.sim_dm_write.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
L.sim_dm_read.argtypes = [ctypes.c_uint32]; L.sim_dm_read.restype = ctypes.c_uint32
L.sim_set_ureg.argtypes = [ctypes.c_int, ctypes.c_uint32]
L.sim_get_ureg.argtypes = [ctypes.c_int]; L.sim_get_ureg.restype = ctypes.c_uint32
L.sim_call.argtypes = [ctypes.c_uint32, ctypes.c_long]; L.sim_call.restype = ctypes.c_long
L.sim_error.restype = ctypes.c_char_p

UREG = {**{f'R{i}': i for i in range(16)}, **{f'F{i}': i for i in range(16)},
        **{f'I{i}': 0x10 + i for i in range(16)}, **{f'M{i}': 0x20 + i for i in range(16)},
        **{f'L{i}': 0x30 + i for i in range(16)}, **{f'B{i}': 0x40 + i for i in range(16)}}
f2u = lambda f: struct.unpack('<I', struct.pack('<f', f))[0]
u2f = lambda u: struct.unpack('<f', struct.pack('<I', u))[0]

class Sharc:
    def __init__(self): L.sim_reset()
    def load_bin(self, path, base):
        d = open(path, 'rb').read()
        for k in range(len(d) // 6): L.sim_pm_write48(base + k, int.from_bytes(d[k*6:k*6+6], 'little'))
    def pm_floats(self, base, vals):
        for k, v in enumerate(vals): L.sim_pm_write32(base + k, f2u(float(v)))
    def dm_floats(self, base, vals):
        for k, v in enumerate(vals): L.sim_dm_write(base + k, f2u(float(v)))
    def dm_read_floats(self, base, n): return [u2f(L.sim_dm_read(base + k)) for k in range(n)]
    def set(self, reg, val): L.sim_set_ureg(UREG[reg], f2u(val) if reg[0] == 'F' else val & 0xffffffff)
    def get(self, reg):
        v = L.sim_get_ureg(UREG[reg]); return u2f(v) if reg[0] == 'F' else v
    def call(self, addr, max_steps=10_000_000):
        n = L.sim_call(addr, max_steps)
        if n < 0: raise RuntimeError('simulación falló: ' + L.sim_error().decode())
        return n
