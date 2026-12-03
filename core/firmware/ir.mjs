// IR desde WAV: lectura (PCM 8/16/24/32 bits o float 32/64, 1er canal), cambio a 48 kHz con el mismo filtro
// que scipy.signal.resample_poly (FIR Kaiser β=5, media longitud 10·max(up,down)), recorte a N muestras con
// final suave (medio coseno en el último 20 %) y normalización a energía 1. Referencia: fwbuild.py.

export function readWav(buf) {
  const b = Buffer.from(buf);
  if (b.toString('latin1', 0, 4) !== 'RIFF' || b.toString('latin1', 8, 12) !== 'WAVE') throw new Error('not a WAV file');
  let fmt = null, data = null;
  for (let o = 12; o + 8 <= b.length;) {
    const id = b.toString('latin1', o, o + 4), len = b.readUInt32LE(o + 4);
    if (id === 'fmt ') fmt = b.subarray(o + 8, o + 8 + len);
    if (id === 'data') data = b.subarray(o + 8, Math.min(b.length, o + 8 + len));
    o += 8 + len + (len & 1);
  }
  if (!fmt || !data) throw new Error('WAV without fmt/data');
  let tag = fmt.readUInt16LE(0); const ch = fmt.readUInt16LE(2), rate = fmt.readUInt32LE(4), bits = fmt.readUInt16LE(14);
  if (tag === 0xFFFE && fmt.length >= 26) tag = fmt.readUInt16LE(24);
  const bps = bits / 8, frame = bps * ch, n = Math.floor(data.length / frame), x = new Float64Array(n);
  for (let i = 0; i < n; i++) {
    const o = i * frame;
    if (tag === 3) x[i] = bits === 64 ? data.readDoubleLE(o) : data.readFloatLE(o);
    else if (tag === 1) x[i] = bits === 8 ? (data[o] - 128) / 128 : bits === 16 ? data.readInt16LE(o) / 32767
      : bits === 24 ? data.readIntLE(o, 3) / 8388607 : data.readInt32LE(o) / 2147483647;
    else throw new Error(`unsupported WAV format ${tag}`);
  }
  return { rate, x };
}

function besselI0(x) { let s = 1, t = 1; for (let k = 1; k < 60; k++) { t *= (x / (2 * k)) ** 2; s += t; if (t < 1e-17 * s) break; } return s; }
const gcd = (a, b) => (b ? gcd(b, a % b) : a);

/** Primeras 'count' muestras de x remuestreado de 'from' a 48000 Hz (como resample_poly). */
export function resampleTo48k(x, from, count = Infinity) {
  if (from === 48000) return Float64Array.from(x.subarray(0, Math.min(x.length, count)));
  const g = gcd(48000, from), up = 48000 / g, down = from / g, max = Math.max(up, down);
  const half = 10 * max, taps = 2 * half + 1, fc = 1 / max, beta = 5, i0b = besselI0(beta);
  const h = new Float64Array(taps); let sum = 0;
  for (let n = 0; n < taps; n++) {
    const m = n - half, s = m === 0 ? 1 : Math.sin(Math.PI * fc * m) / (Math.PI * fc * m);
    const r = 2 * n / (taps - 1) - 1;
    h[n] = fc * s * besselI0(beta * Math.sqrt(Math.max(0, 1 - r * r))) / i0b; sum += h[n];
  }
  for (let n = 0; n < taps; n++) h[n] = h[n] / sum * up;
  const nOut = Math.ceil(x.length * up / down), prePad = down - (half % down), preRemove = Math.floor((half + prePad) / down);
  const hp = n => { const j = n - prePad; return j >= 0 && j < taps ? h[j] : 0; };
  const len = Math.min(nOut, count), y = new Float64Array(len);
  for (let m = 0; m < len; m++) {
    const t = (m + preRemove) * down; let acc = 0;
    // y[t'] = sum_n x[n] hp[t - n*up], con 0 <= t - n*up < prePad + taps
    const nHi = Math.min(x.length - 1, Math.floor(t / up)), nLo = Math.max(0, Math.ceil((t - (prePad + taps) + 1) / up));
    for (let n = nLo; n <= nHi; n++) acc += x[n] * hp(t - n * up);
    y[m] = acc;
  }
  return y;
}

/** Recorta a n muestras con final de medio coseno en el último 20 % y normaliza la energía a 1. */
export function prepareIr(x, n = 384) {
  const h = new Float64Array(n); h.set(x.subarray(0, Math.min(n, x.length)));
  const nf = Math.floor(n / 5);
  for (let k = 0; k < nf; k++) h[n - nf + k] *= 0.5 * (1 + Math.cos(nf > 1 ? Math.PI * k / (nf - 1) : 0));
  let e = 0; for (const v of h) e += v * v; e = Math.sqrt(e);
  return Float32Array.from(h, v => (e > 0 ? v / e : v));
}

export function irFromWav(buf, n = 384) { const { rate, x } = readWav(buf); return prepareIr(resampleTo48k(x, rate, n), n); }

// ---- variantes por micrófono -------------------------------------------------------------------------------
// Con UNA IR se generan las 8 que espera el pedal (una por micrófono): se le aplica el color medio de cada mic
// relativo al mic con que se grabó la IR ('origen'). Las curvas (dB por bandas de 1/3 de octava) se midieron en
// los cabs gratuitos del pedal: firmware/herramientas/curvas_mic.json (curvas_mic.py). Filtro de fase mínima
// de 256 coeficientes diseñado por cepstro (FFT de 4096). Referencia en Python: fwbuild.variantes_mic.
import { readFileSync } from 'node:fs';
export const MIC_CURVES = JSON.parse(readFileSync(new URL('../../firmware/herramientas/curvas_mic.json', import.meta.url), 'utf8'));
export const MICS = MIC_CURVES.mics;
const NFFT = 4096, TAPS = 256;

function fft(re, im, inverse = false) {         // radix 2, en el lugar
  const n = re.length;
  for (let i = 1, j = 0; i < n; i++) {
    let bit = n >> 1; for (; j & bit; bit >>= 1) j ^= bit; j ^= bit;
    if (i < j) { [re[i], re[j]] = [re[j], re[i]]; [im[i], im[j]] = [im[j], im[i]]; }
  }
  for (let len = 2; len <= n; len <<= 1) {
    const ang = (inverse ? 2 : -2) * Math.PI / len;
    for (let i = 0; i < n; i += len) for (let k = 0; k < len / 2; k++) {
      const wr = Math.cos(ang * k), wi = Math.sin(ang * k), a = i + k, b = a + len / 2;
      const tr = re[b] * wr - im[b] * wi, ti = re[b] * wi + im[b] * wr;
      re[b] = re[a] - tr; im[b] = im[a] - ti; re[a] += tr; im[a] += ti;
    }
  }
  if (inverse) for (let i = 0; i < n; i++) { re[i] /= n; im[i] /= n; }
}

/** Curva (dB) del mic 'to' relativa al mic 'from', interpolada en log-frecuencia sobre los bins de la FFT. */
function curveDb(to, from) {
  const hz = MIC_CURVES.hz, d = MIC_CURVES.db[to].map((v, i) => v - MIC_CURVES.db[from][i]), out = new Float64Array(NFFT / 2 + 1);
  for (let k = 0; k <= NFFT / 2; k++) {
    const f = k * 48000 / NFFT;
    if (f <= hz[0]) out[k] = d[0];
    else if (f >= hz[hz.length - 1]) out[k] = d[d.length - 1];
    else { let i = 0; while (hz[i + 1] < f) i++; const t = Math.log(f / hz[i]) / Math.log(hz[i + 1] / hz[i]); out[k] = d[i] + t * (d[i + 1] - d[i]); }
  }
  return out;
}

/** Filtro de fase mínima (TAPS coeficientes) con la respuesta en magnitud dada (dB por bin). */
export function minPhaseFir(db) {
  const re = new Float64Array(NFFT), im = new Float64Array(NFFT);
  for (let k = 0; k <= NFFT / 2; k++) { re[k] = db[k] * Math.LN10 / 20; if (k && k < NFFT / 2) re[NFFT - k] = re[k]; }
  fft(re, im, true);                                    // cepstro real
  for (let k = 1; k < NFFT / 2; k++) { re[k] *= 2; re[NFFT - k] = 0; } for (let k = 0; k < NFFT; k++) im[k] = 0;
  fft(re, im);                                          // log del espectro de fase mínima
  for (let k = 0; k < NFFT; k++) { const m = Math.exp(re[k]); [re[k], im[k]] = [m * Math.cos(im[k]), m * Math.sin(im[k])]; }
  fft(re, im, true);
  const g = new Float64Array(TAPS), fade = TAPS / 4;
  for (let k = 0; k < TAPS; k++) g[k] = re[k] * (k < TAPS - fade ? 1 : 0.5 * (1 + Math.cos(Math.PI * (k - (TAPS - fade)) / fade)));
  return g;
}

/** 8 IR (una por mic del pedal) a partir de una IR ya a 48 kHz grabada con el mic 'from' (índice en MICS). */
export function micVariants(x48, n = 384, from = 0) {
  const h = x48.subarray(0, Math.min(n, x48.length));
  return MICS.map((_, to) => {
    if (to === from) return prepareIr(h, n);
    const g = minPhaseFir(curveDb(to, from)), y = new Float64Array(n);
    for (let i = 0; i < n; i++) { let acc = 0; for (let j = Math.max(0, i - TAPS + 1); j <= i && j < h.length; j++) acc += h[j] * g[i - j]; y[i] = acc; }
    return prepareIr(y, n);
  });
}

export function micVariantsFromWav(buf, n = 384, from = 0) { const { rate, x } = readWav(buf); return micVariants(resampleTo48k(x, rate, n), n, from); }
