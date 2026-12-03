// Biblioteca de cabs IR del usuario y sincronización con la pedalera (POD HD Desktop).
//
// Guarda en una carpeta local: el .phf OFICIAL del usuario (respaldo de todos los cabs originales: restaurar un
// cab = no reemplazarlo en la siguiente sincronización), los WAV importados y library.json con:
//   cabs: [{ key, mode: 'replace' | 'new', id, name, wavs: [archivo], variants, sourceMic }]
//   effects: ids de firmware/efectos a incluir;  installed: { hash, at } de lo último instalado en el pedal.
// Cada cab nuevo recibe un id fijo (0x01070017, …) que no se reutiliza: los presets que lo usan no cambian de cab.
import { readFileSync, writeFileSync, mkdirSync, existsSync, unlinkSync, renameSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { createHash, randomUUID } from 'node:crypto';
import { readPhf, readL6ia, l6tdSection, armSection } from './contenedor.mjs';
import { customVersion } from './arm.mjs';
import { L6TD, PAID_CABS, num } from './l6td.mjs';
import { buildFirmware } from './construir.mjs';
import { irFromWav, micVariantsFromWav, MICS } from './ir.mjs';
import { listEffects, loadEffect, EFFECTS_DIR } from './efectos.mjs';

const FIRST_NEW_ID = 0x01070017, MAX_NEW_ID = 0x0107FFFF;
export const MAX_FLASH_L6TD = 0x180000;
const sha = b => createHash('sha256').update(b).digest('hex');

export class IrLibrary {
  constructor(dir) {
    this.dir = dir; this.wavDir = join(dir, 'irs'); mkdirSync(this.wavDir, { recursive: true });
    this.file = join(dir, 'library.json');
    this.data = existsSync(this.file) ? JSON.parse(readFileSync(this.file, 'utf8')) : { cabs: [], effects: ['conv_ir'], installed: null, nextId: FIRST_NEW_ID };
    this.officialPath = join(dir, 'official.phf');
  }
  save() { const t = this.file + '.tmp'; writeFileSync(t, JSON.stringify(this.data, null, 1)); renameSync(t, this.file); }
  hasOfficial() { return existsSync(this.officialPath); }
  official() { if (!this.hasOfficial()) throw new Error('import your official firmware file (.phf) first'); return readFileSync(this.officialPath); }

  /** Guarda el .phf oficial (respaldo de los cabs originales). Rechaza un firmware ya modificado. */
  setOfficial(buf) {
    const { secs } = readL6ia(readPhf(buf).image);
    const ia = armSection(secs), it = l6tdSection(secs);
    if (ia < 0 || it < 0) throw new Error('not a POD HD firmware file');
    if (customVersion(secs[ia].data)) throw new Error('this file is already a custom firmware: import the official one from Line 6');
    writeFileSync(this.officialPath, buf); this.data.officialSha = sha(buf); this.save();
    return { cabs: this.baseCabs().length };
  }
  baseCabs() { const { secs } = readL6ia(readPhf(this.official()).image); return new L6TD(secs[l6tdSection(secs)].data).listCabs(); }

  /** Vista para la interfaz: cabs originales (con su estado) + cabs nuevos. */
  view() {
    const out = { official: this.hasOfficial(), mics: MICS, effects: this.data.effects, available: listEffects(),
      pending: this.pending(), installed: this.data.installed, cabs: [] };
    if (!out.official) return out;
    const lib = this.data.cabs;
    for (const c of this.baseCabs()) {
      const r = lib.find(x => x.mode === 'replace' && x.id === c.id);
      out.cabs.push({ id: c.id, original: c.name, name: r?.name || c.name, status: c.paid ? 'paid' : r ? 'replaced' : 'original',
        key: r?.key ?? null, irs: r?.wavs.length ?? 0, variants: r?.variants ?? false, sourceMic: r?.sourceMic ?? 0 });
    }
    for (const r of lib.filter(x => x.mode === 'new')) out.cabs.push({ id: r.id, original: null, name: r.name, status: 'new', key: r.key, irs: r.wavs.length, variants: r.variants, sourceMic: r.sourceMic });
    out.estimatedBytes = lib.reduce((s, c) => s + (c.variants || c.wavs.length > 1 ? 8 : 1) * 3100 + 1200, 0);
    return out;
  }

  /** Crear o cambiar un cab IR. mode 'replace' exige el id de un cab gratuito; 'new' asigna un id fijo. */
  setCab({ key, mode, id, name, wavs, variants = true, sourceMic = 0 }) {
    if (!['replace', 'new'].includes(mode)) throw new Error('mode must be replace or new');
    name = String(name ?? '').trim().slice(0, 31);
    let entry = key ? this.data.cabs.find(c => c.key === key) : null;
    if (key && !entry) throw new Error('unknown cab');
    if (mode === 'replace') {
      id = Number(id);
      const base = this.baseCabs().find(c => c.id === id);
      if (!base) throw new Error('cab not found in the official firmware');
      if (base.paid || PAID_CABS.has(id)) throw new Error('paid cabs cannot be replaced');
      const other = this.data.cabs.find(c => c.mode === 'replace' && c.id === id && c !== entry);
      if (other) entry = other;
    } else if (!name) throw new Error('a new IR cab needs a name');
    if (!(MICS[Number(sourceMic)])) throw new Error('invalid source mic');
    let files = entry?.wavs ?? [];
    if (wavs?.length) {
      if (wavs.length > 8) throw new Error('1 to 8 WAV files');
      const bufs = wavs.map(w => (Buffer.isBuffer(w) ? w : Buffer.from(String(w), 'base64')));
      bufs.forEach(b => irFromWav(b));                       // valida cada WAV antes de guardar nada
      files = bufs.map(b => { const f = `${sha(b).slice(0, 16)}.wav`; writeFileSync(join(this.wavDir, f), b); return f; });
    }
    if (!files.length) throw new Error('add at least one WAV');
    if (!entry) {
      entry = { key: randomUUID(), mode };
      if (mode === 'new') { if (this.data.nextId > MAX_NEW_ID) throw new Error('no ids left'); entry.id = this.data.nextId++; }
      this.data.cabs.push(entry);
    }
    Object.assign(entry, { mode, name, wavs: files, variants: !!variants, sourceMic: Number(sourceMic) });
    if (mode === 'replace') entry.id = id;
    this.save(); this.gc();
    return entry;
  }

  /** Quitar: un cab reemplazado vuelve al original de Line 6; uno nuevo desaparece (su id no se reutiliza). */
  remove(key) {
    const i = this.data.cabs.findIndex(c => c.key === key); if (i < 0) throw new Error('unknown cab');
    this.data.cabs.splice(i, 1); this.save(); this.gc();
  }
  gc() {
    const used = new Set(this.data.cabs.flatMap(c => c.wavs));
    for (const f of readdirSync(this.wavDir)) if (!used.has(f)) try { unlinkSync(join(this.wavDir, f)); } catch {}
  }
  setEffects(ids) {
    const known = new Set(listEffects().map(e => e.id));
    if (!Array.isArray(ids) || ids.some(i => !known.has(i))) throw new Error('unknown effect');
    const next = [...new Set(['conv_ir', ...ids])], fx = next.map(i => loadEffect(join(EFFECTS_DIR, i)));
    for (let i = 0; i < fx.length; i++) for (let j = i + 1; j < fx.length; j++) {
      const a = fx[i], b = fx[j], ta = new Set(a.entries.map(t => t.addr));
      if ((a.org < b.org + b.code.length / 6 && b.org < a.org + a.code.length / 6) || b.entries.some(t => ta.has(t.addr)))
        throw new Error(`"${a.man.nombre}" and "${b.man.nombre}" can't be in the same firmware (they share DSP memory)`);
    }
    this.data.effects = next; this.save();
  }

  /** IR (8, una por micrófono) de un cab de la biblioteca. */
  irsOf(c) {
    const bufs = c.wavs.map(f => readFileSync(join(this.wavDir, f)));
    if (bufs.length === 1 && c.variants) return micVariantsFromWav(bufs[0], 384, c.sourceMic);
    return bufs.map(b => irFromWav(b));
  }
  /** Huella de lo que habría que instalar: si cambia, hay cambios pendientes. */
  hash() {
    const h = createHash('sha256').update(String(this.data.officialSha)).update(JSON.stringify(this.data.effects));
    for (const c of [...this.data.cabs].sort((a, b) => a.key.localeCompare(b.key))) h.update(JSON.stringify([c.mode, c.id, c.name, c.wavs, c.variants, c.sourceMic]));
    return h.digest('hex');
  }
  pending() { return this.hasOfficial() && (this.data.installed?.hash !== this.hash()); }

  /** Firmware con toda la biblioteca, desde el .phf oficial guardado. */
  build() {
    const lib = this.data.cabs;
    const replace = lib.filter(c => c.mode === 'replace').map(c => ({ id: c.id, name: c.name || null, irs: this.irsOf(c) }));
    const cabs = lib.filter(c => c.mode === 'new').map(c => ({ id: c.id, name: c.name, irs: this.irsOf(c) }));
    const r = buildFirmware(this.official(), { effects: this.data.effects, replace, cabs });
    const { secs } = readL6ia(readPhf(r.data).image);
    const size = secs[l6tdSection(secs)].data.length;
    if (size > MAX_FLASH_L6TD) throw new Error(`too many IRs: the model table would need ${size} bytes (max ${MAX_FLASH_L6TD})`);
    return { ...r, hash: this.hash(), l6tdBytes: size };
  }
  markInstalled(hash) { this.data.installed = { hash, at: new Date().toISOString() }; this.save(); }

  /** Modelos que el editor debe mostrar: nombres de los reemplazados y cabs nuevos. */
  catalogOverlay() {
    return this.data.cabs.map(c => ({ id: c.id, name: c.name, mode: c.mode }));
  }
  /** Efectos nuevos que el editor debe mostrar (los modelos de los paquetes elegidos). */
  fxOverlay() {
    const sel = new Set(this.data.effects);
    return listEffects().filter(e => sel.has(e.id)).flatMap(e => e.models.map(m => ({ id: num(m.id), name: m.name, donor: num(m.donor), description: e.description })));
  }
}

