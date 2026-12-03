#!/usr/bin/env python3
"""Ensambla un efecto y completa su efecto.json (código, dirección, símbolos, huella).
Uso: python3 empaquetar.py ../efectos/decimador
El efecto.json escrito a mano define plantillas (con referencias @símbolo) y el modelo L6TD; este script
añade "codigo" y "simbolos". El ensamblador valida cada instrucción bit a bit contra el desensamblador."""
import hashlib, json, os, re, subprocess, sys
AQUI = os.path.dirname(os.path.abspath(__file__))
ASM = os.path.join(AQUI, '..', 'sdk', 'sharcasm', 'sharcasm.py')

def simbolos(asm_path):
    """Dirección de cada etiqueta (misma regla que el ensamblador: 1 instrucción por línea no vacía)."""
    org, pc, t = None, None, {}
    for ln in open(asm_path, encoding='utf-8'):
        ln = ln.split(';')[0].rstrip()
        if not ln.strip(): continue
        m = re.match(r'\s*\.org\s+(0x[0-9A-Fa-f]+)', ln)
        if m: org = pc = int(m.group(1), 16); continue
        if not ln.startswith((' ', '\t')) and ':' in ln:
            nom, resto = ln.split(':', 1); t[nom.strip()] = pc
            if not resto.strip(): continue
        pc += 1
    return org, pc, t

def empaquetar(carpeta):
    man_path = os.path.join(carpeta, 'efecto.json'); man = json.load(open(man_path, encoding='utf-8'))
    asm = os.path.join(carpeta, man['fuente']); binf = os.path.splitext(asm)[0] + '.bin'
    r = subprocess.run([sys.executable, ASM, '--registros-sistema', asm, '-o', binf], capture_output=True, text=True)
    if r.returncode: sys.exit(r.stdout + r.stderr)
    org, fin, sim = simbolos(asm)
    data = open(binf, 'rb').read(); n = len(data) // 6
    assert fin - org == n, f'las etiquetas no cuadran con el binario ({fin - org} vs {n})'
    assert 0x93E00 <= org and org + n <= 0x94000, 'el código debe quedar en 0x93E00-0x93FFF (RAM libre del bloque 0)'
    man['codigo'] = {'archivo': os.path.basename(binf), 'org': f'0x{org:05X}', 'instrucciones': n,
                     'sha256': hashlib.sha256(data).hexdigest()}
    man['simbolos'] = {k: f'0x{v:05X}' for k, v in sim.items()}
    json.dump(man, open(man_path, 'w', encoding='utf-8'), indent=2, ensure_ascii=False); open(man_path, 'a').write('\n')
    print(f'{man["nombre"]}: {n} instrucciones en 0x{org:05X}-0x{org + n - 1:05X}; {len(sim)} símbolos')

if __name__ == '__main__':
    for c in sys.argv[1:]: empaquetar(c)
