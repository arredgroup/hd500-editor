#!/usr/bin/env python3
"""
sharcasm – ensamblador SHARC (ADSP-2136x, núcleo compatible 2106x) con validación de bits.

Sintaxis: la misma que imprime el desensamblador de MAME (sharc_dasm.cpp), más:
  - etiquetas "nombre:" y comentarios ";" o "//"
  - ".org 0xDIRECCION" para fijar la dirección (palabras de 48 bits)
  - en JUMP/CALL/DO se puede escribir (etiqueta) en vez de (0x........)
  - JUMP/CALL directos se codifican con dirección absoluta (como el ensamblador de ADI);
    "(LA)" activa el bit 38 (abortar bucle), obligatorio si el salto sale de un bucle DO
  - en "DO (etiqueta)", la etiqueta marca la ÚLTIMA instrucción del bucle (semántica SHARC)

Garantías:
  1. Ida y vuelta: cada instrucción producida se vuelve a desensamblar con el código de MAME (independiente
     de este ensamblador) y su texto debe ser idéntico al de entrada; si no, el ensamblado se aborta.
  2. Falla cerrado: si varias codificaciones distintas producen el mismo texto (bits que el desensamblador
     no muestra, p. ej. modificadores de la multiplicación entera), la instrucción se rechaza.
  3. Bits ocultos conocidos: LA (bit 38 de los saltos) se pide explícitamente y se verifica que todo salto
     que sale de un bucle DO lo lleve.
  4. validar_corpus.py reensambla el programa DSP de Line 6 (hecho con las herramientas de ADI) y exige
     bits idénticos.
"""
import ctypes, os, re, sys, struct

HERE = os.path.dirname(os.path.abspath(__file__))
_libpath = next((os.path.join(HERE, n) for n in ('liboracle.dylib', 'liboracle.so')
                 if os.path.exists(os.path.join(HERE, n))), None)
if _libpath is None:
    sys.exit('Falta liboracle: compila con  c++ -O2 -std=c++17 -fPIC -shared -include emu.h '
             '-o liboracle.dylib oracle.cpp sharc_dasm.cpp')
_lib = ctypes.CDLL(_libpath)
_lib.sd_dis.argtypes = [ctypes.c_uint32, ctypes.c_uint64, ctypes.c_char_p, ctypes.c_int]
_lib.sd_solve_compute.argtypes = [ctypes.c_char_p, ctypes.POINTER(ctypes.c_uint32), ctypes.c_int,
                                  ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32)]
_lib.sd_count_compute.argtypes = [ctypes.c_char_p, ctypes.POINTER(ctypes.c_uint32), ctypes.c_int,
                                  ctypes.c_uint32, ctypes.c_int, ctypes.POINTER(ctypes.c_uint32)]

def oracle(pc, op):
    """Texto que produce el desensamblador de MAME para la instrucción `op` en la dirección `pc`."""
    buf = ctypes.create_string_buffer(512)
    _lib.sd_dis(pc, op, buf, 512)
    return buf.value.decode()

class AsmError(Exception):
    pass

# ---------------------------------------------------------------- tablas (copiadas de sharc_dasm.cpp)
UREG = {}
for i in range(16):
    UREG[f'R{i}'] = i; UREG[f'I{i}'] = 0x10 + i; UREG[f'M{i}'] = 0x20 + i
    UREG[f'L{i}'] = 0x30 + i; UREG[f'B{i}'] = 0x40 + i
    UREG[f'S{i}'] = 0x50 + i                     # PEy (2136x)
# Registros de sistema con los códigos del 2116x/2136x (ADSP-21160 ISR, tabla 1-11). MAME usa el mapa del 2106x.
for n, v in {'FADDR': 0x60, 'DADDR': 0x61, 'PC': 0x63, 'PCSTK': 0x64, 'PCSTKP': 0x65, 'LADDR': 0x66,
             'CURLCNTR': 0x67, 'LCNTR': 0x68, 'EMUCLK': 0x69, 'EMUCLK2': 0x6a, 'PX': 0x6b, 'PX1': 0x6c, 'PX2': 0x6d,
             'TPERIOD': 0x6e, 'TCOUNT': 0x6f, 'USTAT1': 0x70, 'USTAT2': 0x71, 'MODE1': 0x72, 'MMASK': 0x73,
             'MODE2': 0x74, 'FLAGS': 0x75, 'ASTATX': 0x76, 'ASTATY': 0x77, 'STKYX': 0x78, 'STKYY': 0x79,
             'IRPTL': 0x7a, 'IMASK': 0x7b, 'IMASKP': 0x7c, 'LIRPTL': 0x7d, 'USTAT3': 0x7e, 'USTAT4': 0x7f}.items():
    UREG[n] = v
COND_IF = ["EQ", "LT", "LE", "AC", "AV", "MV", "MS", "SV", "SZ", "FLAG0_IN", "FLAG1_IN", "FLAG2_IN",
           "FLAG3_IN", "TF", "BM", "NOT LCE", "NE", "GE", "GT", "NOT AC", "NOT AV", "NOT MV", "NOT MS",
           "NOT SV", "NOT SZ", "NOT FLAG0_IN", "NOT FLAG1_IN", "NOT FLAG2_IN", "NOT FLAG3_IN", "NOT TF", "NBM"]
COND_DO = COND_IF[:15] + ["LCE"] + COND_IF[16:] + ["FOREVER"]
BOP = {'SET': 0, 'CLEAR': 1, 'TOGGLE': 2, 'TEST': 4, 'XOR': 5}
SREG = {n: v & 0xf for n, v in UREG.items() if 0x70 <= v <= 0x7f}

SYSTEM_REGS_OK = False   # se puede activar con --registros-sistema (bajo tu responsabilidad)

def ureg(name):
    if name not in UREG: raise AsmError(f'registro desconocido: {name}')
    v = UREG[name]
    if 0x60 <= v < 0x80 and not SYSTEM_REGS_OK:
        raise AsmError(f'registro de sistema {name}: escribirlo cambia el modo del DSP (SIMD, bancos alternos, '
                       f'interrupciones). Bloqueado por seguridad; actívalo con --registros-sistema.')
    return v

def dag(name, kind, group):
    """I/M de DAG1 (0-7) o DAG2 (8-15) -> campo de 3 bits."""
    m = re.fullmatch(kind + r'(\d+)', name)
    if not m: raise AsmError(f'se esperaba {kind}n: {name}')
    n = int(m.group(1))
    if group == 1 and not 0 <= n <= 7: raise AsmError(f'{name} no es del DAG1 (0-7)')
    if group == 2 and not 8 <= n <= 15: raise AsmError(f'{name} no es del DAG2 (8-15)')
    return n & 7

def dreg(name):
    m = re.fullmatch(r'R(\d+)', name)
    if not m or int(m.group(1)) > 15: raise AsmError(f'se esperaba R0-R15: {name}')
    return int(m.group(1))

def num(s):
    s = s.strip()
    neg = s.startswith('-')
    v = int(s[1:] if neg else s, 0)
    return -v if neg else v

# ---------------------------------------------------------------- campo de cálculo (23 bits)
def _shape(t):
    t = re.sub(r'MR[0-2][FB]', 'MR#', t)
    return re.sub(r'0x[0-9A-Fa-f]+|\d+', '#', t)

_SHAPES = None
def _build_shapes():
    """Forma de texto -> lista de (bits fijos, máscara libre), sacada del propio oráculo."""
    global _SHAPES
    _SHAPES = {}
    base = (0x01 << 40) | (31 << 33)
    for cu in range(3):
        for op in range(256):
            comp = (cu << 20) | (op << 12)
            t = oracle(0, base | comp) if comp else ''
            if t and '???' not in t:
                _SHAPES.setdefault(_shape(t), []).append((comp, 0x00000fff))
    for mop in range(64):
        comp = (1 << 22) | (mop << 16)
        t = oracle(0, base | comp)
        if '???' not in t:
            _SHAPES.setdefault(_shape(t), []).append((comp, 0x0000ffff))

_COMP_CACHE = {}
class AmbiguousError(AsmError):
    pass

def encode_compute(text):
    """Codifica un cálculo. Falla cerrado: si más de un valor de 23 bits produce el mismo texto
    (el desensamblador no muestra algún modificador), se rechaza en vez de adivinar."""
    text = text.strip()
    if text in _COMP_CACHE:
        v = _COMP_CACHE[text]
        if isinstance(v, AsmError): raise v
        return v
    if _SHAPES is None: _build_shapes()
    cands = _SHAPES.get(_shape(text))
    if not cands:
        e = AsmError(f'operación de cálculo no soportada: "{text}"'); _COMP_CACHE[text] = e; raise e
    found = (ctypes.c_uint32 * 64)(); total = 0; first = None; todos = []
    for mask in sorted({m for _, m in cands}):
        fixed = [c for c, m in cands if m == mask]
        arr = (ctypes.c_uint32 * len(fixed))(*fixed)
        n = _lib.sd_count_compute(text.encode(), arr, len(fixed), mask, 64, found)
        if n and first is None: first = found[0]
        todos += list(found)[:min(n, 64)]
        total += n
    # Operaciones de un solo operando (RECIPS, RSQRTS, ABS...): el campo Ry (bits 3..0) no se usa ni se muestra.
    # Si todas las codificaciones válidas difieren SÓLO en ese campo, son equivalentes: se elige Ry = Rx.
    m1 = re.fullmatch(r'[FR]\d+ = (RECIPS|RSQRTS|ABS|MANT|LOGB|TRUNC|FIX|FLOAT|PASS|-)\s?[FR](\d+)', text)
    if total > 1 and m1 and len(todos) == total and len({c & ~0xF for c in todos}) == 1:
        rx = int(m1.group(2)); elegido = (todos[0] & ~0xF) | rx
        if elegido in todos: _COMP_CACHE[text] = elegido; return elegido
    if total == 0:
        e = AsmError(f'no encontré codificación para el cálculo "{text}"')
    elif total > 1:
        e = AmbiguousError(f'cálculo ambiguo (≥{total} codificaciones con el mismo texto; el '
                           f'desensamblador no muestra algún modificador): "{text}"')
    else:
        _COMP_CACHE[text] = first; return first
    _COMP_CACHE[text] = e; raise e

# ---------------------------------------------------------------- utilidades de análisis
def split_if(t):
    m = re.match(r'IF (.+?), (.*)$', t)
    if m and m.group(1) in COND_IF: return COND_IF.index(m.group(1)), m.group(2)
    return 31, t

def split_comp_tail(t, tail_re):
    """Separa '[cálculo,  ]resto' donde resto cumple tail_re. Devuelve (comp, match_del_resto)."""
    m = re.fullmatch(tail_re, t)
    if m: return 0, m
    for k in [i for i in range(len(t)) if t.startswith(',  ', i)]:
        head, rest = t[:k], t[k + 3:]
        m = re.fullmatch(tail_re, rest)
        if m and head:
            try: return encode_compute(head), m
            except AmbiguousError: raise
            except AsmError: continue
    return None, None

W = r'([A-Z0-9_]+)'
H = r'(-?0x[0-9A-Fa-f]+)'

def rel24(target, pc):
    d = target - pc
    if not -(1 << 23) <= d < (1 << 23): raise AsmError('salto relativo fuera de rango')
    return d & 0xffffff

# ---------------------------------------------------------------- codificadores por tipo
def enc_type1(t, pc):        # cálculo + dos movimientos DM/PM (tipo 1)
    tail = (rf'(?:DM\({W}, {W}\) = R(\d+)|R(\d+) = DM\({W}, {W}\)), '
            rf'(?:PM\({W}, {W}\) = R(\d+)|R(\d+) = PM\({W}, {W}\))')
    comp, m = split_comp_tail(t, tail)
    if m is None: return []
    g = m.groups()
    if g[0]: dmd, dmi, dmm, dr = 1, g[0], g[1], int(g[2])
    else:    dmd, dr, dmi, dmm = 0, int(g[3]), g[4], g[5]
    if g[6]: pmd, pmi, pmm, pr = 1, g[6], g[7], int(g[8])
    else:    pmd, pr, pmi, pmm = 0, int(g[9]), g[10], g[11]
    op = (0b001 << 45) | (dmd << 44) | (dag(dmi, 'I', 1) << 41) | (dag(dmm, 'M', 1) << 38) | (pmd << 37) \
         | (dr << 33) | (dag(pmi, 'I', 2) << 30) | (dag(pmm, 'M', 2) << 27) | (pr << 23) | comp
    return [op]

def enc_type2(t, pc):        # cálculo condicional (tipo 2)
    cond, rest = split_if(t)
    try: comp = encode_compute(rest)
    except AmbiguousError: raise
    except AsmError: return []
    return [(0x01 << 40) | (cond << 33) | comp]

def _pm_dm_ureg(rest):
    """Formas de pm_dm_ureg. Devuelve (g, d, i, m, ureg, u)."""
    for pat, d, post, dst in [(rf'(DM|PM)\({W}, {W}\) = {W}', 1, None, None),
                              (rf'{W} = (DM|PM)\({W}, {W}\)', 0, None, None)]:
        mm = re.fullmatch(pat, rest)
        if not mm: continue
        if d: mem, a, b, r = mm.groups()
        else: r, mem, a, b = mm.groups()
        g = 1 if mem == 'PM' else 0; grp = 2 if g else 1
        if a.startswith('I'): u, i, m = 1, dag(a, 'I', grp), dag(b, 'M', grp)
        else:                 u, i, m = 0, dag(b, 'I', grp), dag(a, 'M', grp)
        return g, d, i, m, ureg(r), u
    return None

def enc_type3(t, pc):        # cálculo + ureg <-> DM/PM con modificación por registro (tipo 3)
    cond, rest = split_if(t)
    tail = r'((?:DM|PM)\([A-Z0-9_]+, [A-Z0-9_]+\) = [A-Z0-9_]+|[A-Z0-9_]+ = (?:DM|PM)\([A-Z0-9_]+, [A-Z0-9_]+\))'
    comp, m = split_comp_tail(rest, tail)
    if m is None: return []
    r = _pm_dm_ureg(m.group(1))
    if r is None: return []
    g, d, i, mm, u_reg, u = r
    return [(0b010 << 45) | (u << 44) | (i << 41) | (mm << 38) | (cond << 33) | (g << 32) | (d << 31)
            | (u_reg << 23) | comp]

def _imm6(s):
    v = num(s)
    if not -32 <= v <= 31: raise AsmError('desplazamiento de 6 bits fuera de rango')
    return v & 0x3f

def enc_type4(t, pc):        # cálculo + dreg <-> DM/PM con modificación inmediata (tipo 4)
    cond, rest = split_if(t)
    pats = [  # (regex, d, u, orden de grupos)
        (rf'(DM|PM)\({W}, {H}\) = {W}', 1, 1, 'mid'), (rf'{W} = (DM|PM)\({W}, {H}\)', 0, 1, 'rmid'),
        (rf'(DM|PM)\({H}, {W}\) = {W}', 1, 0, 'mdi'), (rf'{W} = (DM|PM)\({H}, {W}\)', 0, 0, 'rmdi')]
    for pat, d, u, kind in pats:
        comp, mm = split_comp_tail(rest, pat)
        if mm is None: continue
        g_ = mm.groups()
        if kind == 'mid':  mem, i, data, r = g_
        if kind == 'rmid': r, mem, i, data = g_
        if kind == 'mdi':  mem, data, i, r = g_
        if kind == 'rmdi': r, mem, data, i = g_
        g = 1 if mem == 'PM' else 0
        return [(0b0110 << 44) | (dag(i, 'I', 2 if g else 1) << 41) | (g << 40) | (d << 39) | (u << 38)
                | (cond << 33) | (_imm6(data) << 27) | (dreg(r) << 23) | comp]
    return []

def enc_type5(t, pc):        # cálculo + ureg = ureg (tipo 5, formato ADSP-2136x; ver parche en sharc_dasm.cpp)
    cond, rest = split_if(t)
    comp, mm = split_comp_tail(rest, r'R(\d+) <-> S(\d+)')     # tipo 5b: intercambio PEx <-> PEy
    if mm is not None:
        x, y = int(mm.group(1)), int(mm.group(2))
        if x > 15 or y > 15: raise AsmError('registro fuera de rango')
        return [(0b0111 << 44) | (1 << 43) | (y << 38) | (cond << 33) | (x << 23) | comp]
    comp, mm = split_comp_tail(rest, rf'{W} = {W}')
    if mm is None: return []
    a, b = mm.groups()
    if a not in UREG or b not in UREG: return []
    s = ureg(b)
    return [(0b0111 << 44) | ((s >> 2) << 38) | (cond << 33) | ((s & 3) << 31) | (ureg(a) << 23) | comp]

SHIFT = [  # (regex sobre la operación de desplazamiento inmediato, código, función -> (rn, rx, data))
    (r'R(\d+) = LSHIFT R(\d+) BY (-?\d+)', 0x00, 'nxs'), (r'R(\d+) = R\d+ OR LSHIFT R(\d+) BY (-?\d+)', 0x08, 'nxs'),
    (r'R(\d+) = ASHIFT R(\d+) BY (-?\d+)', 0x01, 'nxs'), (r'R(\d+) = R\d+ OR ASHIFT R(\d+) BY (-?\d+)', 0x09, 'nxs'),
    (r'R(\d+) = ROT R(\d+) BY (-?\d+)', 0x02, 'nxs'), (r'R(\d+) = BCLR R(\d+) BY (-?\d+)', 0x31, 'nxs'),
    (r'R(\d+) = BSET R(\d+) BY (-?\d+)', 0x30, 'nxs'), (r'R(\d+) = BTGL R(\d+) BY (-?\d+)', 0x32, 'nxs'),
    (r'BTST R(\d+) BY (-?\d+)', 0x33, 'xs'),
    (r'R(\d+) = FDEP R(\d+) BY (\d+):(\d+)', 0x11, 'nxbl'), (r'R(\d+) = R\d+ OR FDEP R(\d+) BY (\d+):(\d+)', 0x19, 'nxbl'),
    (r'R(\d+) = FDEP R(\d+) BY (\d+):(\d+) \(SE\)', 0x13, 'nxbl'),
    (r'R(\d+) = R\d+ OR FDEP R(\d+) BY (\d+):(\d+) \(SE\)', 0x1b, 'nxbl'),
    (r'R(\d+) = FEXT R(\d+) BY (\d+):(\d+)', 0x10, 'nxbl'), (r'R(\d+) = FEXT R(\d+) BY (\d+):(\d+) \(SE\)', 0x12, 'nxbl'),
    (r'R(\d+) = EXP R(\d+)', 0x20, 'nx'), (r'R(\d+) = EXP R(\d+) \(EX\)', 0x21, 'nx'),
    (r'R(\d+) = LEFTZ R(\d+)', 0x22, 'nx'), (r'R(\d+) = LEFTO R(\d+)', 0x23, 'nx'),
    (r'R(\d+) = FPACK F(\d+)', 0x24, 'nx'), (r'F(\d+) = FUNPACK R(\d+)', 0x25, 'nx')]

def _shiftop(s):
    for pat, code, kind in SHIFT:
        m = re.fullmatch(pat, s)
        if not m: continue
        g = [int(x) for x in m.groups()]
        if kind == 'nxs':  rn, rx, data = g[0], g[1], g[2] & 0xfff     # signo extendido a 12 bits (como ADI)
        if kind == 'xs':   rn, rx, data = 0, g[0], g[1] & 0xfff
        if kind == 'nxbl': rn, rx, data = g[0], g[1], (g[3] << 6) | g[2]
        if kind == 'nx':   rn, rx, data = g[0], g[1], 0
        return code, rn, rx, data
    return None

def _shift_bits(code, rn, rx, data):
    return (((data >> 8) & 0xf) << 27) | (code << 16) | ((data & 0xff) << 8) | (rn << 4) | rx

def enc_type6(t, pc):        # desplazamiento inmediato (+ dreg <-> DM/PM) (tipo 6)
    cond, rest = split_if(t)
    out = []
    s = _shiftop(rest)
    if s: out.append((0x02 << 40) | (cond << 33) | _shift_bits(*s))
    for k in [i for i in range(len(rest)) if rest.startswith(',  ', i)]:
        s = _shiftop(rest[:k]); mv = rest[k + 3:]
        if not s: continue
        m = re.fullmatch(rf'(DM|PM)\({W}, {W}\) = R(\d+)', mv); d = 1
        if m: mem, i, mm, r = m.groups()
        else:
            m = re.fullmatch(rf'R(\d+) = (DM|PM)\({W}, {W}\)', mv); d = 0
            if not m: continue
            r, mem, i, mm = m.groups()
        g = 1 if mem == 'PM' else 0; grp = 2 if g else 1
        out.append((0b1000 << 44) | (dag(i, 'I', grp) << 41) | (dag(mm, 'M', grp) << 38) | (cond << 33)
                   | (g << 32) | (d << 31) | (int(r) << 23) | _shift_bits(*s))
    return out

def enc_type7(t, pc):        # cálculo + MODIFY(I, M) (tipo 7)
    cond, rest = split_if(t)
    comp, m = split_comp_tail(rest, r'MODIFY\(I(\d+), M(\d+)\)')
    if m is None: return []
    i, mm = int(m.group(1)), int(m.group(2))
    g = 1 if i >= 8 else 0
    if (mm >= 8) != bool(g): raise AsmError('MODIFY mezcla DAG1 y DAG2')
    return [(0x04 << 40) | (g << 38) | (cond << 33) | ((i & 7) << 30) | ((mm & 7) << 27) | comp]

def _flags(s):
    j = ci = 0
    for f in re.findall(r' \((DB|CI|LR)\)', s):
        if f == 'DB': j = 1
        if f == 'CI': ci = 1
    return j, ci

def enc_type8(t, pc, force_abs=False, la=0):   # JUMP/CALL directo (tipo 8)
    cond, rest = split_if(t)
    m = re.fullmatch(r'(JUMP|CALL) \(0x([0-9A-F]{8})\)((?: \((?:DB|CI)\))*)', rest)
    if not m: return []
    call = 1 if m.group(1) == 'CALL' else 0
    target = int(m.group(2), 16); j, ci = _flags(m.group(3))
    # bit 38 = LA (abortar bucle). MAME no lo lee ni lo imprime; se pide con el sufijo "(LA)".
    # Evidencia: en el programa de Line 6, 5 de los 6 saltos con este bit salen de un bucle DO.
    base = (0b0000011 << 41) | (call << 39) | (la << 38) | (cond << 33) | (j << 26) | (ci << 24)
    out = []
    if target <= 0xffffff: out.append(base | target)          # absoluto primero (como el ensamblador de ADI)
    if not force_abs: out.append(base | (1 << 40) | rel24(target, pc))
    return out

def enc_type9(t, pc):        # JUMP/CALL indirecto (+ cálculo) (tipo 9)
    cond, rest = split_if(t)
    m = re.fullmatch(r'(JUMP|CALL) (?:\((M\d+), (I\d+)\)|\(0x([0-9A-F]{8})\))((?: \((?:DB|CI)\))*)(?:, (ELSE )?(.+))?', rest)
    if not m: return []
    call = 1 if m.group(1) == 'CALL' else 0
    j, ci = _flags(m.group(5)); e = 1 if m.group(6) else 0
    comp = encode_compute(m.group(7)) if m.group(7) else 0
    if m.group(2):
        f = (0 << 40) | (dag(m.group(3), 'I', 2) << 30) | (dag(m.group(2), 'M', 2) << 27)
    else:
        d = int(m.group(4), 16) - pc
        if not -32 <= d <= 31: return []
        f = (1 << 40) | ((d & 0x3f) << 27)
    return [(0b0000100 << 41) | f | (call << 39) | (cond << 33) | (j << 26) | (e << 25) | (ci << 24) | comp]

def enc_type10(t, pc):       # JUMP ..., ELSE [cálculo,] dreg <-> DM (tipo 10)
    cond, rest = split_if(t)
    m = re.fullmatch(r'JUMP (?:\((M\d+), (I\d+)\)|\(0x([0-9A-F]{8})\)), ELSE (.+)', rest)
    if not m: return []
    tail = rf'(?:R(\d+) = DM\({W}, {W}\)|DM\({W}, {W}\) = R(\d+))'
    comp, mm = split_comp_tail(m.group(4), tail)
    if mm is None: return []
    g = mm.groups()
    if g[0] is not None: d, r, i, md = 1, int(g[0]), g[1], g[2]
    else:                d, i, md, r = 0, g[3], g[4], int(g[5])
    if m.group(1): f = (dag(m.group(2), 'I', 2) << 30) | (dag(m.group(1), 'M', 2) << 27)
    else:
        dd = int(m.group(3), 16) - pc
        if not -32 <= dd <= 31: return []
        f = (1 << 45) | ((dd & 0x3f) << 27)
    return [(0b11 << 46) | f | (d << 44) | (dag(i, 'I', 1) << 41) | (dag(md, 'M', 1) << 38) | (cond << 33)
            | (r << 23) | comp]

def enc_type11(t, pc):       # RTS/RTI (+ cálculo) (tipo 11)
    cond, rest = split_if(t)
    m = re.fullmatch(r'(RTS|RTI)((?: \((?:DB|LR)\))*)(?:, (ELSE )?(.+))?', rest)
    if not m: return []
    rti = 1 if m.group(1) == 'RTI' else 0
    j = 1 if '(DB)' in m.group(2) else 0; lr = 1 if '(LR)' in m.group(2) else 0
    e = 1 if m.group(3) else 0
    comp = encode_compute(m.group(4)) if m.group(4) else 0
    return [(0b0000101 << 41) | (rti << 40) | (cond << 33) | (j << 26) | (e << 25) | (lr << 24) | comp]

def enc_type12(t, pc):       # LCNTR = ..., DO ... (tipo 12)
    m = re.fullmatch(r'LCNTR = 0x([0-9A-F]{4}), DO \(0x([0-9A-F]{8})\) UNTIL LCE', t)
    if m:
        return [(0x0c << 40) | (int(m.group(1), 16) << 24) | rel24(int(m.group(2), 16), pc)]
    m = re.fullmatch(rf'LCNTR = {W}, DO \(0x([0-9A-F]{{8}})\)', t)
    if m:
        return [(0x0d << 40) | (ureg(m.group(1)) << 32) | rel24(int(m.group(2), 16), pc)]
    return []

def enc_type13(t, pc):       # DO ... UNTIL cond (tipo 13)
    m = re.fullmatch(r'DO \(0x([0-9A-F]{8})\) UNTIL (.+)', t)
    if not m or m.group(2) not in COND_DO: return []
    return [(0x0e << 40) | (COND_DO.index(m.group(2)) << 33) | rel24(int(m.group(1), 16), pc)]

def enc_type14(t, pc):       # ureg <-> DM/PM(dirección) (tipo 14)
    m = re.fullmatch(rf'(DM|PM)\(0x([0-9A-F]{{8}})\) = {W}', t); d = 1
    if m: mem, a, r = m.groups()
    else:
        m = re.fullmatch(rf'{W} = (DM|PM)\(0x([0-9A-F]{{8}})\)', t); d = 0
        if not m: return []
        r, mem, a = m.groups()
    g = 1 if mem == 'PM' else 0
    return [(0b000100 << 42) | (g << 41) | (d << 40) | (ureg(r) << 32) | int(a, 16)]

def enc_type15(t, pc):       # ureg <-> DM/PM(dirección, I) (tipo 15)
    m = re.fullmatch(rf'(DM|PM)\(0x([0-9A-F]{{8}}), {W}\) = {W}', t); d = 1
    if m: mem, a, i, r = m.groups()
    else:
        m = re.fullmatch(rf'{W} = (DM|PM)\(0x([0-9A-F]{{8}}), {W}\)', t); d = 0
        if not m: return []
        r, mem, a, i = m.groups()
    g = 1 if mem == 'PM' else 0
    return [(0b101 << 45) | (g << 44) | (dag(i, 'I', 2 if g else 1) << 41) | (d << 40) | (ureg(r) << 32)
            | int(a, 16)]

def enc_type16(t, pc):       # DM/PM(I, M) = dato inmediato (tipo 16)
    m = re.fullmatch(rf'(DM|PM)\({W}, {W}\) = 0x([0-9A-F]{{8}})', t)
    if not m: return []
    mem, i, mm, data = m.groups(); g = 1 if mem == 'PM' else 0; grp = 2 if g else 1
    return [(0b1001 << 44) | (dag(i, 'I', grp) << 41) | (dag(mm, 'M', grp) << 38) | (g << 37) | int(data, 16)]

def enc_type17(t, pc):       # ureg = dato inmediato (tipo 17)
    m = re.fullmatch(rf'{W} = 0x([0-9A-F]{{8}})', t)
    if not m or m.group(1) not in UREG: return []
    return [(0x0f << 40) | (ureg(m.group(1)) << 32) | int(m.group(2), 16)]

def enc_type18(t, pc):       # BIT op sreg dato (tipo 18)
    m = re.fullmatch(r'BIT (SET|CLEAR|TOGGLE|TEST|XOR) ([A-Z0-9]+) 0x([0-9A-F]{8})', t)
    if not m or m.group(2) not in SREG: return []
    return [(0x14 << 40) | (BOP[m.group(1)] << 37) | (SREG[m.group(2)] << 32) | int(m.group(3), 16)]

def enc_type19(t, pc):       # MODIFY/BITREV (I, dato) (tipo 19)
    m = re.fullmatch(r'(MODIFY|BITREV) \(I(\d+), 0x([0-9A-F]{8})\)', t)
    if not m: return []
    br = 1 if m.group(1) == 'BITREV' else 0; i = int(m.group(2)); g = 1 if i >= 8 else 0
    return [(0x16 << 40) | (br << 39) | (g << 38) | ((i & 7) << 32) | int(m.group(3), 16)]

def enc_type20(t, pc):       # PUSH/POP/FLUSH (tipo 20)
    names = {'PUSH LOOP': 39, 'POP LOOP': 38, 'PUSH STS': 37, 'POP STS': 36, 'PUSH PCSTK': 35,
             'POP PCSTK': 34, 'FLUSH CACHE': 33}
    parts = t.split(', ')
    if not all(p in names for p in parts): return []
    op = 0x17 << 40
    for p in parts: op |= 1 << names[p]
    return [op]

def enc_type21(t, pc):       # NOP / IDLE
    if t == 'NOP': return [0]
    if t == 'IDLE': return [1 << 39]
    return []

ENCODERS = [enc_type21, enc_type17, enc_type14, enc_type15, enc_type16, enc_type18, enc_type19, enc_type20,
            enc_type12, enc_type13, enc_type8, enc_type11, enc_type9, enc_type10, enc_type7, enc_type6,
            enc_type1, enc_type4, enc_type3, enc_type5, enc_type2]

# ---------------------------------------------------------------- ensamblado de una instrucción
def assemble_one(text, pc, prefer=None, force_abs=False, la=False):
    """Codifica `text` en la dirección `pc`. Solo acepta codificaciones cuyo desensamblado (MAME)
    sea idéntico a `text`. `prefer`: codificación conocida que se elige si está entre las válidas."""
    valid = []; ambiguous = None
    for enc in ENCODERS:
        try:
            if la and enc is not enc_type8: continue
            cands = enc(text, pc, force_abs, int(la)) if enc is enc_type8 else enc(text, pc)
        except AmbiguousError as e:
            ambiguous = e; continue
        except AsmError:
            continue
        for op in cands:
            if oracle(pc, op) == text and op not in valid:
                valid.append(op)
    if not valid:
        if ambiguous: raise AmbiguousError(f'0x{pc:06X}: {ambiguous}')
        raise AsmError(f'0x{pc:06X}: no se pudo codificar (o no pasó la validación): "{text}"')
    if prefer is not None and prefer in valid: return prefer
    return valid[0]

# ---------------------------------------------------------------- programa completo
def assemble(src, origin=0x90000, strict_shapes=None):
    """Ensambla un programa. Devuelve (lista de (pc, op, texto), avisos)."""
    lines, labels, pc = [], {}, origin
    for raw in src.splitlines():
        line = re.split(r';|//', raw, maxsplit=1)[0].rstrip()
        if not line.strip(): continue
        m = re.match(r'\s*\.org\s+(\S+)', line)
        if m: pc = int(m.group(1), 0); continue
        m = re.match(r'\s*([A-Za-z_][\w.]*):\s*(.*)$', line)
        if m:
            if m.group(1) in labels: raise AsmError(f'etiqueta repetida: {m.group(1)}')
            labels[m.group(1)] = pc; line = m.group(2)
            if not line.strip(): continue
        lines.append((pc, line.strip())); pc += 1
    out, warns = [], []
    for pc, text in lines:
        la = ' (LA)' in text
        text = text.replace(' (LA)', '')
        force_abs = text.endswith(' (ABS)')
        if force_abs: text = text[:-6]
        def sub(mm):
            name = mm.group(1)
            if name not in labels: raise AsmError(f'0x{pc:06X}: etiqueta desconocida {name}')
            return f'(0x{labels[name]:08X})'
        text = re.sub(r'\(([A-Za-z_][\w.]*)\)', lambda mm: sub(mm) if mm.group(1) not in UREG and
                      mm.group(1) not in ('DB', 'CI', 'LR', 'SE', 'EX', 'SSF', 'SSFR', 'ABS') else mm.group(0), text)
        op = assemble_one(text, pc, force_abs=force_abs, la=la)
        if la and not (op >> 38) & 1: raise AsmError(f'0x{pc:06X}: (LA) solo se admite en JUMP/CALL directo')
        if strict_shapes is not None and _shape(text) not in strict_shapes:
            warns.append(f'0x{pc:06X}: forma de instrucción nunca usada por Line 6 en este chip: "{text}"')
        out.append((pc, op, text))
    # Verificación: un salto directo que sale de un bucle DO debe llevar (LA).
    loops = []
    for pc, op, text in out:
        m = re.search(r'DO \(0x([0-9A-F]{8})\)', text)
        if m: loops.append((pc, int(m.group(1), 16)))
    for pc, op, text in out:
        if (op >> 41) == 0b0000011 and not (op >> 39) & 1:          # JUMP directo (no CALL)
            m = re.search(r'JUMP \(0x([0-9A-F]{8})\)', text)
            tgt = int(m.group(1), 16)
            for a, e in loops:
                if a < pc <= e and not a < tgt <= e and not (op >> 38) & 1:
                    raise AsmError(f'0x{pc:06X}: el salto sale del bucle DO de 0x{a:06X} sin (LA): "{text}"')
    return out, warns

def write_bin(prog, path):
    """Palabras de 6 bytes little-endian, consecutivas desde la primera dirección."""
    base = prog[0][0]
    mem = {pc: op for pc, op, _ in prog}
    with open(path, 'wb') as f:
        for a in range(base, max(mem) + 1):
            f.write(struct.pack('<Q', mem.get(a, 0))[:6])

if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser(description='Ensamblador SHARC con validación de bits')
    ap.add_argument('fuente'); ap.add_argument('-o', '--salida', default='out.bin')
    ap.add_argument('--origen', default='0x90000')
    ap.add_argument('--estricto', help='archivo de formas usadas por Line 6 (shapes.txt)')
    ap.add_argument('--registros-sistema', action='store_true', help='permite registros de sistema (no verificados)')
    a = ap.parse_args()
    SYSTEM_REGS_OK = a.registros_sistema
    globals()['SYSTEM_REGS_OK'] = a.registros_sistema
    shapes = set(open(a.estricto).read().splitlines()) if a.estricto else None
    try:
        prog, warns = assemble(open(a.fuente).read(), int(a.origen, 0), shapes)
    except AsmError as e:
        sys.exit(f'ERROR: {e}')
    write_bin(prog, a.salida)
    for w in warns: print('AVISO:', w)
    for pc, op, t in prog: print(f'{pc:06X}  {op:012X}  {t}')
    print(f'OK: {len(prog)} instrucciones, todas validadas contra el desensamblador de MAME -> {a.salida}')
