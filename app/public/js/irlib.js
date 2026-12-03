// IR cab library (POD HD Desktop custom firmware): replace free cabs with your IRs, add new IR cabs, audition them
// live and sync the pedal in one step. The official firmware file is kept as the backup of every original cab.
import { h, api, fail, toast, modal, bytesToB64 } from './util.js';
import { tr } from './i18n.js';
import { confirmInstall, runInstall } from './firmware.js';
import { S } from './store.js';

const pick = (accept, multiple = false) => new Promise(res => {
  const inp = h('input', { type: 'file', accept, multiple, style: { display: 'none' } });
  inp.onchange = () => { res([...inp.files]); inp.remove(); };
  document.body.append(inp); inp.click();
});
const b64 = async f => bytesToB64(new Uint8Array(await f.arrayBuffer()));
const hex = id => '0x' + id.toString(16);
const BADGE = { original: 'Original', replaced: 'Your IR', new: 'New IR cab', paid: 'Paid (locked)' };

export async function openIrLibrary() {
  const body = h('div', { class: 'irlib' });
  modal('IR cabs (POD HD Desktop)', body);
  let v;
  // también refresca el catálogo del editor: los cabs reemplazados/nuevos aparecen con su nombre en el selector
  const reload = async () => { try { v = await api('irlib'); paint(); S.cat = await api('catalog'); } catch (e) { fail(e); } };

  // editar / crear: 1 WAV (+ variantes por micrófono) o hasta 8 (uno por micrófono)
  async function editCab(c, mode) {
    const files = (await pick('.wav', true)).slice(0, 8); if (!files.length) return;
    const st = { name: mode === 'new' ? files[0].name.replace(/\.wav$/i, '').slice(0, 31) : (c?.status === 'replaced' ? c.name : ''), variants: files.length === 1, sourceMic: 0 };
    const form = () => h('div', {},
      h('p', {}, mode === 'replace' ? `${tr('Replace')} "${c.original}" — ${files.length} WAV` : `${tr('New IR cab')} — ${files.length} WAV`),
      h('div', { class: 'row' }, h('label', {}, mode === 'replace' ? 'Name on the pedal (empty = keep)' : 'Name'),
        h('input', { type: 'text', value: st.name, maxlength: 31, onInput: ev => { st.name = ev.target.value; } })),
      files.length === 1 ? h('div', { class: 'row' }, h('label', {}, 'Mic variants', h('small', { class: 'dim' }, ' — one IR becomes 8, one per mic on the pedal')),
        h('button', { class: 'switch', role: 'switch', 'aria-label': 'Mic variants', 'aria-checked': String(st.variants), onClick: () => { st.variants = !st.variants; box.replaceChildren(form()); } })) : null,
      files.length === 1 && st.variants ? h('div', { class: 'row' }, h('label', {}, 'Recorded with'),
        h('select', { onChange: ev => { st.sourceMic = Number(ev.target.value); } }, v.mics.map((m, k) => h('option', { value: k, selected: k === st.sourceMic }, m)))) : null,
      files.length > 1 ? h('p', { class: 'ios-footer' }, `${tr('Files go to the mics in order')}: ${v.mics.slice(0, files.length).join(', ')}`) : null,
      h('div', { class: 'ios-action' }, h('button', { type: 'button', onClick: save }, 'Save')));
    const box = h('div', {}, form());
    modal(mode === 'replace' ? 'Replace cab with IR' : 'New IR cab', box);
    async function save() {
      try {
        await api('irlib/cab', { key: c?.key ?? undefined, mode, id: c?.id, name: st.name, variants: st.variants, sourceMic: st.sourceMic, wavs: await Promise.all(files.map(b64)) });
        toast(tr('Saved. Sync the pedal to install it.')); S.cat = await api('catalog'); openIrLibrary();
      } catch (e) { fail(e); }
    }
  }

  const audition = c => h('span', {}, ['A', 'B'].map(p => h('button', { class: 'tap-btn', type: 'button', title: tr('Hear it now on amp') + ' ' + p,
    onClick: async () => { try { await api('irlib/audition', { key: c.key, path: p }); toast(`${tr('IR sent')} → ${tr('Amp')} ${p}`); } catch (e) { fail(e); } } }, `▶ ${p}`)));

  async function sync() {
    const n = v.cabs.filter(c => c.status === 'replaced' || c.status === 'new').length;
    const extra = h('p', {}, `${n} ${tr('IR cabs')}. ${tr('Replaced cabs change in every preset that uses them, including factory presets.')}`);
    if (!(await confirmInstall(extra))) return;
    const ok = await runInstall(() => api('irlib/sync', { confirm: 'INSTALL' }));
    if (ok) setTimeout(reload, 500);
  }

  function paint() {
    if (!v.official) {
      body.replaceChildren(
        h('p', {}, 'To start, import the official firmware file of your pedal (.phf). The app keeps it as the backup of every original cab: restoring a cab brings back the exact Line 6 model.'),
        h('div', { class: 'ios-action' }, h('button', { type: 'button', onClick: async () => {
          const [f] = await pick('.phf'); if (!f) return;
          try { await api('irlib/official', { phf: await b64(f) }); reload(); } catch (e) { fail(e); }
        } }, 'Import official .phf…')));
      return;
    }
    const used = v.cabs.filter(c => c.status === 'replaced' || c.status === 'new').length;
    body.replaceChildren(
      v.pending ? h('div', { class: 'ios-group warn' }, h('div', { class: 'row' },
        h('label', {}, h('b', {}, 'Changes not on the pedal yet'), h('small', { class: 'dim' }, ' — you can hear them with ▶ A / ▶ B while the pedal runs the custom firmware')),
        h('button', { class: 'tap-btn', type: 'button', onClick: sync }, 'Sync pedal…')))
        : h('p', { class: 'ios-footer' }, v.installed ? `${tr('Pedal up to date')} (${new Date(v.installed.at).toLocaleString()})` : ''),
      h('p', { class: 'ios-footer' }, `${used} / ~20 ${tr('IR cabs with 8 mic IRs (about 120 if each uses a single IR without variants)')}`),
      h('h3', { class: 'ios-header' }, 'Cabs'),
      h('div', { class: 'ios-group' }, v.cabs.map(c => h('div', { class: 'row' },
        h('label', {}, h('b', {}, c.name), c.status === 'replaced' && c.original !== c.name ? h('small', { class: 'dim' }, ` (${c.original})`) : null,
          h('small', { class: 'dim' }, ` · ${tr(BADGE[c.status])}${c.irs ? ` · ${c.irs} WAV${c.variants ? ' + ' + tr('mic variants') : ''}` : ''} · ${hex(c.id)}`)),
        c.status === 'paid' ? null : h('span', {},
          c.key ? audition(c) : null,
          c.status !== 'new' ? h('button', { class: 'tap-btn', type: 'button', onClick: () => editCab(c, 'replace') }, c.status === 'replaced' ? 'Change IR…' : 'Replace with IR…') : null,
          c.status === 'new' ? h('button', { class: 'tap-btn', type: 'button', onClick: () => editCab(c, 'new') }, 'Change IR…') : null,
          c.key ? h('button', { class: 'tap-btn', type: 'button', onClick: async () => {
            if (!confirm(tr(c.status === 'new' ? 'Remove this IR cab? Presets that use it will need another cab.' : 'Restore the original Line 6 cab?'))) return;
            try { await api('irlib/remove', { key: c.key }); reload(); } catch (e) { fail(e); }
          } }, c.status === 'new' ? 'Remove' : 'Restore original') : null)))),
      h('div', { class: 'ios-action' }, h('button', { type: 'button', onClick: () => editCab(null, 'new') }, 'Add new IR cab…')),
      h('h3', { class: 'ios-header' }, 'Effects in the firmware'),
      h('div', { class: 'ios-group' }, v.available.filter(e => e.id !== 'conv_ir').map(e => h('div', { class: 'row' },
        h('label', {}, h('b', {}, e.name), h('small', { class: 'dim' }, ` ${e.description ?? ''}`)),
        h('button', { class: 'switch', role: 'switch', 'aria-label': e.name, 'aria-checked': String(v.effects.includes(e.id)), onClick: async () => {
          const next = v.effects.includes(e.id) ? v.effects.filter(x => x !== e.id) : [...v.effects, e.id];
          try { await api('irlib/effects', { effects: next }); reload(); } catch (err) { fail(err); }
        } })))));
  }
  reload();
}
