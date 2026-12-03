#!/usr/bin/env python3
"""Parche de la copia ARM (copia 1, enlazada en 0x80580000) del firmware de la POD HD Desktop.

Dos cambios de comportamiento, ambos con código Thumb nuevo añadido tras el final de la imagen (la flash
está en 0xFF hasta 0x5FC000, donde empieza la tabla L6TH, que no se toca):

1) Comando USB 0x04 'paso al DSP' (en el original es un manejador vacío: 'bx lr' en 0x8058CAE0):
   carga útil = [n, w0 .. w(n-1)] -> el ARM manda w0..w(n-1) tal cual al DSP por SPI con su propia función
   de envío (puntero en 0x400059A8). El editor lo usa para cargar IR y parámetros en vivo.
   La llamada del despachador en 0x8058E03C pasa a 'bl paso_dsp'.

2) Arranque del DSP con bloques extra: el ARM manda al DSP su programa (flujo de carga de ADI) con
   0x80587C00(puntero, n palabras) desde 0x80587C98. Esa llamada pasa a 'bl envio_dsp', que manda
   el flujo original hasta justo antes de FINAL_INIT, luego NUESTROS bloques (código de los efectos y
   plantillas del motor de modelos) y por último FINAL_INIT + tabla de vectores originales.
   Los bytes del programa de Line 6 no se modifican: sólo se insertan bloques antes del final.

Además: firma 'L6IRPASO' + versión + direcciones (el editor la busca para saber si el firmware es propio),
nuevo tamaño y suma de comprobación de la copia (cabecera +0x08 / +0x0C).
Uso: python3 parche_arm.py entrada.bin salida.bin [bloques_extra.bin]
     python3 parche_arm.py --verificar     (vuelve a ensamblar con keystone y compara con CODIGO_THUMB)"""
import struct, sys

BASE = 0x80580000
LLAMADA = 0x8058E03C                    # bl 0x8058cae0 (caso 4 del despachador 0x8058DFAC)
STUB = 0x8058CAE0
LLAMADA_ARRANQUE = 0x80587C98           # bl 0x80587c00 (envío del cuerpo del flujo de arranque del DSP)
ENVIAR_PALABRAS = 0x80587C00            # (r0 = puntero, r1 = n palabras); con n == 0 no hace nada
LIT_LARGO = 0x80587CB4                  # 0xC21A palabras
FLUJO = 0x805A3448
LARGO = 0xC21A
FINAL_PAL = 0x3025C // 4                # palabra donde empieza FINAL_INIT dentro del cuerpo
PUNTERO_ENVIO = 0x400059A8
MAX_PAL = 1100
VERSION = 2
L6TH = 0x805FC000

FUENTE = f'''
paso_dsp:
    push {{r4, r5, r6, lr}}
    ldr  r4, [r1]
    adds r5, r1, #4
    ldr  r6, lit_ptr
    ldr  r6, [r6]
    cmp  r6, #0
    beq  fin
    cmp  r4, #0
    beq  fin
    ldr  r2, lit_max
    cmp  r4, r2
    bhi  fin
bucle:
    ldr  r0, [r5]
    adds r5, #4
    mov  r1, r6
    bl   trampolin
    subs r4, #1
    bne  bucle
fin:
    pop  {{r4, r5, r6}}
    pop  {{r0}}
    bx   r0
trampolin:
    bx   r1
envio_dsp:
    push {{r4, r5, r6, lr}}
    mov  r4, r0
    ldr  r6, lit_enviar
    ldr  r1, lit_final
    bl   trampolin6
    ldr  r0, lit_extra
    ldr  r1, lit_nextra
    bl   trampolin6
    ldr  r1, lit_final
    lsls r0, r1, #2
    adds r0, r4, r0
    ldr  r2, lit_largo
    subs r1, r2, r1
    bl   trampolin6
    pop  {{r4, r5, r6}}
    pop  {{r0}}
    bx   r0
trampolin6:
    bx   r6
    .align 2
lit_ptr:    .word {PUNTERO_ENVIO:#x}
lit_max:    .word {MAX_PAL}
lit_enviar: .word {ENVIAR_PALABRAS | 1:#x}
lit_final:  .word {FINAL_PAL:#x}
lit_largo:  .word {LARGO:#x}
lit_extra:  .word 0
lit_nextra: .word 0
'''
# Bytes ya ensamblados (independientes de la posición si empiezan en una dirección alineada a 4); las dos
# últimas palabras (lit_extra, lit_nextra) se rellenan al parchear. Fuente única: arm_thumb.json, que también
# usa el editor (core/firmware/arm.mjs). 'parche_arm.py --verificar' lo regenera con keystone y lo compara.
import json as _json, os as _os
_THUMB = _json.load(open(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), 'arm_thumb.json')))
CODIGO_THUMB = bytes.fromhex(_THUMB['codigo'])
OFF_PASO, OFF_ENVIO, OFF_LIT_EXTRA = _THUMB['off_paso'], _THUMB['off_envio'], _THUMB['off_lit_extra']
assert _THUMB['version'] == VERSION

def ensamblar(org):
    from keystone import Ks, KS_ARCH_ARM, KS_MODE_THUMB
    code, _ = Ks(KS_ARCH_ARM, KS_MODE_THUMB).asm(FUENTE, org)
    return bytes(code)

def bl(desde, hacia):
    off = (hacia - (desde + 4)) >> 1
    assert -(1 << 21) <= off < (1 << 21)
    hi = 0xF000 | ((off >> 11) & 0x7FF); lo = 0xF800 | (off & 0x7FF)
    return struct.pack('<HH', hi, lo)

def suma(img, n):
    return sum(struct.unpack_from(f'<{n}I', img, 0x10)) & 0xFFFFFFFF

def parchear(img, extra=b''):
    """img: copia ARM original. extra: bloques de carga del DSP a insertar antes de FINAL_INIT."""
    img = bytearray(img); assert len(extra) % 4 == 0
    size = struct.unpack_from('<I', img, 8)[0]; fin = 0x10 + size * 4
    assert fin == len(img), 'imagen con tamaño inesperado'
    assert struct.unpack_from('<I', img, 0xC)[0] == suma(img, size), 'suma de la copia ARM incorrecta'
    assert img[LLAMADA - BASE:LLAMADA - BASE + 4] == bl(LLAMADA, STUB), 'la llamada del comando 0x04 no coincide'
    assert img[STUB - BASE:STUB - BASE + 2] == b'\x70\x47', 'el manejador 0x04 original no es "bx lr"'
    assert img[LLAMADA_ARRANQUE - BASE:LLAMADA_ARRANQUE - BASE + 4] == bl(LLAMADA_ARRANQUE, ENVIAR_PALABRAS), \
        'la llamada de arranque del DSP no coincide'
    assert struct.unpack_from('<III', img, LIT_LARGO - BASE) == (LARGO, 0x12382, FLUJO), 'flujo de arranque inesperado'
    org = BASE + ((fin + 3) & ~3)
    code = bytearray(CODIGO_THUMB)
    p_extra = org + len(code) + 24                       # tras el código y la firma
    struct.pack_into('<II', code, OFF_LIT_EXTRA, p_extra, len(extra) // 4)
    firma = b'L6IRPASO' + struct.pack('<IIII', VERSION, (org + OFF_PASO) | 1, (org + OFF_ENVIO) | 1, len(extra) // 4)
    nuevo = bytearray(img) + b'\0' * (org - BASE - fin) + code + firma
    assert BASE + len(nuevo) == p_extra
    nuevo += extra
    nuevo[LLAMADA - BASE:LLAMADA - BASE + 4] = bl(LLAMADA, org + OFF_PASO)
    nuevo[LLAMADA_ARRANQUE - BASE:LLAMADA_ARRANQUE - BASE + 4] = bl(LLAMADA_ARRANQUE, org + OFF_ENVIO)
    nsize = (len(nuevo) - 0x10) // 4
    assert nsize < 0x40001, 'la copia no cabe según el bootloader'
    assert BASE + len(nuevo) <= L6TH, f'no cabe: pisaría la tabla L6TH ({BASE + len(nuevo) - L6TH} bytes de más)'
    struct.pack_into('<I', nuevo, 8, nsize)
    struct.pack_into('<I', nuevo, 0xC, suma(nuevo, nsize))
    return bytes(nuevo), org

if __name__ == '__main__':
    if sys.argv[1:] == ['--verificar']:
        for o in (0x805E0C8C, 0x805F0000):
            c = ensamblar(o); assert c == CODIGO_THUMB, c.hex()
        print('código Thumb: OK'); sys.exit()
    src = open(sys.argv[1], 'rb').read()
    extra = open(sys.argv[3], 'rb').read() if len(sys.argv) > 3 else b''
    out, org = parchear(src, extra)
    open(sys.argv[2], 'wb').write(out)
    print(f'código nuevo en {org:#x}; {len(extra) // 4} palabras extra para el DSP; imagen {len(src):#x} -> {len(out):#x} bytes')
