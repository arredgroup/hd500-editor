#!/usr/bin/env node
// Instala un .phf en la POD HD Desktop por USB (mismo instalador que el editor). Cierra el editor antes.
// Uso: node tools/install-firmware.mjs firmware.phf --si      (sin --si sólo identifica el pedal, sin escribir nada)
import { readFileSync } from 'node:fs';
import { prepareDevice, openDevice, PID_DESKTOP } from '../core/transport.mjs';
import { installFirmware, installRegions, identify, toFrame, checkReply } from '../core/firmware/instalar.mjs';
const [file, flag] = process.argv.slice(2);
if (!file) { console.error('uso: node tools/install-firmware.mjs firmware.phf [--si]'); process.exit(2); }
const data = readFileSync(file);
const regions = installRegions(data);
console.log(`archivo: ${file}; regiones: ${regions.map(r => `${r.region} (${r.data.length} bytes)`).join(', ')}`);
await prepareDevice();
const dev = await openDevice();
try {
  if (dev.productId !== PID_DESKTOP) throw new Error(`no es una POD HD Desktop (pid ${dev.productId?.toString(16)})`);
  let res = null;
  await dev.request(toFrame(identify()), m => (res = checkReply('identify', m)) !== null, 3000);
  if (!res?.ok) throw new Error('el pedal no respondió a la identificación');
  console.log('identificación OK (0x02620000)');
  if (flag !== '--si') { console.log('sin --si: no se escribe nada'); process.exit(0); }
  const t0 = Date.now(); let last = '';
  await installFirmware(dev, data, p => {
    const s = `${p.kind} región ${p.region ?? '-'}: ${Math.round(100 * p.done / p.total)} %`;
    if (s !== last) { console.log(`${((Date.now() - t0) / 1000).toFixed(1)} s  ${s}`); last = s; }
  });
  console.log(`LISTO en ${((Date.now() - t0) / 1000).toFixed(1)} s. Apaga y enciende la pedalera.`);
} catch (e) { console.error('ERROR:', e.message); process.exitCode = 1; }
finally { await dev.close().catch(() => {}); }
