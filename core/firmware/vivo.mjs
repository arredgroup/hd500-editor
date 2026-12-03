// Carga en vivo (sin reflashear) de una IR en el cab IR que está sonando, con el comando USB 0x04 del
// firmware propio. El ARM reenvía las palabras al DSP tal cual; cada mensaje DSP es de tipo 4 (control) con UN
// par 'parámetro de sub-bloque' = [0x20SS0400|k, coeficiente] (SS = posición del cab en la cadena del DSP).
// El cambio dura hasta que se recarga el preset (el ARM vuelve a mandar la receta guardada en L6TD).
import { frame } from '../protocol.mjs';

export const CMD_PASSTHROUGH = 0x04;
export const MAX_WORDS = 1100;                 // límite del manejador en el ARM
export const CAB_SLOT = { A: 0x21, B: 0x7B };   // posiciones del cab del amplificador A / B
const f32 = x => { const b = Buffer.alloc(4); b.writeFloatLE(x); return b.readUInt32LE(); };

/** Palabras para el DSP que cambian los coeficientes de la IR en la posición 'slot'. */
export function irWords(slot, h, key = 0x20000400) {
  const out = [];
  for (let k = 0; k < h.length; k++) out.push(0x41040002, (key | (slot << 16) | k) >>> 0, f32(h[k]));
  return out;
}

/** Tramas USB (comando 0x04, carga [n, palabras...]) partidas sin cortar mensajes. */
export function passthroughFrames(words, msgLen = 3) {
  const per = Math.floor(MAX_WORDS / msgLen) * msgLen, out = [];
  for (let o = 0; o < words.length; o += per) { const w = words.slice(o, o + per); out.push(frame(CMD_PASSTHROUGH, [w.length, ...w])); }
  return out;
}
