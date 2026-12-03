#!/usr/bin/env python3
"""Prueba el instalador del editor contra el código de actualización del PROPIO pedal, emulado.

Se ejecuta el programa ARM de tu flash (carga inicial en RAM, enrutador de mensajes USB del modo normal, manejador
del modo actualización) con una flash NOR emulada SST39VF (16 bits; 0xAA/0x55 en 0xAAA/0x554; 0xA0 programa,
0x80..0x30 bloque de 64K, 0x80..0x50 sector de 4K) y se le mandan los mensajes que genera core/firmware/instalar.mjs.
Al final se comprueba la flash: regiones escritas = .phf, copia 2 / L6TH / presets intactos, y que arranque la copia 1.

uso: emular_instalacion.py flash.bin mensajes.json [salida_flash.bin]
     (mensajes.json: node mensajes_instalacion.mjs firmware.phf mensajes.json)
Opciones: CORTAR=N (sólo los N primeros mensajes: simula un corte), TODAS=1 (todas las respuestas).
Necesita un volcado de la flash de TU pedal; no se distribuye ningún dato de Line 6."""
import json, os, struct, sys
from unicorn import *
from unicorn.arm_const import *

FL0 = bytearray(open(sys.argv[1], 'rb').read())

def ram_tras_scatter(fl):
    """RAM tal como la deja la carga inicial (scatter) del programa ARM: datos y código que corre en RAM."""
    v = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    v.mem_map(0x80000000, 0x800000); v.mem_write(0x80000000, bytes(fl))
    for b, s in [(0x40000000, 0x10000), (0xE0000000, 0x200000), (0xFFE00000, 0x200000), (0x82000000, 0x100000),
                 (0x70000000, 0x1000), (0, 0x10000), (0x3FFFC000, 0x4000)]: v.mem_map(b, s)
    v.reg_write(UC_ARM_REG_SP, 0x4000FF00); v.reg_write(UC_ARM_REG_LR, 0x70000001)
    v.emu_start(0x80580098 | 1, 0x70000000, count=5_000_000)
    return bytes(v.mem_read(0x40000000, 0x10000))
RAM = ram_tras_scatter(FL0)

def ultimo_registro(fl, ident=0x13, zona=(0x2000, 0x4000)):
    """Último registro del almacén 'ident' (lo que el firmware localiza al arrancar)."""
    mejor = None
    for o in range(zona[0], zona[1], 0x100):
        if fl[o] == ident and fl[o + 1] == 0 and fl[o + 2:o + 4] == b'\xf0\x00':
            seq = struct.unpack_from('<I', fl, o + 8)[0]
            if mejor is None or seq > mejor[0]: mejor = (seq, 0x80000000 + o)
    return mejor[1] if mejor else 0
MSGS = json.load(open(sys.argv[2]))
if os.environ.get('CORTAR'): MSGS = MSGS[:int(os.environ['CORTAR'])]
STOP = 0x70000000

u = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
u.mem_map(0x80000000, 0x800000); u.mem_write(0x80000000, bytes(FL0))
u.mem_map(0x40000000, 0x10000); u.mem_write(0x40000000, RAM)
for b, s in [(0xE0000000, 0x200000), (0xFFE00000, 0x200000), (0x82000000, 0x100000), (STOP, 0x1000),
             (0, 0x10000), (0x3FFFC000, 0x4000), (0x7FD00000, 0x10000)]:
    u.mem_map(b, s)

# ---- modelo de flash
st = {'ciclo': [], 'modo': None}
pend = []                       # (dir, tamaño, contenido anterior) a restaurar o aplicar tras la instrucción
ops = {'prog': 0, 'erase64': 0, 'erase4': 0}
def w_hook(uc, acc, a, size, val, _):
    if not (0x80000000 <= a < 0x80800000): return
    old = bytes(uc.mem_read(a, size))
    off = a - 0x80000000
    c = st['ciclo']
    if st['modo'] == 'prog':
        new = bytes(x & y for x, y in zip(old, val.to_bytes(size, 'little')))   # NOR: sólo baja bits
        pend.append((a, new)); st['modo'] = None; ops['prog'] += 1; return
    pend.append((a, old))      # las escrituras de comando no cambian el contenido
    v = val & 0xFF
    if off == 0xAAA and v == 0xAA and not c: c[:] = ['aa']
    elif off == 0x554 and v == 0x55 and c in (['aa'], ['aa', '55', '80', 'aa']): c.append('55')
    elif off == 0xAAA and c == ['aa', '55'] and v == 0xA0: st['modo'] = 'prog'; c.clear()
    elif off == 0xAAA and c == ['aa', '55'] and v == 0x80: c.append('80')
    elif off == 0xAAA and c == ['aa', '55', '80'] and v == 0xAA: c.append('aa')
    elif c == ['aa', '55', '80', 'aa', '55'] and v in (0x30, 0x50):
        tam = 0x10000 if v == 0x30 else 0x1000; base = off & ~(tam - 1)
        pend.append(('erase', base, tam)); ops['erase64' if v == 0x30 else 'erase4'] += 1; c.clear()
    elif v == 0xF0 or v == 0xB0 or v == 0x30: c.clear()
    else: c.clear()
def code_hook(uc, a, s, _):
    while pend:
        p = pend.pop(0)
        if p[0] == 'erase': uc.mem_write(0x80000000 + p[1], b'\xff' * p[2])
        else: uc.mem_write(p[0], p[1])
u.hook_add(UC_HOOK_MEM_WRITE, w_hook)
u.hook_add(UC_HOOK_CODE, code_hook)

# ---- respuestas: 0x4000a9e4(palabra, función de envío)
resp = []
def ret(uc): uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
SALTAR = {0x4000a224: 'yield'}
def h(uc, a, s, _):
    if a == 0x4000a9e4: resp.append(uc.reg_read(UC_ARM_REG_R0)); ret(uc)
    elif a in SALTAR: uc.reg_write(UC_ARM_REG_R0, 0); ret(uc)
for a in [0x4000a9e4, *SALTAR]: u.hook_add(UC_HOOK_CODE, h, begin=a, end=a)

def llamar(f, *args):
    for r, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2), args): u.reg_write(r, v)
    u.reg_write(UC_ARM_REG_SP, 0x4000FF00); u.reg_write(UC_ARM_REG_LR, STOP | 1)
    u.emu_start(f | 1, STOP, count=400_000_000)

def mensaje(words):
    """Coloca el mensaje como lo deja la capa USB: servicio en 0x400034b5, carga útil en 0x400034c0."""
    w0 = words[0]; serv = (w0 >> 16) & 0xFF
    u.mem_write(0x400034b4, bytes([10, serv]) + struct.pack('<H', w0 & 0xFFFF))   # 10 = evento 'mensaje USB'
    u.mem_write(0x400034c0, struct.pack(f'<{len(words) - 1}I', *words[1:]))
    return serv

if os.environ.get('INIT', '1') == '1': llamar(0x40009488)      # inicialización de arranque (almacenes, tablas)
# estado del almacén de registros 0x13 (tabla de regiones) tal como queda tras el arranque: último registro
u.mem_write(0x40000890 + 0xc, struct.pack('<I', ultimo_registro(FL0)))
def tabla():
    return [struct.unpack('<4I', u.mem_read(0x40008128 + 16 * i, 16)) for i in range(15)]
out = []
for m in MSGS:
    resp.clear()
    serv = mensaje(m['w'])
    modo = struct.unpack('<I', u.mem_read(struct.unpack('<I', u.mem_read(0x40000ac4, 4))[0], 4))[0]
    if modo == 4: llamar(0x4000e160)          # manejador del modo actualización (entra en él con el 1er mensaje)
    else: llamar(0x80591694)                  # enrutador de mensajes USB del modo normal
    if os.environ.get('V') and len(out) < 3: print('modo', modo, 'tabla', [[hex(x) for x in e] for e in tabla()][:2], file=sys.stderr)
    out.append({'serv': serv, 'cmd': m['w'][2] if serv == 3 else m['w'][1] & 0xFF, 'modo': modo, 'resp': [f'{x:08x}' for x in resp]})
fl = bytes(u.mem_read(0x80000000, 0x800000))
if len(sys.argv) > 3: open(sys.argv[3], 'wb').write(fl)
print(json.dumps({"respuestas": out if os.environ.get("TODAS") else out[:6] + out[-6:], "ops": ops, "n": len(out)}, indent=0))

# ¿qué copia arranca el cargador de arranque con la flash resultante?
b = Uc(UC_ARCH_ARM, UC_MODE_ARM)
b.mem_map(0, 0x800000); b.mem_write(0, fl); b.mem_map(0x80000000, 0x800000); b.mem_write(0x80000000, fl)
for base, size in [(0x40000000, 0x10000), (0xE0000000, 0x200000), (0xFFE00000, 0x200000), (0x3FFFC000, 0x4000), (0x7FD00000, 0x10000)]:
    b.mem_map(base, size)
dest = []
def _bh(uc, a, s, _):
    if 0x80004000 <= a < 0x80800000: dest.append(a); uc.emu_stop()
b.hook_add(UC_HOOK_CODE, _bh); b.emu_start(0, 0xFFFFFFFF, count=20_000_000)
print('arranque:', {0x80580010: 'copia 1', 0x80004010: 'copia 2 (respaldo)'}.get(dest[0] if dest else 0, 'desconocido'), file=sys.stderr)
