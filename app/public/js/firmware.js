// Custom firmware for the POD HD Desktop (experimental): build a new .phf from the official one with IR cabs and
// extra effects, and audition an IR live. Nothing here touches paid content. See docs/firmware-propio.md.
import { h, api, fail, toast, modal, download, bytesToB64, b64ToBytes } from './util.js';
import { tr } from './i18n.js';

const pick = (accept, multiple = false) => new Promise(res => {
  const inp = h('input', { type: 'file', accept, multiple, style: { display: 'none' } });
  inp.onchange = () => { res([...inp.files]); inp.remove(); };
  document.body.append(inp); inp.click();
});
const b64 = async f => bytesToB64(new Uint8Array(await f.arrayBuffer()));

export async function openFirmware() {
  let effects = [], mics = [];
  try { [effects, mics] = await Promise.all([api('firmware/effects'), api('firmware/mics')]); } catch (e) { fail(e); return; }
  const st = { phf: null, chosen: new Set(effects.map(e => e.id)), cabs: [] };
  const body = h('div', { class: 'firmware' });
  modal('Custom firmware (POD HD Desktop)', body);

  const paint = () => body.replaceChildren(
    h('p', { class: 'ios-footer' }, 'Experimental. Builds a new firmware file from the official one (you provide it) that adds your IR cabs and extra effects. Install it with the Line 6 updater. Paid models are not touched or unlocked. Keep the official file to go back.'),

    h('h3', { class: 'ios-header' }, '1. Official firmware'),
    h('div', { class: 'ios-group' }, h('div', { class: 'row' },
      h('label', {}, st.phf ? h('b', {}, st.phf.name) : h('span', { class: 'dim' }, 'No file chosen')),
      h('button', { class: 'tap-btn', type: 'button', onClick: async () => { const [f] = await pick('.phf'); if (f) { st.phf = f; paint(); } } }, 'Choose .phf…'))),

    h('h3', { class: 'ios-header' }, '2. Effects'),
    h('div', { class: 'ios-group' }, effects.map(e => h('div', { class: 'row' },
      h('label', {}, h('b', {}, e.name), h('small', { class: 'dim' }, ` ${e.description ?? ''} (${e.instructions ?? '?'} ${tr('DSP instructions')})`)),
      h('button', { class: 'switch', role: 'switch', 'aria-label': e.name, 'aria-checked': String(st.chosen.has(e.id)),
        onClick: () => { st.chosen.has(e.id) ? st.chosen.delete(e.id) : st.chosen.add(e.id); paint(); } })))),
    h('p', { class: 'ios-footer' }, 'All effects share 512 free DSP instructions. Each IR uses about 3% of the DSP.'),

    h('h3', { class: 'ios-header' }, '3. IR cabs'),
    h('div', { class: 'ios-group' },
      st.cabs.flatMap((c, i) => [h('div', { class: 'row' },
        h('input', { type: 'text', value: c.name, maxlength: 31, 'aria-label': 'Cab name', onChange: ev => { c.name = ev.target.value; } }),
        h('small', { class: 'dim' }, `${c.files.length} WAV`),
        h('button', { class: 'tap-btn', type: 'button', onClick: () => { st.cabs.splice(i, 1); paint(); } }, 'Remove')),
        // con un solo WAV: generar las 8 variantes de micrófono (color medio de cada mic del pedal)
        c.files.length === 1 ? h('div', { class: 'row' },
          h('label', {}, 'Mic variants', h('small', { class: 'dim' }, ' — one IR becomes 8, one per mic on the pedal')),
          h('button', { class: 'switch', role: 'switch', 'aria-label': 'Mic variants', 'aria-checked': String(c.variants), onClick: () => { c.variants = !c.variants; paint(); } })) : null,
        c.files.length === 1 && c.variants ? h('div', { class: 'row' },
          h('label', {}, 'Recorded with'),
          h('select', { 'aria-label': 'Recorded with', onChange: ev => { c.sourceMic = Number(ev.target.value); } },
            mics.map((m, k) => h('option', { value: k, selected: k === c.sourceMic }, m)))) : null,
      ].filter(Boolean)),
      h('div', { class: 'row' }, h('label', { class: 'dim' }, 'One cab = 1 to 8 WAV files, one per mic position on the pedal.'),
        h('button', { class: 'tap-btn', type: 'button', onClick: async () => {
          const files = (await pick('.wav', true)).slice(0, 8); if (!files.length) return;
          st.cabs.push({ name: files[0].name.replace(/\.wav$/i, '').slice(0, 31), files, variants: files.length === 1, sourceMic: 0 }); paint();
        } }, 'Add IR cab…'))),

    h('div', { class: 'ios-action' }, h('button', { type: 'button', disabled: !st.phf, onClick: build }, 'Build firmware')),

    h('h3', { class: 'ios-header' }, 'Audition an IR (live)'),
    h('p', { class: 'ios-footer' }, 'With the custom firmware installed and an IR cab selected on the pedal, replaces its IR until the preset is reloaded.'),
    h('div', { class: 'ios-group' }, ['A', 'B'].map(p => h('div', { class: 'row' }, h('label', {}, `${tr('Amp')} ${p}`),
      h('button', { class: 'tap-btn', type: 'button', onClick: async () => {
        const [f] = await pick('.wav'); if (!f) return;
        try { const r = await api('firmware/live-ir', { path: p, wav: await b64(f) }); toast(`${tr('IR sent')} (${r.frames} USB)`); } catch (e) { fail(e); }
      } }, 'Send WAV…')))),
  );

  async function build() {
    if (st.cabs.length && !st.chosen.has('conv_ir')) { toast('IR cabs need the convolution effect.'); return; }
    toast('Building…');
    try {
      const r = await api('firmware/build', {
        phf: await b64(st.phf), effects: [...st.chosen],
        cabs: await Promise.all(st.cabs.map(async c => ({ name: c.name, variants: c.variants, sourceMic: c.sourceMic, irs: await Promise.all(c.files.map(b64)) }))),
      });
      download(st.phf.name.replace(/\.phf$/i, '') + '-custom.phf', b64ToBytes(r.data));
      modal('Firmware ready', h('div', {}, h('p', {}, 'Saved. Install it with the Line 6 updater (Line 6 Monkey / Updater: "flash from file").'),
        h('pre', { class: 'fw-report' }, r.report.join('\n'))));
    } catch (e) { fail(e); }
  }
  paint();
}
