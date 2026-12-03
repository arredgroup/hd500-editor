// Firmware propio (POD HD Desktop). Las pruebas que no necesitan datos de Line 6 corren siempre; las que
// construyen un firmware necesitan el .phf oficial del usuario: HD_PHF=/ruta/firm.phf npm test
// (opcional HD_PHF_PY=1 para comparar byte a byte con la referencia en Python).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, existsSync, mkdtempSync, writeFileSync } from 'node:fs';
import { execFileSync } from 'node:child_process';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { sums, swap32 } from '../core/firmware/contenedor.mjs';
import { templateAddress, extraBlocks, readBlocks } from '../core/firmware/dsp.mjs';
import { bl } from '../core/firmware/arm.mjs';
import { fxRecipe, irRecipe } from '../core/firmware/l6td.mjs';
import { readWav, resampleTo48k, prepareIr, micVariants, MICS, minPhaseFir } from '../core/firmware/ir.mjs';
import { irWords, passthroughFrames, MAX_WORDS } from '../core/firmware/vivo.mjs';
import { listEffects, loadEffect, EFFECTS_DIR } from '../core/firmware/efectos.mjs';
import { buildFirmware } from '../core/firmware/construir.mjs';
import { readPhf, readL6ia } from '../core/firmware/contenedor.mjs';
import { IrLibrary } from '../core/firmware/biblioteca.mjs';
import { L6TD, PAID_CABS } from '../core/firmware/l6td.mjs';
import { installMessages, checkReply, stopEngine, enterUpdate, toFrame } from '../core/firmware/instalar.mjs';

const u32 = ws => { const b = Buffer.alloc(4 * ws.length); ws.forEach((w, i) => b.writeUInt32LE(w >>> 0, 4 * i)); return b; };

test('section checksums: word sum and Fletcher-style sum of running sums', () => {
  assert.deepEqual(sums(u32([1, 2, 3])), [6, 1 + 3 + 6]);
  assert.deepEqual(sums(u32([0xFFFFFFFF, 2])), [1, (0xFFFFFFFF + 1) >>> 0]);
  assert.deepEqual([...swap32(Buffer.from([1, 2, 3, 4, 5]))], [4, 3, 2, 1, 5]);
});

test('DSP template addresses follow the model engine tables', () => {
  assert.equal(templateAddress(0x802), 0x5F7E76 + 0x802 * 6);
  assert.equal(templateAddress(0x106), 0x5FA22E + 0x106 * 6);
  assert.equal(templateAddress(0x2), 0x5FA4C2 + 12);
});

test('Thumb BL encoding matches the original firmware call', () => {
  assert.equal(bl(0x80587C98, 0x80587C00).toString('hex'), 'fff7b2ff');
});

test('effect packages load, symbols resolve, and the default set fits in the free DSP RAM', () => {
  const list = listEffects(); assert.ok(['conv_ir', 'decimador', 'overdrive', 'cielo'].every(id => list.some(e => e.id === id)));
  const all = list.map(e => loadEffect(join(EFFECTS_DIR, e.id)));
  for (const e of all) for (const { words } of e.entries) assert.ok(words.every(Number.isInteger));
  // conjunto por defecto: convolución de IR + overdrives (los ejemplos decimador/ganancia comparten memoria con ellos)
  const fx = all.filter(e => ['conv_ir', 'overdrive', 'cielo'].includes(e.id));
  const bl = readBlocks(extraBlocks(fx.map(e => ({ org: e.org, code: e.code })), fx.flatMap(e => e.entries)));
  assert.equal(bl.filter(b => b.t === 5).length, fx.length);
  assert.deepEqual(listEffects().find(e => e.id === 'overdrive').models.map(m => m.name), ['Centavo', 'Obsesivo']);
  assert.throws(() => extraBlocks([{ org: 0x93F80, code: Buffer.alloc(6 * 200) }], []), /outside/);
  assert.throws(() => extraBlocks([{ org: 0x93E00, code: Buffer.alloc(60) }, { org: 0x93E05, code: Buffer.alloc(60) }], []), /overlaps/);
});

test('recipes: IR coefficients and control curves', () => {
  const r = irRecipe([0.5, -1], { modelo_dsp: '0x802', clave_coef: '0x20000400', coeficientes: 2 });
  assert.deepEqual(r, [0x10000000, 0x802, 0x20000400, 0x3F000000, 0x20000401, 0xBF800000]);
  const f = fxRecipe(0x806, [{ control: 5, param: 2, puntos: [0, 0, 0, 0, 0, 0, 0, 0, 1] }]);
  assert.equal(f[2], 0x40000402); assert.equal(f[3], 5 << 16);
  assert.equal(f[4], 0x50000402); assert.equal(f[20], 0x52000402); assert.equal(f[21], 0x3F800000);
  // parámetros fijos: 0x20000000|(sub<<10|param) = valor, antes de las curvas (como en las recetas de Line 6)
  const g = fxRecipe(0x811, [{ control: 1, param: 2, puntos: Array(9).fill(1) }], { 3: 0.25, '2:7': 1 });
  assert.deepEqual(g.slice(0, 6), [0x10000000, 0x811, 0x20000403, 0x3E800000, 0x20000807, 0x3F800000]);
  assert.equal(g[6], 0x40000402);
  assert.throws(() => fxRecipe(0x811, [], { 2000: 1 }), /bad fixed/);
});

function wav16(rate, samples) {
  const d = Buffer.alloc(2 * samples.length); samples.forEach((v, i) => d.writeInt16LE(Math.round(v * 32767), 2 * i));
  const h = Buffer.alloc(44); h.write('RIFF'); h.writeUInt32LE(36 + d.length, 4); h.write('WAVEfmt ', 8); h.writeUInt32LE(16, 16);
  h.writeUInt16LE(1, 20); h.writeUInt16LE(1, 22); h.writeUInt32LE(rate, 24); h.writeUInt32LE(rate * 2, 28); h.writeUInt16LE(2, 32); h.writeUInt16LE(16, 34);
  h.write('data', 36); h.writeUInt32LE(d.length, 40); return Buffer.concat([h, d]);
}

test('IR import: WAV reading, resampling to 48 kHz, fade and unit energy', () => {
  const { rate, x } = readWav(wav16(44100, [0.5, -0.25, 0, 0.125]));
  assert.equal(rate, 44100); assert.ok(Math.abs(x[0] - 16384 / 32767) < 1e-9);
  // un impulso a 24 kHz queda en el instante 0 al pasar a 48 kHz (filtro de fase lineal compensado)
  const imp = new Float64Array(64); imp[0] = 1;
  const y = resampleTo48k(imp, 24000, 16); assert.ok(Math.abs(y[0] - 1) < 0.01 && Math.abs(y[2]) < 0.01);
  const h = prepareIr(Float64Array.from({ length: 500 }, () => 1), 384);
  assert.equal(h.length, 384); assert.ok(Math.abs(h.reduce((s, v) => s + v * v, 0) - 1) < 1e-5); assert.ok(Math.abs(h[383]) < 1e-9);
});

test('live IR: one control pair per DSP message, USB frames never split a message', () => {
  const w = irWords(0x21, new Float32Array(384).fill(0.25));
  assert.equal(w.length, 3 * 384); assert.deepEqual(w.slice(0, 3), [0x41040002, 0x20210400, 0x3E800000]);
  const frames = passthroughFrames(w); assert.equal(frames.length, 2);
  let total = 0;
  for (const f of frames) { const n = f.readUInt32LE(8); assert.ok(n <= MAX_WORDS && n % 3 === 0); assert.equal(f[7], 0x04); total += n; }
  assert.equal(total, w.length);
});

test('mic variants: 8 IRs from one, source mic kept as is, others recoloured by the mic curves', () => {
  assert.equal(MICS.length, 8); assert.equal(MICS[0], '57 On Axis');
  const x = Float64Array.from({ length: 600 }, (_, k) => Math.exp(-k / 50) * Math.sin(k * 1.7));
  const v = micVariants(x, 384, 0);
  assert.equal(v.length, 8);
  assert.deepEqual([...v[0]], [...prepareIr(x, 384)]);
  for (const h of v) assert.ok(Math.abs(h.reduce((s, y) => s + y * y, 0) - 1) < 1e-4);
  assert.ok(v.slice(1).every(h => h.some((y, k) => Math.abs(y - v[0][k]) > 1e-3)));
  // un filtro plano (0 dB) es un impulso
  const g = minPhaseFir(new Float64Array(2049)); assert.ok(Math.abs(g[0] - 1) < 1e-9 && Math.abs(g[5]) < 1e-9);
  // cambiar el mic de origen: esa posición queda igual a la IR original
  assert.deepEqual([...micVariants(x, 384, 4)[4]], [...prepareIr(x, 384)]);
});

test('installer: message framing and reply checks', () => {
  assert.deepEqual(stopEngine(), [0x40020003, 0x00010003, 0xFF010000, 0x57E6C6B6]);
  assert.deepEqual(enterUpdate(), [0x40030002, 0x801, 2]);
  const ok = toFrame([0x01030002, 0x840, 0]), bad = toFrame([0x01030003, 0x840, 0xfffffffd, 0]);
  assert.equal(checkReply('data', ok).ok, true); assert.equal(checkReply('data', bad).ok, false);
  assert.equal(checkReply('begin', toFrame([0x0103000b, 0x840, 0x20, 4, 1, 0x2710, 2, 0x1388, 3, 0x1388, 4, 1])).ok, true);
  assert.equal(checkReply('begin', toFrame([0x01030002, 0x840, 0xffffffff])).ok, false);
  assert.equal(checkReply('data', toFrame([0x400a0002, 0x01000801, 0])), null);       // mensaje de otro servicio
});

const PHF = process.env.HD_PHF;
test('installer: messages for a firmware file', { skip: !PHF || !existsSync(PHF) ? 'set HD_PHF to your official firm.phf' : false }, () => {
  const msgs = installMessages(readFileSync(PHF));
  const { secs } = readL6ia(readPhf(readFileSync(PHF)).image);
  for (const m of msgs) assert.equal(m.words[0] & 0xFFFF, m.words.length - 1);
  for (const [region, sec] of [[0, 0], [13, 14]]) {
    const data = msgs.filter(m => m.kind === 'data' && m.region === region);
    assert.deepEqual(data.map(m => m.seq), data.map((_, i) => i));
    const words = data.flatMap(m => m.words.slice(7));
    assert.ok(toFrame(words).equals(secs[sec].data));
    const begin = msgs.find(m => m.kind === 'begin' && m.region === region).words;
    assert.equal(begin[5], secs[sec].data.length / 4); assert.equal(begin[6], secs[sec].h[4]); assert.equal(begin[7], secs[sec].h[5]);
  }
  assert.deepEqual(msgs.slice(0, 3).map(m => m.kind), ['identify', 'stop', 'enter']);
});

test('build a custom firmware from the official .phf', { skip: !PHF || !existsSync(PHF) ? 'set HD_PHF to your official firm.phf' : false }, () => {
  const official = readFileSync(PHF);
  const ir = Float32Array.from({ length: 384 }, (_, k) => Math.exp(-k / 40) * (k % 2 ? -1 : 1));
  const r = buildFirmware(official, { effects: ['conv_ir', 'decimador'], cabs: [{ name: 'Test IR', irs: [ir] }] });
  assert.equal(r.ids.cabs.length, 1); assert.equal(r.ids.effects.length, 1);
  const a = readL6ia(readPhf(official).image), b = readL6ia(readPhf(r.data).image);
  const changed = b.secs.map((s, i) => !s.data.equals(a.secs[i].data));
  assert.deepEqual(changed.map((c, i) => (c ? i : -1)).filter(i => i >= 0).length, 2);
  // L6TH (tabla de modelos de pago) y todo lo demás intacto
  b.secs.forEach((s, i) => { if (s.type === 6 && s.h[3] === 0x77) assert.ok(s.data.equals(a.secs[i].data)); });
  assert.throws(() => buildFirmware(r.data, { effects: ['conv_ir'] }), /not supported/);   // no se parchea dos veces
  // un paquete con varios modelos (Centavo y Obsesivo sobre el mismo motor) y paquetes que comparten memoria
  const od = buildFirmware(official, { effects: ['conv_ir', 'overdrive', 'cielo'] });
  assert.deepEqual(od.ids.effects.map(e => [e.id, e.name, e.donor]),
    [[0x020500F0, 'Centavo', 0x0205000E], [0x020500F1, 'Obsesivo', 0x0205000E], [0x020400F0, 'Cielo', 0x02040021]]);
  assert.ok(od.report.some(l => /\b(\d+) custom instructions \((\d+) free\)/.test(l) && +RegExp.$1 + +RegExp.$2 === 512));
  const td = new L6TD(readL6ia(readPhf(od.data).image).secs.find(x => x.data.readUInt32LE(0) === 0x4C365444).data);
  assert.ok(td.ids().has(0x020500F0) && td.ids().has(0x020500F1));
  assert.throws(() => buildFirmware(official, { effects: ['overdrive', 'decimador'] }), /same DSP program memory/);
  if (process.env.HD_PHF_PY) {
    const dir = mkdtempSync(join(tmpdir(), 'fw-')), wav = join(dir, 'ir.wav');
    writeFileSync(wav, wav16(48000, [...ir].map(v => v / 2)));
    const js = buildFirmware(official, { effects: ['conv_ir', 'decimador'], cabs: [{ name: 'Test IR', irs: [readFileSync(wav)].map(() => prepareIr(readWav(readFileSync(wav)).x)) }] });
    execFileSync('python3', ['firmware/herramientas/fwbuild.py', PHF, join(dir, 'py.phf'), '--efecto', 'firmware/efectos/conv_ir', '--efecto', 'firmware/efectos/decimador', '--ir', `Test IR:${wav}`]);
    assert.ok(readPhf(js.data).image.equals(readPhf(readFileSync(join(dir, 'py.phf'))).image), 'JS and Python builds differ');
  }
});

test('IR library: replace free cabs, add new ones with fixed ids, restore, pending state', { skip: !PHF || !existsSync(PHF) ? 'set HD_PHF to your official firm.phf' : false }, () => {
  const lib = new IrLibrary(mkdtempSync(join(tmpdir(), 'irlib-')));
  lib.setOfficial(readFileSync(PHF));
  const wav = wav16(48000, Array.from({ length: 500 }, (_, k) => Math.exp(-k / 30) * Math.sin(k)));
  const free = lib.view().cabs.find(c => c.status === 'original');
  assert.throws(() => lib.setCab({ mode: 'replace', id: [...PAID_CABS][0], wavs: [wav] }), /paid/);
  const r = lib.setCab({ mode: 'replace', id: free.id, name: 'Mine', wavs: [wav] });
  const n1 = lib.setCab({ mode: 'new', name: 'New 1', wavs: [wav], variants: false });
  assert.equal(n1.id, 0x01070017);
  assert.equal(lib.pending(), true);
  const built = lib.build();
  const td = new L6TD(readL6ia(readPhf(built.data).image).secs[14].data);
  const cabs = td.listCabs();
  assert.equal(cabs.find(c => c.id === free.id).name, 'Mine');
  assert.ok(cabs.some(c => c.id === 0x01070017));
  lib.markInstalled(built.hash); assert.equal(lib.pending(), false);
  lib.remove(n1.key); assert.equal(lib.pending(), true);
  assert.equal(lib.setCab({ mode: 'new', name: 'New 2', wavs: [wav] }).id, 0x01070018);   // los ids no se reutilizan
  lib.remove(r.key); assert.equal(lib.view().cabs.find(c => c.id === free.id).status, 'original');
});

test('editor catalog: custom firmware effects appear as pedals with the donor knobs, and can be removed', async () => {
  const { catalog, applyFirmwareFx } = await import('../core/preset.mjs');
  const n = catalog.pedals.length, screamer = catalog.pedals.find(p => p.type === 0x0205000E);
  applyFirmwareFx([{ id: 0x020500F0, name: 'Centavo', donor: 0x0205000E }, { id: 0x020500F1, name: 'Obsesivo', donor: 0x0205000E }], 'pending');
  const c = catalog.pedals.find(p => p.type === 0x020500F0);
  assert.equal(c.name, 'Centavo'); assert.equal(c.group, screamer.group); assert.equal(c.params, screamer.params); assert.equal(c.fw, 'pending');
  assert.equal(catalog.pedals.length, n + 2);
  applyFirmwareFx([{ id: 0x0205000E, name: 'dup', donor: 0x0205000E }]);          // nunca pisa un modelo de Line 6
  assert.equal(catalog.pedals.length, n); assert.equal(screamer.name, 'Screamer');
});
