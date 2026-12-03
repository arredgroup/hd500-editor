// Paquetes de efectos (firmware/efectos/<id>/efecto.json + código .bin ya ensamblado por empaquetar.py).
import { readFileSync, readdirSync, existsSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createHash } from 'node:crypto';
import { templateAddress } from './dsp.mjs';
import { num, fxModels } from './l6td.mjs';

export const EFFECTS_DIR = fileURLToPath(new URL('../../firmware/efectos/', import.meta.url));

export function loadEffect(dir) {
  const man = JSON.parse(readFileSync(join(dir, 'efecto.json'), 'utf8'));
  if (!man.codigo) throw new Error(`${man.id ?? dir}: not packaged (run firmware/herramientas/empaquetar.py)`);
  const code = readFileSync(join(dir, man.codigo.archivo));
  if (createHash('sha256').update(code).digest('hex') !== man.codigo.sha256) throw new Error(`${man.id}: code does not match efecto.json`);
  const sym = Object.fromEntries(Object.entries(man.simbolos).map(([k, v]) => [k, num(v)]));
  const resolve = v => {
    if (typeof v === 'string' && v.startsWith('@')) { if (!(v.slice(1) in sym)) throw new Error(`${man.id}: unknown symbol ${v}`); return sym[v.slice(1)]; }
    return num(v);
  };
  const entries = man.plantillas.map(p => ({ addr: templateAddress(num(p.id)), words: p.entrada.map(resolve) }));
  const model = man.plantillas.find(p => p.tipo === 'modelo');
  return { id: man.id, man, org: num(man.codigo.org), code, entries, model: model ? num(model.id) : null };
}

/** Efectos disponibles (para la interfaz): id, nombre, tipo, descripción, instrucciones. */
export function listEffects(dir = EFFECTS_DIR) {
  if (!existsSync(dir)) return [];
  return readdirSync(dir, { withFileTypes: true }).filter(d => d.isDirectory() && existsSync(join(dir, d.name, 'efecto.json'))).map(d => {
    const m = JSON.parse(readFileSync(join(dir, d.name, 'efecto.json'), 'utf8'));
    return { id: m.id, name: m.nombre, type: m.tipo, description: m.descripcion, instructions: m.codigo?.instrucciones ?? null,
      org: m.codigo?.org ?? null, models: fxModels(m).map(x => ({ id: x.id, name: x.nombre, donor: x.donante })),
      model: fxModels(m)[0] ? { id: fxModels(m)[0].id, name: fxModels(m)[0].nombre } : null };
  });
}
