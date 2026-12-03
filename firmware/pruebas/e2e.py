#!/usr/bin/env python3
"""Prueba de punta a punta de un .phf generado, sin hardware.

  .phf -> secciones -> flash (copia ARM 1 + L6TD) -> bootloader emulado (¿arranca la copia 1?)
       -> ARM emulado manda el programa al DSP (se capturan las palabras reales, con nuestros bloques)
       -> ARM emulado carga un preset con el modelo pedido -> mensajes reales al DSP
       -> DSP simulado arrancado con ese flujo procesa audio -> comparación con NumPy

Necesita un volcado de la flash de 8 MB de TU pedalera (no se distribuye) y el .phf oficial con el que
se construyó el firmware. Nada de esto se copia al repositorio.

Uso:
  python3 e2e.py firmware.phf flash.bin cab  0x01070017 MIC ir.wav
  python3 e2e.py firmware.phf flash.bin fx   0x020300F0 ../efectos/decimador   (bloque 4 del preset; usa su referencia.py)
  python3 e2e.py firmware.phf flash.bin cab  0x01070017 MIC ir.wav [otra_ir.wav]   (la 2ª se carga en vivo)"""
import json, os, struct, subprocess, sys, tempfile
import numpy as np
AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(AQUI, '..', 'herramientas'))
SIM = os.path.join(AQUI, '..', 'sdk', 'sharcsim')
import fwbuild as F, parche_arm as PA
from unicorn import *
from unicorn.arm_const import *

phf, dump, modo, mid, arg = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4], 16), sys.argv[5]
tmp = tempfile.mkdtemp(prefix='e2e_')
_, img = F.phf_leer(phf); _, secs, _ = F.l6ia_leer(img)
arm = bytes(next(s for s in secs if s['tipo'] == 2)['data'])
l6td = bytes(next(s for s in secs if s['data'][:4] == b'DT6L')['data'])
fl = bytearray(open(dump, 'rb').read()); assert len(fl) == 0x800000
assert len(l6td) <= 0x1FC000 and 0x580000 + len(arm) <= 0x5FC000
fl[0x580000:0x580000 + len(arm)] = arm
fl[0x600000:0x600000 + len(l6td)] = l6td
flash = os.path.join(tmp, 'flash.bin'); open(flash, 'wb').write(fl)

def maquina():
    u = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    u.mem_map(0, 0x800000); u.mem_write(0, bytes(fl))
    u.mem_map(0x80000000, 0x800000); u.mem_write(0x80000000, bytes(fl))
    for b, s in [(0x40000000, 0x10000), (0xE0000000, 0x200000), (0xFFE00000, 0x200000), (0x3FFFC000, 0x4000),
                 (0x7FD00000, 0x10000), (0x70000000, 0x1000)]:
        u.mem_map(b, s)
    return u

# 1) bootloader
u = maquina(); dest = []
def hk(uc, a, s, _):
    if 0x80004000 <= a < 0x80800000: dest.append(a); uc.emu_stop()
u.hook_add(UC_HOOK_CODE, hk); u.emu_start(0, 0xFFFFFFFF, count=20_000_000)
print('1) bootloader salta a', hex(dest[0]), '(copia 1)' if dest[0] == 0x80580010 else '(¡NO es la copia 1!)')

# 2) programa del DSP tal como lo manda el ARM: núcleo (sin cambios) + la llamada parcheada de 0x80587C98
u = maquina(); enviado = []
def spi(uc, a, s, _):
    if a == 0x80587EDC:
        enviado.append(uc.reg_read(UC_ARM_REG_R1)); uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
u.hook_add(UC_HOOK_CODE, spi)
u.reg_write(UC_ARM_REG_SP, 0x4000FF00); u.reg_write(UC_ARM_REG_R6, PA.FLUJO)
u.reg_write(UC_ARM_REG_R0, PA.FLUJO + 0x600); u.reg_write(UC_ARM_REG_R1, PA.LARGO)
u.emu_start(PA.LLAMADA_ARRANQUE | 1, PA.LLAMADA_ARRANQUE + 4, count=50_000_000)
nucleo = bytes(fl[PA.FLUJO - 0x80000000:PA.FLUJO - 0x80000000 + 0x600])
flujo = os.path.join(tmp, 'flujo_dsp.bin'); open(flujo, 'wb').write(nucleo + struct.pack(f'<{len(enviado)}I', *enviado))
extra = len(enviado) - PA.LARGO
print(f'2) ARM -> DSP al arrancar: {len(enviado)} palabras ({extra} de bloques propios)')

# 3) ARM: preset de fábrica 'Crunch' con el modelo pedido
emu = os.path.join(AQUI, 'cargar_modelo.py'); msgs_f = os.path.join(tmp, 'msgs.json')
env = {**os.environ, 'FLASH': flash, 'PRESET_COMPLETO': '1', 'SALIDA': msgs_f}
if modo == 'cab':
    env.update(MODELO=f'{mid:x}', MIC=arg); bloque = 2
else:
    env.update(MODELO=f'{mid:x}'); bloque = 4
subprocess.run([sys.executable, emu, '3c0010', str(bloque)], env=env, check=True, capture_output=True)
msgs = json.load(open(msgs_f))

# 4) DSP simulado con el flujo capturado
os.environ['DSP_FLUJO'] = flujo
sys.path.insert(0, SIM)
from bloque_real import BloqueReal
rng = np.random.default_rng(3); T = 24000; t = np.arange(T) / 48000
x = float(os.environ.get('NIVEL', '1')) * (0.3 * rng.standard_normal(T) + 0.5 * np.sign(np.sin(2 * np.pi * 110 * t)) * np.exp(-3 * t)).astype(np.float32)
C = 333e6 * 16 / 48000
f32 = lambda w: struct.unpack('<f', struct.pack('<I', w))[0]

if modo == 'cab':
    blob = next(m for m in msgs if m['tipo'] == 5 and m['palabras'][0] & 0xFFFF == 0x21)
    print(f'3) ARM: {len(msgs)} mensajes; posición 0x21: modelo {blob["palabras"][3]:#x}')
    b = BloqueReal(msgs_f, slot=0x21); y = b.proceso(x)
    if os.environ.get('SALIDA_NPY'): np.save(os.environ['SALIDA_NPY'], y)     # salida cruda (comparar firmwares)
    if sys.argv[6] == '-': print('3b) salida guardada'); sys.exit(0)
    # .npy = coeficientes exactos (p. ej. una variante de mic ya preparada); .wav = se prepara como en el constructor
    h = np.load(sys.argv[6]) if sys.argv[6].endswith('.npy') else F.leer_wav(sys.argv[6], 384)
    yr = np.convolve(x.astype(np.float64), h.astype(np.float64))[:T]
    err = 20 * np.log10(np.linalg.norm(y - yr) / np.linalg.norm(yr))
    if os.environ.get('V'):
        for a0 in (0, 960, 4800, 12000): print(f'   desde {a0}: {20 * np.log10(np.linalg.norm((y - yr)[a0:]) / np.linalg.norm(yr[a0:])):.1f} dB; ganancia {np.dot(y[a0:], yr[a0:]) / np.dot(yr[a0:], yr[a0:]):.4f}')
    print(f'4) DSP: salida vs convolución NumPy: {err:.1f} dB; {100 * b.instr / (T // 16) / C:.1f} % del DSP')
    ok = err < -100
    if len(sys.argv) > 7:      # carga en vivo de otra IR por el comando USB 0x04 (palabras generadas por el editor)
        sys.path.insert(0, SIM); from alimentar import enviar
        import io, contextlib
        r = json.loads(subprocess.run(['node', os.path.join(AQUI, 'vivo_palabras.mjs'), '21', sys.argv[7]], check=True, capture_output=True, text=True).stdout)
        with contextlib.redirect_stdout(io.StringIO()): enviar(b.s, r['words'])
        y2 = b.proceso(x)
        h2 = F.leer_wav(sys.argv[7], 384)
        yr2 = np.convolve(x.astype(np.float64), h2.astype(np.float64))[:T]
        yr2[:384] = y2[:384]                 # las primeras 384 muestras mezclan la historia anterior
        e2 = 20 * np.log10(np.linalg.norm(y2 - yr2) / np.linalg.norm(yr2))
        print(f'5) en vivo: {r["frames"]} tramas USB, {len(r["words"])} palabras; salida vs nueva IR: {e2:.1f} dB')
        ok = ok and e2 < -100
else:
    man = json.load(open(os.path.join(arg, 'efecto.json')))
    modelo = next(int(p['id'], 16) for p in man['plantillas'] if p['tipo'] == 'modelo')
    blob = next(m for m in msgs if m['tipo'] == 5 and m['palabras'][3] == modelo)
    slot = blob['palabras'][0] & 0xFFFF
    # valores de los controles que manda el ARM (0x30SS000k) y curvas de la receta
    ctrl = {}
    for m in msgs:
        p = m['palabras']
        for i in range(0, len(p) - 1):
            if m['tipo'] == 4 and p[i] >> 24 == 0x30 and (p[i] >> 16) & 0xFF == slot: ctrl[p[i] & 0xF] = f32(p[i + 1])
    rec = blob['palabras'][2:]
    curvas = {}; fijos = {}
    for i in range(0, len(rec) - 1, 2):
        k, v = rec[i], rec[i + 1]
        if k >> 28 == 2 and (k >> 10) & 0xF == 1: fijos[k & 0x3FF] = f32(v)      # parámetro fijo del modelo
        if k >> 28 == 4: curvas.setdefault(k & 0x3FF, {})['c'] = v >> 16
        if k >> 28 == 5: curvas.setdefault(k & 0x3FF, {}).setdefault('p', {})[(k >> 22) & 0xF] = f32(v)
    par = dict(fijos)
    for p, c in curvas.items():
        pts = [c['p'][k] for k in range(9)]; cv = ctrl.get(c['c'], 0.0)
        par[p] = float(np.interp(cv, np.linspace(0, 1, 9), pts))
    print(f'3) ARM: {len(msgs)} mensajes; posición {slot:#x}: modelo {modelo:#x}; controles {ctrl}; parámetros {par}')
    b = BloqueReal(msgs_f, slot=slot); y = b.proceso(x)
    import importlib.util
    spec = importlib.util.spec_from_file_location('referencia', os.path.join(arg, 'referencia.py'))
    ref = importlib.util.module_from_spec(spec); spec.loader.exec_module(ref)
    yr = np.asarray(ref.referencia(x, par), dtype=np.float64)
    err = 20 * np.log10(np.linalg.norm(y - yr) / np.linalg.norm(yr) + 1e-30)
    # el motor de Line 6 evalúa las curvas con un índice de punto fijo (error relativo ~2^-15 en el parámetro),
    # por eso el umbral es -80 dB y no el de la precisión de coma flotante
    print(f'4) DSP: salida vs referencia.py del efecto: {err:.1f} dB; {100 * b.instr / (T // 16) / C:.2f} % del DSP (modelo completo)')
    ok = err < -80
ok = ok and dest[0] == 0x80580010
print('RESULTADO:', 'OK' if ok else 'REVISAR'); sys.exit(0 if ok else 1)
