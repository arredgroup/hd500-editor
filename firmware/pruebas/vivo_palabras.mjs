// Ayuda para e2e.py: imprime (JSON) las palabras DSP que manda el editor para cargar una IR en vivo.
import { readFileSync } from 'node:fs';
import { irWords, passthroughFrames } from '../../core/firmware/vivo.mjs';
import { irFromWav } from '../../core/firmware/ir.mjs';
const [slot, wav] = [parseInt(process.argv[2], 16), process.argv[3]];
const words = irWords(slot, irFromWav(readFileSync(wav)));
// las tramas USB llevan [n, palabras...] tras la cabecera de 2 palabras: se reconstruye lo que reenvía el ARM
const relayed = passthroughFrames(words).flatMap(f => { const n = f.readUInt32LE(8); return Array.from({ length: n }, (_, i) => f.readUInt32LE(12 + 4 * i)); });
console.log(JSON.stringify({ frames: passthroughFrames(words).length, words: relayed }));
