// Tabla de modelos L6TD (sección 'DT6L' del firmware): índice por categoría, descripción de cada modelo
// (nombre y controles que muestra el pedal) y su receta para el DSP ('DMS6' simple o 'DCS6' compuesto).
// Sólo se AÑADEN modelos; los existentes (y los de pago) no se tocan. Referencia: fwbuild.py (clase L6TD).
const CAT_CABS = 0x30;
export const num = v => (typeof v === 'string' ? parseInt(v, 16) : Number(v));
const f32 = x => { const b = Buffer.alloc(4); b.writeFloatLE(x); return b.readUInt32LE(); };
const u32s = ws => { const b = Buffer.alloc(4 * ws.length); ws.forEach((w, k) => b.writeUInt32LE(w >>> 0, 4 * k)); return b; };
export const dms6 = ws => Buffer.concat([Buffer.from('DMS6', 'latin1'), u32s([4 * ws.length]), u32s(ws)]);

/** Receta de una IR: modelo DSP + un par (clave|k, coeficiente) por coeficiente. */
export function irRecipe(h, ir) {
  const w = [0x10000000, num(ir.modelo_dsp)], key = num(ir.clave_coef);
  for (let k = 0; k < ir.coeficientes; k++) w.push((key | k) >>> 0, f32(h[k]));
  return w;
}

/** Receta de un efecto: modelo + por cada control una curva de 9 puntos que lleva el control (0..1) al
 *  parámetro: clave 0x40000000|(sub<<10|param) = control<<16; puntos 0x50000000 + k*0x400000 | (sub<<10|param). */
export function fxRecipe(model, controls) {
  const w = [0x10000000, model];
  for (const c of controls) {
    const sp = ((c.subbloque ?? 1) << 10) | c.param;
    if (c.puntos.length !== 9) throw new Error('each control curve needs 9 points');
    w.push((0x40000000 | sp) >>> 0, c.control << 16);
    c.puntos.forEach((v, k) => w.push(((0x50000000 + (k << 22)) | sp) >>> 0, f32(v)));
  }
  return w;
}

export class L6TD {
  constructor(data) { this.d = Buffer.from(data); if (this.W(0) !== 0x4C365444) throw new Error('not an L6TD table'); }
  W(o) { return this.d.readUInt32LE(o); }
  categories() { const out = []; for (let p = 0x18; p < 0x80; p += 8) if (this.W(p) && this.W(p + 4) < this.d.length) out.push(p); return out; }
  index(p) { return Array.from({ length: this.W(p) }, (_, i) => [0, 1, 2, 3].map(k => this.W(this.W(p + 4) + 16 * i + 4 * k))); }
  ids() { return new Set(this.categories().flatMap(p => this.index(p).map(e => e[0]))); }
  find(id) { for (const p of this.categories()) for (const e of this.index(p)) if (e[0] === id) return { p, e }; throw new Error(`model 0x${id.toString(16)} not in L6TD`); }
  append(b) { this.d = Buffer.concat([this.d, b]); }
  align() { const r = this.d.length % 16; if (r) this.append(Buffer.alloc(16 - r)); return this.d.length; }
  /** Añade entradas al índice de la categoría p (el índice se reubica al final de la tabla). */
  addToIndex(p, entries) {
    const idx = this.index(p), pos = this.align();
    this.append(u32s([...idx, ...entries].flat())); this.append(Buffer.alloc(16));
    this.d.writeUInt32LE(idx.length + entries.length, p); this.d.writeUInt32LE(pos, p + 4);
  }

  /** cabs: [{name, irs: [Float32Array x hasta 8]}] -> ids nuevos. Las variantes 8/9 se copian del cab donante. */
  addIrCabs(cabs, ir) {
    const { e: don } = this.find(num(ir.cab_donante)), comp = don[3];
    const offs = Array.from({ length: 10 }, (_, k) => this.W(comp + 8 + 4 * k));
    const var89 = [8, 9].map(i => Buffer.from(this.d.subarray(comp + offs[i], comp + offs[i] + 8 + this.W(comp + offs[i] + 4))));
    const existing = this.ids(), news = [];
    let id = num(ir.cab_id_inicial);
    for (const { name, irs } of cabs) {
      if (!irs.length) throw new Error(`IR cab "${name}" has no IRs`);
      while (existing.has(id)) id++;
      const desc = this.align();
      const nb = Buffer.alloc(32); Buffer.from(String(name), 'latin1').copy(nb, 0, 0, 31);
      const tag = Buffer.alloc(32); tag.write('HD Cab:', 'latin1');
      this.append(Buffer.concat([u32s([id, 0, 0, 0]), tag, nb]));
      const cpos = this.align();
      const variants = [...Array.from({ length: 8 }, (_, i) => dms6(irRecipe(irs[i % irs.length], ir))), ...var89];
      const rel = [], parts = []; let len = 0;
      for (const v of variants) { rel.push(48 + len); parts.push(v); len += v.length; const r = len % 16; if (r) { parts.push(Buffer.alloc(16 - r)); len += 16 - r; } }
      this.append(Buffer.concat([Buffer.from('DCS6', 'latin1'), u32s([40 + len, ...rel]), ...parts]));
      news.push([id, 0, desc, cpos]); existing.add(id);
    }
    this.addToIndex(CAT_CABS, news);
    return news.map(e => e[0]);
  }

  /** Modelo de efecto nuevo: descripción clonada del donante (nombres/rangos que muestra el pedal) con id y
   *  nombre propios, y receta que apunta al modelo DSP del efecto. */
  addFx(mod, model) {
    const id = num(mod.id);
    if (this.ids().has(id)) throw new Error(`model id 0x${id.toString(16)} already exists`);
    const { p, e: don } = this.find(num(mod.donante)), size = don[3] - don[2];
    if (size < 0x40 || size > 0x400) throw new Error('unexpected donor description size');
    const desc = Buffer.from(this.d.subarray(don[2], don[2] + size));
    desc.writeUInt32LE(id, 0); desc.fill(0, 0x30, 0x50); Buffer.from(String(mod.nombre), 'latin1').copy(desc, 0x30, 0, 31);
    const dpos = this.align(); this.append(desc);
    const rpos = this.align(); this.append(dms6(fxRecipe(model, mod.controles)));
    this.addToIndex(p, [[id, 0, dpos, rpos]]);
    return id;
  }
  bytes() { const r = this.d.length % 4; return r ? Buffer.concat([this.d, Buffer.alloc(4 - r)]) : this.d; }
}
