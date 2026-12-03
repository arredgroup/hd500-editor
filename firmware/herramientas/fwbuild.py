#!/usr/bin/env python3
"""Constructor de firmware propio para la POD HD Desktop (referencia en Python; el editor lleva la misma
lógica en JavaScript: core/firmware/).

Entrada: el .phf oficial de Line 6 (sin modificar, lo pone el usuario), paquetes de efectos
(firmware/efectos/*/efecto.json + .bin) e IR del usuario (WAV).
Salida: un .phf nuevo con:
  - DSP: el código de cada efecto en la RAM de instrucciones libre (0x93E00-0x93FFF) y sus plantillas de
    modelo / sub-bloque en las tablas del motor de modelos de Line 6
  - ARM: comando USB 0x04 'paso al DSP' (cargar IR/parámetros en vivo desde el editor)
  - L6TD: 'cabs IR' nuevos (8 IR cada uno, una por micrófono) y modelos de efecto nuevos
  - sumas de cada sección (suma + Fletcher de 32 bits), MD5 y zlib del contenedor
Nada del contenido de pago (tabla L6TH, cabs y amplis de los paquetes) se toca ni se habilita.

Uso:
  python3 fwbuild.py firm.phf salida.phf --efecto ../efectos/conv_ir --efecto ../efectos/decimador \\
          --ir "Mi cab:a.wav,b.wav"
  python3 fwbuild.py firm.phf copia.phf --identidad      (prueba: reconstruye sin cambios)"""
import argparse, hashlib, json, os, struct, sys, zlib
import numpy as np

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import dsp_flujo, parche_arm

M32 = 0xFFFFFFFF
DEVID = 0x02620000
CAT_CABS = 0x30                          # posición en la cabecera L6TD del par (cantidad, índice) de cabs

def num(v):
    return int(v, 16) if isinstance(v, str) else int(v)

def f32(x):
    return struct.unpack('<I', struct.pack('<f', float(x)))[0]

# ------------------------------------------------------------------ contenedor .phf (IFF L6FF)
def swap32(b):
    a = np.frombuffer(bytes(b)[:len(b) // 4 * 4], dtype='<u4').byteswap()
    return a.tobytes() + bytes(b)[len(b) // 4 * 4:]

def chunks(d):
    assert d[:4] == b'FORM' and d[8:12] == b'L6FF', 'no es un contenedor L6FF'
    off, end, out = 12, 8 + struct.unpack('>I', d[4:8])[0], {}
    while off + 8 <= end:
        cid = bytes(d[off:off + 4]); ln = struct.unpack('>I', d[off + 4:off + 8])[0]
        out[cid] = (off, ln); off += 8 + ln + (ln & 1)
    return out

def phf_leer(path):
    d = open(path, 'rb').read(); c = chunks(d)
    o, l = c[b'data']; raw = zlib.decompress(d[o + 8:o + 8 + l])
    ho, hl = c[b'HEAD']
    assert hashlib.md5(raw).digest() in d[ho + 8:ho + 8 + hl], 'MD5 del contenedor no coincide'
    return d, swap32(raw)

def phf_bytes(orig, image_le):
    d = bytearray(orig); c = chunks(d); raw = swap32(image_le)
    ho, hl = c[b'HEAD']; head = bytearray(d[ho + 8:ho + 8 + hl])
    o, l = c[b'data']; oldmd5 = hashlib.md5(zlib.decompress(bytes(d[o + 8:o + 8 + l]))).digest()
    i = head.find(oldmd5); assert i >= 4
    head[i - 4:i] = struct.pack('>I', len(raw)); head[i:i + 16] = hashlib.md5(raw).digest()
    do, dl = c[b'dinf']; dinf = bytearray(d[do + 8:do + 8 + dl]); dinf[-4:] = struct.pack('>I', len(raw))
    comp = zlib.compress(raw, 9)
    body = b'L6FF' + b'HEAD' + struct.pack('>I', len(head)) + head + b'dinf' + struct.pack('>I', len(dinf)) + dinf \
        + b'data' + struct.pack('>I', len(comp)) + comp + (b'\0' if len(comp) & 1 else b'')
    return b'FORM' + struct.pack('>I', len(body)) + body

# ------------------------------------------------------------------ imagen L6IA y sus secciones
def sumas(data):
    w = np.frombuffer(bytes(data), dtype='<u4').astype(np.uint64)
    if not len(w): return 0, 0
    s1 = np.cumsum(w) & M32
    return int(s1[-1]), int(np.sum(s1) & M32)

def l6ia_leer(img):
    assert struct.unpack_from('<I', img, 0)[0] == 0x4C364941, 'no es L6IA'
    cab = img[:0x1C]; secs = []; o = 0x1C; k = 0
    while o + 32 <= len(img) and struct.unpack_from('<I', img, o)[0] == DEVID:
        h = list(struct.unpack_from('<8I', img, o)); n = h[3]
        data = img[o + 32:o + 32 + 4 * n]
        assert sumas(data) == (h[4], h[5]), f'sección {k}: sumas no coinciden'
        sep = struct.unpack_from('<I', img, o + 32 + 4 * n)[0] if o + 36 + 4 * n <= len(img) else None
        secs.append({'tipo': h[1], 'h': h, 'data': bytearray(data), 'sep': sep}); o += 36 + 4 * n; k += 1
    return cab, secs, img[o:] if o < len(img) else b''

def l6ia_escribir(cab, secs, cola=b''):
    out = bytearray(cab)
    for s in secs:
        d = bytes(s['data']); assert len(d) % 4 == 0
        h = list(s['h']); h[3] = len(d) // 4; h[4], h[5] = sumas(d)
        out += struct.pack('<8I', *h) + d
        if s['sep'] is not None: out += struct.pack('<I', s['sep'])
    return bytes(out) + cola

# ------------------------------------------------------------------ paquetes de efectos
def cargar_efecto(carpeta):
    man = json.load(open(os.path.join(carpeta, 'efecto.json'), encoding='utf-8'))
    assert 'codigo' in man, f'{carpeta}: falta "codigo" (ejecuta empaquetar.py)'
    code = open(os.path.join(carpeta, man['codigo']['archivo']), 'rb').read()
    assert hashlib.sha256(code).hexdigest() == man['codigo']['sha256'], f'{carpeta}: el .bin no coincide con efecto.json'
    sim = {k: num(v) for k, v in man['simbolos'].items()}
    def resolver(v):
        if isinstance(v, str) and v.startswith('@'): return sim[v[1:]]
        return num(v)
    entradas = [(dsp_flujo.dir_plantilla(num(p['id'])), [resolver(v) for v in p['entrada']]) for p in man['plantillas']]
    return {'man': man, 'org': num(man['codigo']['org']), 'code': code, 'entradas': entradas}

def parchear_arm(arm, efectos):
    codigos = [(e['org'], e['code']) for e in efectos]
    entradas = [x for e in efectos for x in e['entradas']]
    extra = dsp_flujo.bloques_extra(codigos, entradas)
    inf = dsp_flujo.verificar(arm, extra, codigos, entradas)
    arm2, org = parche_arm.parchear(arm, extra)
    assert dsp_flujo.cuerpo(arm2) == dsp_flujo.cuerpo(arm), 'el programa DSP de Line 6 no debe cambiar'
    return arm2, [inf, f'código ARM nuevo en {org:#x} (comando USB 0x04 y envío de bloques extra al DSP)']

# ------------------------------------------------------------------ L6TD
def dms6(palabras):
    return b'DMS6' + struct.pack('<I', 4 * len(palabras)) + struct.pack(f'<{len(palabras)}I', *palabras)

def receta_ir(h, ir):
    w = [0x10000000, num(ir['modelo_dsp'])]; clave = num(ir['clave_coef'])
    for k in range(ir['coeficientes']): w += [clave | k, f32(h[k])]
    return w

def receta_fx(modelo_dsp, controles, fijos=None):
    """Modelo + parámetros fijos (0x20000000|(sub<<10|param) = valor) + una curva por control: clave
    0x40000000|(sub<<10|param) = control<<16, y 9 puntos 0x50000000 + k*0x400000 | (sub<<10|param) = valor del
    parámetro con el control en k/8."""
    w = [0x10000000, modelo_dsp]
    for k, v in (fijos or {}).items():
        sub, param = (int(x) for x in str(k).split(':')) if ':' in str(k) else (1, int(k))
        assert 0 <= param < 1024 and 0 <= sub < 16
        w += [0x20000000 | (sub << 10) | param, f32(float(v))]
    for c in controles:
        sp = (c.get('subbloque', 1) << 10) | c['param']
        assert len(c['puntos']) == 9
        w += [0x40000000 | sp, c['control'] << 16]
        for k, v in enumerate(c['puntos']): w += [0x50000000 + (k << 22) | sp, f32(v)]
    return w

class L6TD:
    def __init__(self, data):
        self.d = bytearray(data); assert self.W(0) == 0x4C365444, 'no es L6TD'
    def W(self, o): return struct.unpack_from('<I', self.d, o)[0]
    def categorias(self):
        return [p for p in range(0x18, 0x80, 8) if self.W(p) and self.W(p + 4) < len(self.d)]
    def indice(self, p):
        return [list(struct.unpack_from('<4I', self.d, self.W(p + 4) + 16 * i)) for i in range(self.W(p))]
    def ids(self):
        return {e[0] for p in self.categorias() for e in self.indice(p)}
    def buscar(self, mid):
        for p in self.categorias():
            for e in self.indice(p):
                if e[0] == mid: return p, e
        raise KeyError(f'modelo {mid:#x} no está en L6TD')
    def alinear(self):
        while len(self.d) % 16: self.d += b'\0'
    def anadir(self, p, nuevas):
        """Añade entradas (id, 0, desc, datos) al índice de la categoría p, reubicándolo al final."""
        idx = self.indice(p); self.alinear(); pos = len(self.d)
        for e in idx + nuevas: self.d += struct.pack('<4I', *e)
        self.d += bytes(16)
        struct.pack_into('<II', self.d, p, len(idx) + len(nuevas), pos)

    def compuesta(self, irs, ir, var89):
        """DCS6: 8 variantes de micrófono (las que repiten la misma IR se guardan una vez) + variantes 8/9."""
        uniq, recetas, cual = [], [], []
        for i in range(8):
            k = i % len(irs)
            if k not in uniq: uniq.append(k); recetas.append(dms6(receta_ir(irs[k], ir)))
            cual.append(uniq.index(k))
        cuerpo = bytearray(); rel = []
        for v in recetas + var89:
            rel.append(48 + len(cuerpo)); cuerpo += v
            while len(cuerpo) % 16: cuerpo += b'\0'
        offs = [rel[c] for c in cual] + [rel[len(recetas)], rel[len(recetas) + 1]]
        return b'DCS6' + struct.pack('<I', 40 + len(cuerpo)) + struct.pack('<10I', *offs) + cuerpo

    def anadir_cabs_ir(self, cabs, ir):
        """cabs: [(nombre, [hasta 8 arrays de coeficientes])]. Variantes 8/9 (modelo 0x80D) del cab donante."""
        don = self.buscar(num(ir['cab_donante']))[1]; comp = don[3]
        offs = struct.unpack_from('<10I', self.d, comp + 8)
        var89 = [bytes(self.d[comp + offs[i]:comp + offs[i] + 8 + self.W(comp + offs[i] + 4)]) for i in (8, 9)]
        existentes = self.ids(); mid = num(ir['cab_id_inicial']); nuevas = []
        for nombre, irs in cabs:
            while mid in existentes: mid += 1
            self.alinear(); desc = len(self.d)
            self.d += struct.pack('<I', mid) + bytes(12) + b'HD Cab:'.ljust(32, b'\0') + nombre.encode('latin1', 'replace')[:31].ljust(32, b'\0')
            self.alinear(); cpos = len(self.d); self.d += self.compuesta(irs, ir, var89)
            nuevas.append([mid, 0, desc, cpos]); existentes.add(mid)
        self.anadir(CAT_CABS, nuevas)
        return [e[0] for e in nuevas]

    def anadir_fx(self, mod, modelo_dsp):
        """Modelo de efecto nuevo: se clona la descripción del donante (nombres y rangos de los controles que
        muestra el pedal), con id y nombre propios, y la receta apunta al modelo DSP del efecto."""
        mid = num(mod['id']); assert mid not in self.ids(), f'el id {mid:#x} ya existe en L6TD'
        p, don = self.buscar(num(mod['donante']))
        tam = don[3] - don[2]; assert 0x40 <= tam <= 0x400
        desc = bytearray(self.d[don[2]:don[2] + tam])
        struct.pack_into('<I', desc, 0, mid)
        desc[0x30:0x50] = mod['nombre'].encode('latin1', 'replace')[:31].ljust(32, b'\0')
        self.alinear(); dpos = len(self.d); self.d += desc
        self.alinear(); rpos = len(self.d); self.d += dms6(receta_fx(modelo_dsp, mod['controles'], mod.get('fijos')))
        self.anadir(p, [[mid, 0, dpos, rpos]])
        return mid

    def bytes(self):
        while len(self.d) % 4: self.d += b'\0'
        return bytes(self.d)

# ------------------------------------------------------------------ IR desde WAV
def leer_wav(path, n):
    from scipy.io import wavfile
    from scipy.signal import resample_poly
    from math import gcd
    fs, x = wavfile.read(path)
    if x.ndim > 1: x = x[:, 0]
    if x.dtype.kind == 'i': x = x.astype(np.float64) / float(np.iinfo(x.dtype).max)
    elif x.dtype.kind == 'u': x = (x.astype(np.float64) - 128) / 128
    x = x.astype(np.float64)
    if fs != 48000:
        g = gcd(int(fs), 48000); x = resample_poly(x, 48000 // g, int(fs) // g)
    return preparar_ir(x, n)

def preparar_ir(x, n):
    """Recorta a n muestras con un final suave (medio coseno en el último 20 %) y normaliza a energía 1."""
    h = np.zeros(n); m = min(n, len(x)); h[:m] = x[:m]
    nf = n // 5; h[-nf:] *= 0.5 * (1 + np.cos(np.linspace(0, np.pi, nf)))
    e = np.sqrt(np.sum(h ** 2)); h = h / e if e > 0 else h
    return h.astype(np.float32)

def leer_wav48(path, n):
    """WAV -> primeras n muestras a 48 kHz (sin recortar ni normalizar)."""
    from scipy.io import wavfile
    from scipy.signal import resample_poly
    from math import gcd
    fs, x = wavfile.read(path)
    if x.ndim > 1: x = x[:, 0]
    x = x.astype(np.float64)
    if fs != 48000:
        g = gcd(int(fs), 48000); x = resample_poly(x, 48000 // g, int(fs) // g)
    return x[:n]

CURVAS = json.load(open(os.path.join(AQUI, 'curvas_mic.json')))

def fir_fase_minima(db, nfft=4096, taps=256):
    c = np.fft.ifft(np.concatenate([db, db[-2:0:-1]]) * np.log(10) / 20).real
    f = np.zeros(nfft); f[0] = c[0]; f[1:nfft // 2] = 2 * c[1:nfft // 2]; f[nfft // 2] = c[nfft // 2]
    g = np.fft.ifft(np.exp(np.fft.fft(f))).real[:taps]
    fade = taps // 4; k = np.arange(taps - fade, taps)
    g[taps - fade:] *= 0.5 * (1 + np.cos(np.pi * (k - (taps - fade)) / fade))
    return g

def variantes_mic(x48, n, origen=0):
    """8 IR (una por mic del pedal) desde una IR grabada con el mic 'origen' (ver core/firmware/ir.mjs)."""
    hz = np.array(CURVAS['hz']); f = np.arange(2049) * 48000 / 4096
    h = np.asarray(x48, np.float64)[:n]; out = []
    for k in range(8):
        if k == origen: out.append(preparar_ir(h, n)); continue
        d = np.array(CURVAS['db'][k]) - np.array(CURVAS['db'][origen])
        db = np.interp(np.log(np.maximum(f, 1e-9)), np.log(hz), d)
        out.append(preparar_ir(np.convolve(h, fir_fase_minima(db))[:n], n))
    return out

# ------------------------------------------------------------------ principal
def construir(phf_in, carpetas=(), cabs=(), identidad=False, mic_origen=None):
    """Devuelve (bytes del .phf nuevo, informe). cabs: [(nombre, [rutas WAV o arrays])]."""
    orig, img = phf_leer(phf_in)
    cab, secs, cola = l6ia_leer(img)
    rep = []
    if not identidad:
        efectos = [cargar_efecto(c) for c in carpetas]
        i_arm = next(i for i, s in enumerate(secs) if s['tipo'] == 2)
        arm, inf = parchear_arm(bytes(secs[i_arm]['data']), efectos)
        secs[i_arm]['data'] = bytearray(arm); rep += inf
        i_td = next(i for i, s in enumerate(secs) if s['data'][:4] == b'DT6L')
        td = L6TD(secs[i_td]['data']); cambios = []
        for e in efectos:
            m = e['man']
            if m['tipo'] == 'cab-ir' and cabs:
                ir = m['ir']
                n = ir['coeficientes']
                def prep(irs):
                    if len(irs) == 1 and isinstance(irs[0], str) and mic_origen is not None:
                        return variantes_mic(leer_wav48(irs[0], n), n, mic_origen)   # una IR -> 8 variantes de mic
                    return [leer_wav(x, n) if isinstance(x, str) else preparar_ir(np.asarray(x), n) for x in irs][:8]
                lista = [(nom, prep(irs)) for nom, irs in cabs]
                ids = td.anadir_cabs_ir(lista, ir)
                cambios.append('cabs IR ' + ', '.join(f'{n} ({i:#x})' for (n, _), i in zip(cabs, ids)))
            elif m['tipo'] == 'fx':
                modelo = next(num(p['id']) for p in m['plantillas'] if p['tipo'] == 'modelo')
                for ml in m.get('modelos_l6td') or ([m['modelo_l6td']] if 'modelo_l6td' in m else []):
                    mid = td.anadir_fx(ml, modelo)
                    cambios.append(f'efecto {ml["nombre"]} ({mid:#x})')
        if cambios:
            secs[i_td]['data'] = bytearray(td.bytes())
            rep.append(f'L6TD: {len(td.d):#x} bytes; ' + '; '.join(cambios))
    img2 = l6ia_escribir(cab, secs, cola)
    salida = phf_bytes(orig, img2)
    # verificación: volver a leerlo todo; las secciones que no tocamos (incluida L6TH) quedan idénticas
    import tempfile
    with tempfile.NamedTemporaryFile(suffix='.phf') as t:
        t.write(salida); t.flush(); _, img3 = phf_leer(t.name)
    _, s3, _ = l6ia_leer(img3)
    _, s0, _ = l6ia_leer(img)
    assert img3 == img2 and len(s3) == len(s0)
    tocadas = [i for i, (a, b) in enumerate(zip(s0, s3)) if a['data'] != b['data']]
    assert all(s0[i]['tipo'] == 2 or s0[i]['data'][:4] == b'DT6L' for i in tocadas), 'se modificó una sección no prevista'
    rep.append(f'{len(s3)} secciones, sumas y MD5 verificados; secciones modificadas: {tocadas}')
    return salida, rep

if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('entrada'); ap.add_argument('salida')
    ap.add_argument('--efecto', action='append', default=[], help='carpeta de un efecto (con efecto.json)')
    ap.add_argument('--ir', action='append', default=[], help='"Nombre:ir1.wav,ir2.wav,..." (hasta 8 por cab)')
    ap.add_argument('--identidad', action='store_true')
    ap.add_argument('--mic-origen', type=int, default=None,
                    help='con UN solo WAV por cab: genera las 8 variantes de mic suponiendo que se grabó con este mic (0 = 57 On Axis)')
    a = ap.parse_args()
    cabs = [(s.split(':', 1)[0], s.split(':', 1)[1].split(',')) for s in a.ir]
    if cabs and not any(json.load(open(os.path.join(c, 'efecto.json')))['tipo'] == 'cab-ir' for c in a.efecto):
        sys.exit('--ir necesita el efecto conv_ir (--efecto efectos/conv_ir)')
    salida, rep = construir(a.entrada, a.efecto, cabs, a.identidad, a.mic_origen)
    open(a.salida, 'wb').write(salida)
    print('\n'.join(rep + [f'escrito {a.salida} ({len(salida)} bytes)']))
