#!/usr/bin/env node
// Firmware propio de la POD HD Desktop desde la terminal (misma lógica que el editor). Ver docs/firmware-propio.md.
// Uso: node tools/build-firmware.mjs firm.phf salida.phf [--efecto conv_ir --efecto decimador] [--ir "Nombre:a.wav,b.wav"]
//      [--mic-origen N]: con UN solo WAV en --ir genera las 8 variantes de micrófono suponiendo que se grabó con el mic N
//      (0 = 57 On Axis, 1 = 57 Off Axis, 2 = 409, 3 = 421, 4 = 4038, 5 = 121, 6 = 67, 7 = 87). Por defecto 0.
import { readFileSync, writeFileSync } from 'node:fs';
import { buildFirmware } from '../core/firmware/construir.mjs';
import { irFromWav, micVariantsFromWav } from '../core/firmware/ir.mjs';
const a = process.argv.slice(2), effects = [], cabs = [];
const mi = a.indexOf('--mic-origen'), from = mi > 0 ? Number(a.splice(mi, 2)[1]) : 0;
if (a.length < 2) { console.error('uso: node tools/build-firmware.mjs firm.phf salida.phf [--efecto id]... [--ir "Nombre:a.wav,b.wav"]...'); process.exit(2); }
for (let i = 2; i < a.length; i += 2) {
  if (a[i] === '--efecto') effects.push(a[i + 1]);
  else if (a[i] === '--ir') { const [name, list] = [a[i + 1].slice(0, a[i + 1].indexOf(':')), a[i + 1].slice(a[i + 1].indexOf(':') + 1)]; const files = list.split(','); cabs.push({ name, irs: files.length === 1 ? micVariantsFromWav(readFileSync(files[0]), 384, from) : files.map(f => irFromWav(readFileSync(f))) }); }
  else { console.error('opción desconocida: ' + a[i]); process.exit(2); }
}
const r = buildFirmware(readFileSync(a[0]), { effects: effects.length ? effects : ['conv_ir'], cabs });
writeFileSync(a[1], r.data); console.log([...r.report, `escrito ${a[1]} (${r.data.length} bytes)`].join('\n'));
