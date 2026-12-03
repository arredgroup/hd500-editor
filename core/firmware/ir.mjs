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
