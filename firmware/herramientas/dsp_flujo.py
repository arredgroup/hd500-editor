"""Bloques extra para el arranque del DSP (formato de carga de ADI: [tipo, cantidad, dirección] + datos).

El ARM manda al DSP su programa desde 0x805A3448 (núcleo de 0x600 bytes + cuerpo de 0xC21A palabras).
El firmware propio NO modifica esos bytes: parche_arm.py hace que el ARM inserte estos bloques justo antes
de FINAL_INIT (cuerpo + 0x3025C). Como el cargador del DSP procesa los bloques en orden, los nuestros se
escriben después de los de Line 6 y antes de que el DSP empiece a ejecutar.

Bloques que se generan:
  INIT_L48 (tipo 5): código de cada efecto en la RAM de instrucciones libre 0x93E00-0x93FFF
  INIT_L32 (tipo 4): las 6 palabras de cada plantilla de modelo / sub-bloque en las tablas de SDRAM
verificar() simula la carga completa (original + extra) y comprueba que sólo cambian esas posiciones."""
import struct

BASE, INICIO = 0x80580000, 0x805A3448 - 0x80580000
LARGO = 0xC21A * 4
FINAL = 0x3025C                          # cabecera FINAL_INIT + tabla de vectores: no se toca
SZ = {3: 2, 4: 4, 5: 6, 6: 8}
ZONA_CODIGO = (0x93E00, 0x94000)         # RAM de instrucciones libre del bloque 0 (el código de Line 6 acaba en 0x93DF2)
BASES = {None: 0x5FA4C2, 8: 0x5FA22E, 9: 0x5F9D1E, 10: 0x5F9388, 11: 0x5F7E76, 12: 0x5F4FA2, 13: 0x5EF200}
VACIA = [0x90671, 0x90671, 0, 0, 0, 0]   # entrada de plantilla sin usar

def dir_plantilla(tid):
    """Dirección (SDRAM) de la entrada de 6 palabras de la plantilla 'tid' (modelo o sub-bloque)."""
    b = BASES[None]
    for bit in range(8, 14):
        if tid >> bit & 1: b = BASES[bit]
    return b + tid * 6

def relleno(t, c):
    return ((c + 1) // 2) * 12 if t == 5 else (c * SZ.get(t, 0) + 3) & ~3

def leer_bloques(body, fin=None):
    o, bl = 0, []
    fin = len(body) if fin is None else fin
    while o < fin:
        t, c, a = struct.unpack_from('<3I', body, o); o += 12
        n = c * SZ.get(t, 0)
        bl.append([t, c, a, bytes(body[o:o + n])]); o += relleno(t, c)
    assert o == fin, hex(o)
    return bl

def escribir_bloques(bl):
    out = bytearray()
    for t, c, a, d in bl:
        out += struct.pack('<3I', t, c, a) + bytes(d) + b'\0' * (relleno(t, c) - len(d))
    return bytes(out)

def memoria(bl, m=None):
    m = {} if m is None else m
    for t, c, a, d in bl:
        if t == 1:
            for k in range(c): m[('d', a + k)] = 0
        elif t == 2:
            for k in range(c): m[('p', a + k)] = 0
        elif t in SZ:
            w = SZ[t]
            for k in range(c): m[('p' if t == 5 else 'd', a + k)] = int.from_bytes(d[k * w:(k + 1) * w], 'little')
    return m

def cuerpo(arm):
    return bytes(arm[INICIO + 0x600: INICIO + 0x600 + LARGO])

def bloques_extra(codigos, entradas):
    """codigos: [(org, bytes de instrucciones de 48 bits)]; entradas: [(dirección, [6 palabras])]."""
    usados = []
    for org, code in codigos:
        n = len(code) // 6; assert len(code) % 6 == 0 and n
        assert ZONA_CODIGO[0] <= org and org + n <= ZONA_CODIGO[1], \
            f'código fuera de 0x93E00-0x93FFF ({org:#x}, {n} instrucciones)'
        for o2, n2 in usados:
            assert not (org < o2 + n2 and o2 < org + n), f'código solapado: {org:#x} y {o2:#x}'
        usados.append((org, n))
    dirs = [d for d, _ in entradas]
    assert len(set(dirs)) == len(dirs), 'dos efectos usan la misma plantilla'
    bl = [[4, len(v), d, struct.pack(f'<{len(v)}I', *v)] for d, v in entradas]
    bl += [[5, len(c) // 6, o, c] for o, c in codigos]
    return escribir_bloques(bl)

def verificar(arm, extra, codigos, entradas):
    """Carga simulada: flujo original hasta FINAL_INIT + extra. Devuelve un informe; lanza si algo no cuadra."""
    orig = leer_bloques(cuerpo(arm), FINAL)
    m0 = memoria(orig)
    for org, code in codigos:
        ocup = [org + k for k in range(len(code) // 6) if m0.get(('p', org + k), 0)]
        assert not ocup, f'la RAM de instrucciones {ocup[0]:#x} ya la usa Line 6'
    for d, v in entradas:
        actual = [m0.get(('d', d + k), 0) for k in range(6)]
        assert actual == VACIA, f'la plantilla en {d:#x} no está libre: {[hex(x) for x in actual]}'
    nuevos = leer_bloques(extra)
    m1 = memoria(nuevos, dict(m0))
    perm = {('d', d + k) for d, v in entradas for k in range(len(v))} | \
           {('p', o + k) for o, c in codigos for k in range(len(c) // 6)}
    dif = [k for k in set(m0) | set(m1) if m0.get(k, 0) != m1.get(k, 0) and k not in perm]
    assert not dif, f'{len(dif)} posiciones de memoria cambiadas fuera de lo previsto'
    for o, c in codigos:
        for k in range(len(c) // 6):
            assert m1[('p', o + k)] == int.from_bytes(c[6 * k:6 * k + 6], 'little')
    for d, v in entradas:
        assert [m1[('d', d + k)] for k in range(len(v))] == list(v)
    ninstr = sum(len(c) // 6 for _, c in codigos)
    libre = ZONA_CODIGO[1] - ZONA_CODIGO[0] - ninstr
    return (f'arranque DSP: {len(nuevos)} bloques extra ({len(extra)} bytes) antes de FINAL_INIT; '
            f'{ninstr} instrucciones propias (quedan {libre} libres); {len(entradas)} plantillas; memoria verificada')
