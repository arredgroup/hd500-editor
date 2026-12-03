// Construye un firmware propio para la POD HD Desktop a partir del .phf oficial (que aporta el usuario),
// paquetes de efectos e IR. Ver docs/firmware-propio.md. Referencia en Python: firmware/herramientas/fwbuild.py.
import { join } from 'node:path';
import { readPhf, writePhf, readL6ia, writeL6ia, armSection, l6tdSection } from './contenedor.mjs';
import { extraBlocks, verify, streamBody } from './dsp.mjs';
import { patchArm } from './arm.mjs';
import { L6TD, fxModels, num } from './l6td.mjs';
import { loadEffect, EFFECTS_DIR } from './efectos.mjs';
import { prepareIr } from './ir.mjs';

/**
 * @param {Buffer} phf  firmware oficial (.phf) sin modificar
 * @param {object} opts
 *   effects: ids (carpetas de firmware/efectos) o efectos ya cargados con loadEffect()
 *   cabs: [{ name, irs: [Float32Array|Array, ...hasta 8 (uno por micrófono)] }]  cabs NUEVOS (necesita 'conv_ir')
 *   replace: [{ id, name?, irs }]  reemplazar el sonido de cabs gratuitos existentes por IR (necesita 'conv_ir')
 * @returns {{ data: Buffer, report: string[], ids: object }}
 */
export function buildFirmware(phf, { effects = [], cabs = [], replace = [], effectsDir = EFFECTS_DIR } = {}) {
  const { orig, image } = readPhf(phf);
  const l6 = readL6ia(image), before = readL6ia(image);
  const fx = effects.map(e => (typeof e === 'string' ? loadEffect(join(effectsDir, e)) : e));
  if (new Set(fx.map(e => e.id)).size !== fx.length) throw new Error('an effect was selected twice');
  const report = [], ids = { cabs: [], replaced: [], effects: [] };

  const ia = armSection(l6.secs); if (ia < 0) throw new Error('firmware without ARM image');
  const arm0 = l6.secs[ia].data;
  const codes = fx.map(e => ({ org: e.org, code: e.code })), entries = fx.flatMap(e => e.entries);
  // dos paquetes no pueden compartir memoria de programa ni plantillas del motor
  for (let i = 0; i < fx.length; i++) for (let j = i + 1; j < fx.length; j++) {
    const a = fx[i], b = fx[j], na = a.code.length / 6, nb = b.code.length / 6;
    if (a.org < b.org + nb && b.org < a.org + na) throw new Error(`effects "${a.id}" and "${b.id}" use the same DSP program memory`);
    const ta = new Set(a.entries.map(t => t.addr));
    if (b.entries.some(t => ta.has(t.addr))) throw new Error(`effects "${a.id}" and "${b.id}" use the same engine template`);
  }
  const extra = extraBlocks(codes, entries), v = verify(arm0, extra, codes, entries);
  const { arm, org } = patchArm(arm0, extra);
  if (!streamBody(arm).equals(streamBody(arm0))) throw new Error('Line 6 DSP program must not change');
  l6.secs[ia].data = arm;
  report.push(`DSP boot: ${v.blocks} extra blocks (${v.bytes} bytes), ${v.instructions} custom instructions (${v.free} free), ${v.templates} templates — memory verified`);
  report.push(`ARM: new code at 0x${org.toString(16)} (USB command 0x04 and extra DSP blocks)`);

  const it = l6tdSection(l6.secs); if (it < 0) throw new Error('firmware without L6TD table');
  const td = new L6TD(l6.secs[it].data); let changed = false;
  for (const e of fx) {
    if (e.man.tipo === 'cab-ir' && (cabs.length || replace.length)) {
      const ir = e.man.ir, n = ir.coeficientes;
      const prep = irs => irs.slice(0, 8).map(h => (h.length === n && h instanceof Float32Array ? h : prepareIr(Float64Array.from(h), n)));
      if (new Set(replace.map(r => r.id)).size !== replace.length) throw new Error('a cab was replaced twice');
      for (const r of replace) {
        const before = td.listCabs().find(c => c.id === r.id)?.name;
        td.replaceCab(r.id, prep(r.irs), ir, r.name || null); ids.replaced.push({ id: r.id, name: r.name || before }); changed = true;
        report.push(`cab 0x${r.id.toString(16)} "${before}" replaced by IR${r.name ? ` ("${r.name}")` : ''}`);
      }
      if (cabs.length) {
        const got = td.addIrCabs(cabs.map(c => ({ name: c.name, irs: prep(c.irs), id: c.id })), ir); ids.cabs.push(...got.map((id, k) => ({ id, name: cabs[k].name }))); changed = true;
        report.push(`IR cabs: ${got.map((id, k) => `${cabs[k].name} (0x${id.toString(16)})`).join(', ')}`);
      }
    } else if (e.man.tipo === 'fx') {
      for (const m of fxModels(e.man)) {
        const id = td.addFx(m, e.model); ids.effects.push({ id, name: m.nombre, donor: num(m.donante), effect: e.id }); changed = true;
        report.push(`effect model: ${m.nombre} (0x${id.toString(16)})`);
      }
    }
  }
  if ((cabs.length || replace.length) && !fx.some(e => e.man.tipo === 'cab-ir')) throw new Error('IR cabs need the convolution effect (conv_ir)');
  if (changed) l6.secs[it].data = td.bytes();

  const img2 = writeL6ia(l6), data = writePhf(orig, img2);
  // verificación: se relee todo; sólo cambian la copia ARM 1 y L6TD (L6TH y lo demás quedan idénticos)
  const again = readL6ia(readPhf(data).image);
  if (!writeL6ia(again).equals(img2) || again.secs.length !== before.secs.length) throw new Error('verification of the new firmware failed');
  const touched = again.secs.map((s, i) => (s.data.equals(before.secs[i].data) ? -1 : i)).filter(i => i >= 0);
  if (touched.some(i => i !== ia && i !== it)) throw new Error('an unexpected firmware section changed');
  report.push(`${again.secs.length} sections, checksums and MD5 verified; changed sections: ${touched.join(', ')}`);
  return { data, report, ids };
}
