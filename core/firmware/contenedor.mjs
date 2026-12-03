// Contenedor de firmware .phf de Line 6 (IFF 'FORM'/'L6FF': HEAD con MD5 y tamaño, dinf, data = zlib) y la
// imagen L6IA que lleva dentro (secciones con suma de palabras + suma tipo Fletcher de 32 bits).
// Misma lógica que firmware/herramientas/fwbuild.py (referencia en Python).
import zlib from 'node:zlib';
import { createHash } from 'node:crypto';

const DEVID = 0x02620000;
const md5 = b => createHash('md5').update(b).digest();

/** Invierte el orden de bytes de cada palabra de 32 bits (los datos del .phf van en big-endian). */
export function swap32(b) {
  const out = Buffer.from(b), n = out.length & ~3;
  for (let i = 0; i < n; i += 4) { const a = out[i], c = out[i + 1]; out[i] = out[i + 3]; out[i + 1] = out[i + 2]; out[i + 2] = c; out[i + 3] = a; }
  return out;
}

function chunks(d) {
  if (d.toString('latin1', 0, 4) !== 'FORM' || d.toString('latin1', 8, 12) !== 'L6FF') throw new Error('not a Line 6 firmware file (.phf)');
  const end = 8 + d.readUInt32BE(4), out = {};
  for (let off = 12; off + 8 <= end;) {
    const id = d.toString('latin1', off, off + 4), len = d.readUInt32BE(off + 4);
    out[id] = { off, len }; off += 8 + len + (len & 1);
  }
  for (const k of ['HEAD', 'dinf', 'data']) if (!out[k]) throw new Error(`.phf without ${k} chunk`);
  return out;
}

/** Lee un .phf: devuelve el archivo original y la imagen L6IA en little-endian. Comprueba el MD5. */
export function readPhf(file) {
  const d = Buffer.from(file), c = chunks(d);
  const raw = zlib.inflateSync(d.subarray(c.data.off + 8, c.data.off + 8 + c.data.len));
  const head = d.subarray(c.HEAD.off + 8, c.HEAD.off + 8 + c.HEAD.len);
  if (head.indexOf(md5(raw)) < 0) throw new Error('.phf checksum (MD5) does not match');
  return { orig: d, image: swap32(raw) };
}

/** Escribe un .phf nuevo con la misma cabecera que 'orig' y la imagen dada (MD5, tamaños y zlib nuevos). */
export function writePhf(orig, image) {
  const d = Buffer.from(orig), c = chunks(d), raw = swap32(image);
  const head = Buffer.from(d.subarray(c.HEAD.off + 8, c.HEAD.off + 8 + c.HEAD.len));
  const oldMd5 = md5(zlib.inflateSync(d.subarray(c.data.off + 8, c.data.off + 8 + c.data.len)));
  const i = head.indexOf(oldMd5); if (i < 4) throw new Error('.phf HEAD without MD5');
  head.writeUInt32BE(raw.length, i - 4); md5(raw).copy(head, i);
  const dinf = Buffer.from(d.subarray(c.dinf.off + 8, c.dinf.off + 8 + c.dinf.len)); dinf.writeUInt32BE(raw.length, dinf.length - 4);
  const comp = zlib.deflateSync(raw, { level: 9 });
  const chunk = (id, b) => { const h = Buffer.alloc(8); h.write(id, 0, 'latin1'); h.writeUInt32BE(b.length, 4); return [h, b, b.length & 1 ? Buffer.alloc(1) : Buffer.alloc(0)]; };
  const body = Buffer.concat([Buffer.from('L6FF', 'latin1'), ...chunk('HEAD', head), ...chunk('dinf', dinf), ...chunk('data', comp)]);
  const top = Buffer.alloc(8); top.write('FORM', 0, 'latin1'); top.writeUInt32BE(body.length, 4);
  return Buffer.concat([top, body]);
}

/** Suma de palabras y suma de sumas parciales (ambas módulo 2^32). */
export function sums(data) {
  let s1 = 0, s2 = 0;
  for (let o = 0; o + 4 <= data.length; o += 4) { s1 = (s1 + data.readUInt32LE(o)) >>> 0; s2 = (s2 + s1) >>> 0; }
  return [s1, s2];
}

/** Secciones de la imagen L6IA: { type, h: [8 palabras de cabecera], data, sep }. */
export function readL6ia(img) {
  if (img.readUInt32LE(0) !== 0x4C364941) throw new Error('not an L6IA image');
  const head = img.subarray(0, 0x1C), secs = [];
  let o = 0x1C;
  while (o + 32 <= img.length && img.readUInt32LE(o) === DEVID) {
    const h = Array.from({ length: 8 }, (_, k) => img.readUInt32LE(o + 4 * k)), n = h[3];
    const data = Buffer.from(img.subarray(o + 32, o + 32 + 4 * n));
    const [s1, s2] = sums(data);
    if (s1 !== h[4] || s2 !== h[5]) throw new Error(`firmware section ${secs.length}: bad checksum`);
    const sep = o + 36 + 4 * n <= img.length ? img.readUInt32LE(o + 32 + 4 * n) : null;
    secs.push({ type: h[1], h, data, sep }); o += 36 + 4 * n;
  }
  return { head: Buffer.from(head), secs, tail: Buffer.from(img.subarray(o)) };
}

export function writeL6ia({ head, secs, tail }) {
  const parts = [head];
  for (const s of secs) {
    if (s.data.length % 4) throw new Error('section size must be a multiple of 4');
    const h = [...s.h]; h[3] = s.data.length / 4; [h[4], h[5]] = sums(s.data);
    const hb = Buffer.alloc(32); h.forEach((w, k) => hb.writeUInt32LE(w >>> 0, 4 * k));
    parts.push(hb, s.data);
    if (s.sep != null) { const b = Buffer.alloc(4); b.writeUInt32LE(s.sep); parts.push(b); }
  }
  parts.push(tail ?? Buffer.alloc(0));
  return Buffer.concat(parts);
}

export const armSection = secs => secs.findIndex(s => s.type === 2);                       // copia ARM 1
export const l6tdSection = secs => secs.findIndex(s => s.data.toString('latin1', 0, 4) === 'DT6L');
