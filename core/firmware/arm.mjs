// Parche de la copia ARM 1 (enlazada en 0x80580000). Referencia y explicación: firmware/herramientas/parche_arm.py.
//  - comando USB 0x04 'paso al DSP' (el original es un manejador vacío)
//  - el arranque del DSP manda además nuestros bloques (código + plantillas) antes de FINAL_INIT
// El código Thumb ya ensamblado sale de firmware/herramientas/arm_thumb.json (misma fuente que el Python).
import { readFileSync } from 'node:fs';

const T = JSON.parse(readFileSync(new URL('../../firmware/herramientas/arm_thumb.json', import.meta.url), 'utf8'));
const BASE = 0x80580000, CALL_04 = 0x8058E03C, STUB_04 = 0x8058CAE0;
const BOOT_CALL = 0x80587C98, SEND_WORDS = 0x80587C00, LIT_LEN = 0x80587CB4;
const STREAM = 0x805A3448, LENGTH = 0xC21A, L6TH = 0x805FC000;
export const VERSION = T.version;

export function bl(from, to) {
  const off = (to - (from + 4)) >> 1;
  if (off < -(1 << 21) || off >= 1 << 21) throw new Error('branch out of range');
  const b = Buffer.alloc(4); b.writeUInt16LE(0xF000 | ((off >> 11) & 0x7FF)); b.writeUInt16LE(0xF800 | (off & 0x7FF), 2);
  return b;
}
function checksum(img, n) { let s = 0; for (let k = 0; k < n; k++) s = (s + img.readUInt32LE(0x10 + 4 * k)) >>> 0; return s; }
const at = (img, addr, n) => img.subarray(addr - BASE, addr - BASE + n);

/** Devuelve { arm: copia parcheada, org: dirección del código nuevo }. 'extra' = bloques de dsp.extraBlocks(). */
export function patchArm(img, extra = Buffer.alloc(0)) {
  img = Buffer.from(img);
  if (extra.length % 4) throw new Error('extra DSP blocks must be word-aligned');
  const size = img.readUInt32LE(8), end = 0x10 + size * 4;
  if (end !== img.length) throw new Error('ARM image: unexpected size');
  if (img.readUInt32LE(0xC) !== checksum(img, size)) throw new Error('ARM image: bad checksum');
  if (!at(img, CALL_04, 4).equals(bl(CALL_04, STUB_04)) || at(img, STUB_04, 2).readUInt16LE() !== 0x4770)
    throw new Error('this firmware version is not supported (USB command 0x04 handler differs)');
  if (!at(img, BOOT_CALL, 4).equals(bl(BOOT_CALL, SEND_WORDS)) || at(img, LIT_LEN, 4).readUInt32LE() !== LENGTH || at(img, LIT_LEN + 8, 4).readUInt32LE() !== STREAM)
    throw new Error('this firmware version is not supported (DSP boot differs)');
  const org = BASE + ((end + 3) & ~3);
  const code = Buffer.from(T.codigo, 'hex');
  const pExtra = org + code.length + 24;
  code.writeUInt32LE(pExtra >>> 0, T.off_lit_extra); code.writeUInt32LE(extra.length / 4, T.off_lit_extra + 4);
  const sig = Buffer.alloc(24); sig.write('L6IRPASO', 0, 'latin1');
  [T.version, (org + T.off_paso) | 1, (org + T.off_envio) | 1, extra.length / 4].forEach((w, k) => sig.writeUInt32LE(w >>> 0, 8 + 4 * k));
  const out = Buffer.concat([img, Buffer.alloc(org - BASE - end), code, sig, extra]);
  bl(CALL_04, org + T.off_paso).copy(out, CALL_04 - BASE);
  bl(BOOT_CALL, org + T.off_envio).copy(out, BOOT_CALL - BASE);
  const nsize = (out.length - 0x10) / 4;
  if (BASE + out.length > L6TH) throw new Error('custom firmware does not fit before the L6TH table');
  out.writeUInt32LE(nsize, 8); out.writeUInt32LE(checksum(out, nsize), 0xC);
  return { arm: out, org };
}

/** ¿La copia ARM ya es un firmware propio? Devuelve la versión del parche o 0. */
export function customVersion(img) {
  const i = img.indexOf('L6IRPASO', 0, 'latin1');
  return i < 0 ? 0 : img.readUInt32LE(i + 8);
}
