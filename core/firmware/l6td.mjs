// Tabla de modelos L6TD (sección 'DT6L' del firmware): índice por categoría, descripción de cada modelo
// (nombre y controles que muestra el pedal) y su receta para el DSP ('DMS6' simple o 'DCS6' compuesto).
// Sólo se AÑADEN modelos; los existentes (y los de pago) no se tocan. Referencia: fwbuild.py (clase L6TD).
const CAT_CABS = 0x30;
// Cabs de los paquetes de pago: nunca se reemplazan ni se tocan.
export const PAID_CABS = new Set([0x1070013, 0x1070014, 0x1070015, 0x1070016]);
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
export function fxRecipe(model, controls, fixed = {}) {
  const w = [0x10000000, model];
  // parámetros fijos del modelo: clave 0x20000000|(sub<<10|param) = valor (formato de las recetas de Line 6)
  for (const [k, v] of Object.entries(fixed)) {
    const [sub, param] = String(k).includes(':') ? String(k).split(':').map(Number) : [1, Number(k)];
    if (!(param >= 0 && param < 1024 && sub >= 0 && sub < 16)) throw new Error(`bad fixed parameter "${k}"`);
    w.push((0x20000000 | (sub << 10) | param) >>> 0, f32(Number(v)));
  }
  for (const c of controls) {
    const sp = ((c.subbloque ?? 1) << 10) | c.param;
    if (c.puntos.length !== 9) throw new Error('each control curve needs 9 points');
    w.push((0x40000000 | sp) >>> 0, c.control << 16);
    c.puntos.forEach((v, k) => w.push(((0x50000000 + (k << 22)) | sp) >>> 0, f32(v)));
  }
  return w;
}

/** Modelos L6TD de un paquete de efecto: "modelos_l6td" (varios modelos sobre el mismo motor) o "modelo_l6td". */
export function fxModels(man) { return man.modelos_l6td ?? (man.modelo_l6td ? [man.modelo_l6td] : []); }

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

  /** Cabs de la tabla: [{ id, name, paid }]. */
  listCabs() {
    return this.index(CAT_CABS).map(([id, , desc]) => ({ id, name: this.d.toString('latin1', desc + 0x30, desc + 0x50).replace(/\0.*$/s, ''), paid: PAID_CABS.has(id) }));
  }

  /** Receta compuesta DCS6: 8 variantes de micrófono (las iguales se guardan una vez) + variantes 8/9 dadas. */
  irComposite(irs, ir, var89) {
    const recipes = [], uniq = [];
    for (let i = 0; i < 8; i++) {
      const h = irs[i % irs.length];
      let k = uniq.indexOf(h); if (k < 0) { uniq.push(h); recipes.push(dms6(irRecipe(h, ir))); k = uniq.length - 1; }
      recipes[`m${i}`] = k;
    }
    const blobs = [...recipes, ...var89], rel = [], parts = []; let len = 0;
    for (const v of blobs) { rel.push(48 + len); parts.push(v); len += v.length; const r = len % 16; if (r) { parts.push(Buffer.alloc(16 - r)); len += 16 - r; } }
    const offs = [...Array.from({ length: 8 }, (_, i) => rel[recipes[`m${i}`]]), rel[recipes.length], rel[recipes.length + 1]];
    return Buffer.concat([Buffer.from('DCS6', 'latin1'), u32s([40 + len, ...offs]), ...parts]);
  }
  variants89(comp) {
    const offs = Array.from({ length: 10 }, (_, k) => this.W(comp + 8 + 4 * k));
    return [8, 9].map(i => Buffer.from(this.d.subarray(comp + offs[i], comp + offs[i] + 8 + this.W(comp + offs[i] + 4))));
  }

  /** Reemplaza el sonido de un cab GRATUITO por IR (sus 8 micrófonos); opcionalmente le cambia el nombre.
   *  La receta original queda en la tabla (sin usar): restaurar = volver a construir sin reemplazarlo. */
  replaceCab(id, irs, ir, name = null) {
    if (PAID_CABS.has(id)) throw new Error('paid cabs cannot be replaced');
    const idx = this.index(CAT_CABS), i = idx.findIndex(e => e[0] === id);
    if (i < 0) throw new Error(`cab 0x${id.toString(16)} not found`);
    const [, , desc, comp] = idx[i];
    if (this.d.toString('latin1', comp, comp + 4) !== 'DCS6') throw new Error('unexpected cab recipe');
    const pos = this.align(); this.append(this.irComposite(irs, ir, this.variants89(comp)));
    this.d.writeUInt32LE(pos, this.W(CAT_CABS + 4) + 16 * i + 12);
    if (name) { this.d.fill(0, desc + 0x30, desc + 0x50); Buffer.from(String(name), 'latin1').copy(this.d, desc + 0x30, 0, 31); }
    return id;
  }

  /** cabs nuevos: [{name, irs: [Float32Array x hasta 8], id?}] -> ids nuevos (id fijo si se da). Las variantes 8/9 se copian del cab donante. */
  addIrCabs(cabs, ir) {
    const { e: don } = this.find(num(ir.cab_donante)), var89 = this.variants89(don[3]);
    const existing = this.ids(), news = [];
    let id = num(ir.cab_id_inicial);
    for (const { name, irs, id: fixed } of cabs) {
      if (!irs.length) throw new Error(`IR cab "${name}" has no IRs`);
      if (fixed != null) {                     // id fijo (biblioteca): los presets que lo usan siguen apuntando a él
        if (existing.has(fixed) || (fixed & 0xFFFF0000) !== 0x01070000) throw new Error(`IR cab id 0x${fixed.toString(16)} not available`);
        id = fixed;
      } else while (existing.has(id)) id++;
      const desc = this.align();
      const nb = Buffer.alloc(32); Buffer.from(String(name), 'latin1').copy(nb, 0, 0, 31);
      const tag = Buffer.alloc(32); tag.write('HD Cab:', 'latin1');
      this.append(Buffer.concat([u32s([id, 0, 0, 0]), tag, nb]));
      const cpos = this.align(); this.append(this.irComposite(irs, ir, var89));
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
    const rpos = this.align(); this.append(dms6(fxRecipe(model, mod.controles, mod.fijos || {})));
    this.addToIndex(p, [[id, 0, dpos, rpos]]);
    return id;
  }
  bytes() { const r = this.d.length % 4; return r ? Buffer.concat([this.d, Buffer.alloc(4 - r)]) : this.d; }
}
