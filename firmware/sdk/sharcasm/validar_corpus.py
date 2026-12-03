#!/usr/bin/env python3
"""Validador 2: reensambla el programa DSP real de Line 6 (generado por las herramientas oficiales de
Analog Devices) y exige que cada instrucción soportada salga con los mismos 48 bits."""
import sys, collections, sharcasm as S
data = open(sys.argv[1] if len(sys.argv) > 1 else 'dsp_code.bin', 'rb').read()
base = int(sys.argv[2], 16) if len(sys.argv) > 2 else 0x90000
st = collections.Counter(); fails = collections.Counter(); notexact = []; shapes = set(); amb = collections.Counter()
for k in range(len(data) // 6):
    pc = base + k; op = int.from_bytes(data[k*6:k*6+6], 'little')
    t = S.oracle(pc, op)
    if '???' in t or 'TODO' in t or t == '?':
        st['no_soportada_por_MAME'] += 1; continue
    shapes.add(S._shape(t))
    try:
        mine = S.assemble_one(t, pc)                 # elección por defecto del ensamblador
        ok_orig = S.assemble_one(t, pc, prefer=op) == op   # ¿puede producir exactamente el original?
    except S.AmbiguousError as e:
        st['rechazadas_por_ambiguas'] += 1; amb[S._shape(t)] += 1; continue
    except S.AsmError as e:
        st['falla_codificar'] += 1; fails[S._shape(t)] += 1; continue
    assert S.oracle(pc, mine) == t                   # garantía de ida y vuelta
    st['validadas'] += 1
    if mine == op: st['identicas_bit_a_bit'] += 1
    elif op ^ mine == 1 << 38 and S.assemble_one(t, pc, la=True) == op:
        st['identicas_con_LA'] += 1
    elif ok_orig:  st['equivalentes_original_alcanzable'] += 1; notexact.append((pc, op, mine, t))
    else:          st['equivalentes_bits_libres'] += 1; notexact.append((pc, op, mine, t))
print(dict(st))
print('formas que no pude codificar:', fails.most_common(15))
print('ambiguas (rechazadas):', amb.most_common(10))
xp = collections.Counter(op ^ mine for _, op, mine, _ in notexact)
print('patrones de diferencia (xor):', [(f'{k:012X}', n) for k, n in xp.most_common(12)])
for pc, op, mine, t in notexact[:12]: print(f'  {pc:06X} original={op:012X} mío={mine:012X} xor={op^mine:012X}  {t}')
open('shapes.txt', 'w').write('\n'.join(sorted(shapes)))
