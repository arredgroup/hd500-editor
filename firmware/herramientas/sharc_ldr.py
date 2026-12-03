#!/usr/bin/env python3
"""Extrae el flujo de arranque SHARC (ADSP-2136x) incrustado en la imagen ARM de la POD HD.
Uso: python3 sharc_ldr.py arm_img2.bin outdir"""
import struct, sys, os
img = open(sys.argv[1], 'rb').read(); out = sys.argv[2]; BASE = 0x80580000
start = 0x805a3448 - BASE                    # referenciado por FUN_80587c60 (arranque del DSP)
kernel = img[start:start + 0x600]           # kernel de arranque: 256 instrucciones de 48 bits
body = img[start + 0x600:start + 0x600 + 0xc21a * 4]
TAG = {0: 'FINAL_INIT', 1: 'ZERO_LDATA', 2: 'ZERO_L48', 3: 'INIT_L16', 4: 'INIT_L32', 5: 'INIT_L48', 6: 'INIT_L64'}
SZ = {3: 2, 4: 4, 5: 6, 6: 8}
os.makedirs(out, exist_ok=True); open(os.path.join(out, 'kernel.bin'), 'wb').write(kernel)
o, blocks = 0, []
while o + 12 <= len(body):
    t, c, a = struct.unpack_from('<3I', body, o); o += 12
    name = TAG.get(t, f'?{t:x}')
    n = c * SZ.get(t, 0)
    pad = ((c + 1) // 2) * 12 if t == 5 else (n + 3) & ~3   # 48 bits: se empaquetan de a pares en 3 palabras
    data = body[o:o + n]
    blocks.append((name, c, a, o, n))
    if n: open(os.path.join(out, f'{name}_{a:06x}.bin'), 'wb').write(data)
    o += pad
    if t == 0: break
with open(os.path.join(out, 'bloques.txt'), 'w') as f:
    for b in blocks: f.write(f'{b[0]:11s} n={b[1]:#7x} dir={b[2]:#08x} off={b[3]:#07x} bytes={b[4]:#x}\n')
print(open(os.path.join(out, 'bloques.txt')).read())
print('consumido', hex(o), 'de', hex(len(body)))
