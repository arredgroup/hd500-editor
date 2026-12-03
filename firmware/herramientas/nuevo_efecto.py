#!/usr/bin/env python3
"""Crea el esqueleto de un efecto nuevo (carpeta en firmware/efectos/) listo para ensamblar y probar:
  <id>.asm      proceso / parámetro / inicialización / constructor del modelo (ejemplo: ganancia con mezcla)
  efecto.json   plantillas DSP (ids libres), modelo L6TD (nombre, donante, curvas de las perillas)
  referencia.py modelo en Python del efecto (para probar_efecto.py)

Uso: python3 nuevo_efecto.py mi_efecto "Mi efecto" [--donante 0x02030020]
Luego: editar el .asm -> python3 empaquetar.py ../efectos/mi_efecto -> python3 probar_efecto.py ../efectos/mi_efecto

Los ids de plantilla se toman de las listas de entradas vacías del firmware 2.62 de la POD HD Desktop (el
constructor comprueba igualmente que estén libres en TU firmware y se niega si no)."""
import argparse, glob, json, os, re, sys
AQUI = os.path.dirname(os.path.abspath(__file__))
EFECTOS = os.path.join(AQUI, '..', 'efectos')
MODELOS_LIBRES = [0x802, 0x806, 0x80B, 0x811, 0x815, 0x817, 0x819, 0x81A, 0x81B, 0x81D, 0x81E, 0x81F]
SUBS_LIBRES = [0x106, 0x108, 0x109, 0x10D, 0x10F, 0x110, 0x112, 0x113, 0x114, 0x119, 0x11A, 0x120]
num = lambda v: int(v, 16) if isinstance(v, str) else int(v)

ASM = """; ===== {nombre} =====
; Plantilla de MODELO {mod:#x}    = [0x90671, {p}_modelo, 0x9075B, 0, 0, 0]
; Plantilla de SUB-BLOQUE {sub:#x} = [{p}_param, {p}_inic, {p}_proceso, 8, 0, 2]
; Parámetros: 1 = ganancia, 2 = mezcla (0 = seco, 1 = efecto). Estado (DM, I0): +1 ganancia, +2 mezcla.
; Contrato: proceso con I0 = estado, I1 = entrada, I2 = salida (16 muestras). Guardar/restaurar los L y M que se toquen.
.org 0x{org:05X}
{p}_proceso:
    R0 = L1
    DM(0x00000006, I0) = R0
    R0 = L2
    DM(0x00000007, I0) = R0
    L1 = 0x00000000
    L2 = 0x00000000
    R4 = DM(0x00000001, I0)                ; ganancia
    R5 = DM(0x00000002, I0)                ; mezcla
    R14 = 0x3F800000
    F6 = F14 - F5                          ; 1 - mezcla
    F4 = F4 * F5                           ; ganancia * mezcla
    F4 = F4 + F6                           ; y = x * (ganancia*mezcla + 1 - mezcla)
    LCNTR = 0x0010, DO ({p}_fin) UNTIL LCE
    R0 = DM(I1, 0x01)
    F7 = F0 * F4
{p}_fin: DM(I2, 0x01) = R7
    R0 = DM(0x00000006, I0)
    L1 = R0
    R0 = DM(0x00000007, I0)
    L2 = R0
    RTS

{p}_param:
    M0 = R1
    DM(M0, I0) = R0
    RTS

{p}_inic:
    R0 = 0x3F800000
    DM(0x00000001, I0) = R0
    DM(0x00000002, I0) = R0
    R0 = R0 XOR R0
    RTS

{p}_modelo:
    R0 = 0x00000001
    DM(I7, 0x01) = R0
    DM(I7, 0x01) = R1
    CALL (0x00090771)
    R0 = 0x{sub:08X}
    R1 = 0x00000000
    R2 = 0x00000000
    CALL (0x0009078A)
    R0 = R0 XOR R0,  R1 = DM(I7, -0x02)
    MODIFY (I0, 0x00000006)
    RTS
"""

REF = '''"""Referencia en Python de {nombre} (la usa herramientas/probar_efecto.py)."""
import numpy as np
PARAMS = {{1: 2.0, 2: 0.5}}

def referencia(x, p):
    g, m = np.float32(p.get(1, 1.0)), np.float32(p.get(2, 1.0))
    k = np.float32(np.float32(g * m) + np.float32(1 - m))
    return np.asarray(x, np.float32) * k
'''

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('id'); ap.add_argument('nombre')
    ap.add_argument('--donante', default='0x02030020', help='modelo de Line 6 cuya descripción (nombres de perillas) se copia')
    a = ap.parse_args()
    if not re.fullmatch(r'[a-z][a-z0-9_]{1,20}', a.id): sys.exit('id: minúsculas, números y _ (2-21 caracteres)')
    dest = os.path.join(EFECTOS, a.id)
    if os.path.exists(dest): sys.exit(f'{dest} ya existe')
    mans = [json.load(open(f, encoding='utf-8')) for f in glob.glob(os.path.join(EFECTOS, '*', 'efecto.json'))]
    usados = {num(p['id']) for m in mans for p in m['plantillas']}
    fin = max([num(m['codigo']['org']) + m['codigo']['instrucciones'] for m in mans if 'codigo' in m] + [0x93E00])
    org = (fin + 0xF) & ~0xF
    mod = next(i for i in MODELOS_LIBRES if i not in usados); sub = next(i for i in SUBS_LIBRES if i not in usados)
    ids_l6td = {num(x['id']) for m in mans for x in (m.get('modelos_l6td') or ([m['modelo_l6td']] if 'modelo_l6td' in m else []))}
    l6 = next(i for i in range(0x020300F0, 0x02030100) if i not in ids_l6td)
    os.makedirs(dest)
    p = a.id[:12]
    open(os.path.join(dest, f'{a.id}.asm'), 'w', encoding='utf-8').write(ASM.format(nombre=a.nombre, mod=mod, sub=sub, org=org, p=p))
    open(os.path.join(dest, 'referencia.py'), 'w', encoding='utf-8').write(REF.format(nombre=a.nombre))
    man = {'id': a.id, 'nombre': a.nombre, 'version': 1, 'tipo': 'fx', 'fuente': f'{a.id}.asm',
           'descripcion': 'Ejemplo: ganancia con mezcla. Perilla 1: ganancia (0 a 4x); Mix: mezcla.',
           'plantillas': [{'tipo': 'modelo', 'id': f'{mod:#x}', 'entrada': ['0x90671', f'@{p}_modelo', '0x9075B', 0, 0, 0]},
                          {'tipo': 'subbloque', 'id': f'{sub:#x}', 'entrada': [f'@{p}_param', f'@{p}_inic', f'@{p}_proceso', 8, 0, 2]}],
           'modelo_l6td': {'id': f'0x{l6:08X}', 'nombre': a.nombre[:31], 'donante': a.donante,
                           'controles': [{'control': 0, 'nombre': 'Ganancia', 'param': 1, 'puntos': [k * 0.5 for k in range(9)]},
                                         {'control': 5, 'nombre': 'Mix', 'param': 2, 'puntos': [k / 8 for k in range(9)]}]}}
    json.dump(man, open(os.path.join(dest, 'efecto.json'), 'w', encoding='utf-8'), indent=2, ensure_ascii=False)
    print(f'creado {dest}: código en {org:#x}, modelo DSP {mod:#x}, sub-bloque {sub:#x}, modelo L6TD 0x{l6:08X}')
    print(f'siguiente: python3 empaquetar.py {dest} && python3 probar_efecto.py {dest}')

if __name__ == '__main__':
    main()
