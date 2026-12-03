// Bloques extra para el arranque del DSP (formato de carga de ADI: [tipo, cantidad, dirección] + datos).
// El programa DSP de Line 6 no se modifica: el parche ARM inserta estos bloques justo antes de FINAL_INIT.
// Referencia en Python: firmware/herramientas/dsp_flujo.py.
export const STREAM = 0x805A3448 - 0x80580000;   // posición del flujo en la copia ARM (núcleo 0x600 + cuerpo)
export const LENGTH = 0xC21A * 4;
export const FINAL = 0x3025C;                     // FINAL_INIT dentro del cuerpo
export const CODE_ZONE = [0x93E00, 0x94000];      // RAM de instrucciones libre (el código de Line 6 acaba en 0x93DF2)
const BASES = { 8: 0x5FA22E, 9: 0x5F9D1E, 10: 0x5F9388, 11: 0x5F7E76, 12: 0x5F4FA2, 13: 0x5EF200 };
const BASE0 = 0x5FA4C2;
const EMPTY = [0x90671, 0x90671, 0, 0, 0, 0];
const SZ = { 3: 2, 4: 4, 5: 6, 6: 8 };

/** Dirección en SDRAM de la entrada (6 palabras) de la plantilla de modelo / sub-bloque 'id'. */
export function templateAddress(id) {
  let b = BASE0;
  for (let bit = 8; bit < 14; bit++) if ((id >> bit) & 1) b = BASES[bit];
  return b + id * 6;
}

const pad = (t, c) => (t === 5 ? Math.floor((c + 1) / 2) * 12 : (c * (SZ[t] ?? 0) + 3) & ~3);

export function readBlocks(body, end = body.length) {
  const out = [];
  let o = 0;
  while (o < end) {
    const t = body.readUInt32LE(o), c = body.readUInt32LE(o + 4), a = body.readUInt32LE(o + 8); o += 12;
    out.push({ t, c, a, d: body.subarray(o, o + c * (SZ[t] ?? 0)) }); o += pad(t, c);
  }
  if (o !== end) throw new Error('DSP boot stream: unexpected block layout');
  return out;
}

function writeBlocks(bl) {
  const parts = [];
  for (const { t, c, a, d } of bl) {
    const h = Buffer.alloc(12); h.writeUInt32LE(t); h.writeUInt32LE(c, 4); h.writeUInt32LE(a, 8);
    parts.push(h, d, Buffer.alloc(pad(t, c) - d.length));
  }
  return Buffer.concat(parts);
}

// Memoria resultante: claves 'd<dir>' (32 bits) y 'p<dir>' (48 bits, como número: cabe en 2^53).
function memory(bl, m = new Map()) {
  for (const { t, c, a, d } of bl) {
    if (t === 1) for (let k = 0; k < c; k++) m.set('d' + (a + k), 0);
    else if (t === 2) for (let k = 0; k < c; k++) m.set('p' + (a + k), 0);
    else if (t === 4) for (let k = 0; k < c; k++) m.set('d' + (a + k), d.readUInt32LE(4 * k));
    else if (t === 3) for (let k = 0; k < c; k++) m.set('d' + (a + k), d.readUInt16LE(2 * k));
    else if (t === 5) for (let k = 0; k < c; k++) m.set('p' + (a + k), d.readUIntLE(6 * k, 6));
  }
  return m;
}

export const streamBody = arm => arm.subarray(STREAM + 0x600, STREAM + 0x600 + LENGTH);

/** codes: [{org, code: Buffer (instrucciones de 6 bytes)}]; entries: [{addr, words: [6]}]. */
export function extraBlocks(codes, entries) {
  const used = [];
  for (const { org, code } of codes) {
    const n = code.length / 6;
    if (!Number.isInteger(n) || !n) throw new Error('effect code must be whole 48-bit instructions');
    if (org < CODE_ZONE[0] || org + n > CODE_ZONE[1]) throw new Error(`effect code outside 0x93E00-0x93FFF (${org.toString(16)}, ${n} instructions)`);
    for (const u of used) if (org < u.org + u.n && u.org < org + n) throw new Error(`effect code overlaps at 0x${org.toString(16)}`);
    used.push({ org, n });
  }
  const addrs = entries.map(e => e.addr);
  if (new Set(addrs).size !== addrs.length) throw new Error('two effects use the same DSP template id');
  const bl = entries.map(({ addr, words }) => { const d = Buffer.alloc(4 * words.length); words.forEach((w, k) => d.writeUInt32LE(w >>> 0, 4 * k)); return { t: 4, c: words.length, a: addr, d }; });
  for (const { org, code } of codes) bl.push({ t: 5, c: code.length / 6, a: org, d: code });
  return writeBlocks(bl);
}

/** Simula la carga (flujo original hasta FINAL_INIT + extra) y comprueba que sólo cambia lo previsto. */
export function verify(arm, extra, codes, entries) {
  const m0 = memory(readBlocks(streamBody(arm), FINAL));
  for (const { org, code } of codes)
    for (let k = 0; k < code.length / 6; k++) if (m0.get('p' + (org + k))) throw new Error(`DSP instruction RAM 0x${(org + k).toString(16)} is used by Line 6 code`);
  for (const { addr } of entries) {
    const cur = Array.from({ length: 6 }, (_, k) => m0.get('d' + (addr + k)) ?? 0);
    if (cur.some((v, k) => v !== EMPTY[k])) throw new Error(`DSP template 0x${addr.toString(16)} is not free`);
  }
  const added = readBlocks(extra), m1 = memory(added, new Map(m0));
  const allowed = new Set();
  for (const { addr, words } of entries) words.forEach((_, k) => allowed.add('d' + (addr + k)));
  for (const { org, code } of codes) for (let k = 0; k < code.length / 6; k++) allowed.add('p' + (org + k));
  for (const [k, v] of m1) if (!allowed.has(k) && (m0.get(k) ?? 0) !== v) throw new Error('DSP memory changed outside the expected places');
  for (const { org, code } of codes) for (let k = 0; k < code.length / 6; k++) if (m1.get('p' + (org + k)) !== code.readUIntLE(6 * k, 6)) throw new Error('DSP code verification failed');
  for (const { addr, words } of entries) words.forEach((w, k) => { if (m1.get('d' + (addr + k)) !== w >>> 0) throw new Error('DSP template verification failed'); });
  const n = codes.reduce((s, c) => s + c.code.length / 6, 0);
  return { blocks: added.length, bytes: extra.length, instructions: n, free: CODE_ZONE[1] - CODE_ZONE[0] - n, templates: entries.length };
}
