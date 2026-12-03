// Instalador propio para la POD HD Desktop: escribe el firmware por USB usando el MODO ACTUALIZACIÓN que ya trae el
// firmware del pedal (el mismo que usa Line 6 Monkey a través de su driver). Reconstruido del código del pedal y
// verificado en emulación con firmware/pruebas/emular_instalacion.py (ver docs/firmware-propio.md, "Instalar").
//
// Mensajes (palabra0 = 0x40<<24 | servicio<<16 | nº de palabras que siguen; luego una etiqueta y el comando).
// 0x40 es la dirección del procesador ARM (0x41 iría al DSP): comprobado en la pedalera real con la identificación.
//   servicio 2, cmd 3  [0xFF010000, 0x57E6C6B6]   detener el motor de audio (StopHWEngine del driver de Line 6)
//   servicio 3, cmd 2                             pasar al modo actualización (el 1er mensaje en ese modo lo inicia)
//   servicio 3, cmd 5  [región, tipo, n, suma, fletcher, 4, 0]   preparar región (exige la otra copia ARM válida)
//   servicio 3, cmd 6                             borrar la región
//   servicio 3, cmd 7  [secuencia, suma, fletcher, k, k palabras]  datos (k <= 64), escritos en orden
//   servicio 3, cmd 9                             verificar la región entera y registrar su suma
// Sólo se escriben la copia ARM 1 (región 0) y la tabla de modelos L6TD (región 13): la copia 2 de respaldo, la tabla
// L6TH y los presets del usuario no se tocan. Si se corta a mitad de la copia 1, el pedal arranca la copia 2 y se
// puede reintentar; al terminar hay que apagar y encender el pedal (igual que con Monkey).
import { readPhf, readL6ia, sums, armSection, l6tdSection } from './contenedor.mjs';

export const TAG = 0x00000801;              // byte bajo = destino de la respuesta (el ordenador)
export const PACKET_WORDS = 64;             // como Monkey: 256 bytes por paquete
const msg = (service, words) => [((0x40 << 24) | (service << 16) | words.length) >>> 0, ...words.map(w => w >>> 0)];
/** Servicio 2, cmd 2 [0xFF000000]: identificación (sólo lectura); el pedal responde con su id 0x02620000. */
export const identify = () => msg(2, [0x00010002, 0xFF000000]);
export const stopEngine = () => msg(2, [0x00010003, 0xFF010000, 0x57E6C6B6]);
export const enterUpdate = () => msg(3, [TAG, 2]);

/** Regiones a escribir desde un .phf: [{ region, section, type, data }]. */
export function installRegions(phf) {
  const { secs } = readL6ia(readPhf(phf).image);
  const ia = armSection(secs), it = l6tdSection(secs);
  if (ia !== 0 || it !== 14 || secs.length !== 15) throw new Error('unexpected firmware layout (expected POD HD 2.62)');
  // tamaños de las regiones en la flash del pedal: copia 1 0x580000-0x5FEFFF, L6TD 0x600000-0x77FFFF
  if (secs[ia].data.length > 0x7F000) throw new Error('ARM program too large for its flash region');
  if (secs[it].data.length > 0x180000) throw new Error('model table (L6TD) too large for its flash region');
  return [{ region: 0, section: ia, type: secs[ia].type, data: secs[ia].data },
          { region: 13, section: it, type: secs[it].type, data: secs[it].data }];
}

/** Todos los mensajes, en orden. Cada uno: { words, kind, region?, seq? } (para probarlos en el emulador). */
export function installMessages(phf) {
  const out = [{ words: identify(), kind: 'identify' }, { words: stopEngine(), kind: 'stop', reply: false }, { words: enterUpdate(), kind: 'enter' }];
  for (const r of installRegions(phf)) {
    const n = r.data.length / 4, [s1, s2] = sums(r.data);
    out.push({ words: msg(3, [TAG, 5, r.region, r.type, n, s1, s2, 4, 0]), kind: 'begin', region: r.region });
    out.push({ words: msg(3, [TAG, 6]), kind: 'erase', region: r.region });
    for (let o = 0, seq = 0; o < n; o += PACKET_WORDS, seq++) {
      const chunk = r.data.subarray(4 * o, 4 * Math.min(n, o + PACKET_WORDS)), k = chunk.length / 4, [c1, c2] = sums(chunk);
      const ws = [TAG, 7, seq, c1, c2, k]; for (let i = 0; i < k; i++) ws.push(chunk.readUInt32LE(4 * i));
      out.push({ words: msg(3, ws), kind: 'data', region: r.region, seq });
    }
    out.push({ words: msg(3, [TAG, 9]), kind: 'verify', region: r.region });
  }
  return out;
}

export function toFrame(words) { const b = Buffer.alloc(4 * words.length); words.forEach((w, i) => b.writeUInt32LE(w >>> 0, 4 * i)); return b; }

/** Respuesta del pedal a un mensaje del servicio 3: { ok, status, words }. */
export function checkReply(kind, m) {
  const words = Array.from({ length: m.length >> 2 }, (_, i) => m.readUInt32LE(4 * i));
  if (kind === 'identify') return ((words[0] >> 16) & 0xFF) === 2 ? { ok: words.includes(0x02620000), status: words[2] | 0, words } : null;
  if (((words[0] >> 16) & 0xFF) !== 3) return null;               // no es para nosotros
  const status = words[2] | 0;
  if (kind === 'begin') return { ok: (words[0] & 0xFFFF) === 0xB, status, words };   // 11 palabras = aceptada; [-1] = rechazada
  return { ok: status === 0, status, words };
}

const TIMEOUT = { identify: 3000, enter: 30000, begin: 10000, erase: 120000, data: 10000, verify: 60000 };

/**
 * Instala 'phf' en el pedal. 'dev' = transporte abierto ({ send(frame), request(frame, pred, ms) }).
 * onProgress({ done, total, kind, region }). Lanza un error con el estado del pedal ante cualquier rechazo.
 */
export async function installFirmware(dev, phf, onProgress = () => {}) {
  const list = installMessages(phf), total = list.length;
  for (let i = 0; i < total; i++) {
    const m = list[i];
    if (m.reply === false) { await dev.send(toFrame(m.words)); await new Promise(r => setTimeout(r, 300)); continue; }
    let res = null;
    const reply = await dev.request(toFrame(m.words), f => (res = checkReply(m.kind, f)) !== null, TIMEOUT[m.kind] ?? 10000);
    if (!reply || !res?.ok) {
      const where = m.region != null ? ` (region ${m.region}${m.seq != null ? `, packet ${m.seq}` : ''})` : '';
      throw new Error(`the pedal rejected step "${m.kind}"${where}: status 0x${((res?.status ?? -1) >>> 0).toString(16)}. ` +
        'If it happened while writing region 0 the pedal will start from its backup copy: power-cycle it and retry.');
    }
    if (i % 32 === 0 || i === total - 1) onProgress({ done: i + 1, total, kind: m.kind, region: m.region });
  }
  return { messages: total };
}
