// Servidor local do editor: fala com o pedal por USB e serve a interface web (http://127.0.0.1:5230).
import { createServer } from 'http';
import { readFileSync, existsSync, mkdirSync, writeFileSync, unlinkSync } from 'fs';
import { pathToFileURL } from 'url';
import { join } from 'path';
import { Pod, SETS, PRESETS_PER_SET } from '../core/device.mjs';
import { deviceVisible, prepareDevice, openDevice } from '../core/transport.mjs';
import { buildFirmware } from '../core/firmware/construir.mjs';
import { listEffects } from '../core/firmware/efectos.mjs';
import { irFromWav, micVariantsFromWav, MICS } from '../core/firmware/ir.mjs';
import { irWords, passthroughFrames, CAB_SLOT } from '../core/firmware/vivo.mjs';
import { installFirmware, installRegions } from '../core/firmware/instalar.mjs';
import { IrLibrary } from '../core/firmware/biblioteca.mjs';
import { PID_DESKTOP } from '../core/transport.mjs';
let fwJob = null, irLib = null;   // instalación en curso: { state, done, total, error, startedAt }
import { DemoPod } from './demo-device.mjs';
const DEMO = !!process.env.HD500_DEMO; // pedal simulado, sem hardware
import { sanitize } from './limits.mjs';
import { Preset, catalog, applyIrLibrary, applyFirmwareFx, chainOf, FS_NAMES, CTL_NAMES, INPUT1, INPUT2, INZ, LANES } from '../core/preset.mjs';
import * as Lib from '../core/library.mjs';
import * as Drv from '../core/driver.mjs';
import { EditQueue, GestureHistory, FAST_EDITS } from './edit-flow.mjs';
import { parameterEdits } from './parameter-edits.mjs';
import { editKey } from './public/js/live-edits.js';

const PORT = Number(process.env.PORT ?? 5230);
// Backups live in the repo when run from source; the packaged app is read-only (asar), so it uses the user data dir.
const BACKUP_DIR = process.env.HD500_BACKUPS ?? (import.meta.url.includes('.asar')
  ? `${process.env.XDG_DATA_HOME ?? `${process.env.HOME ?? process.env.USERPROFILE}/.local/share`}/hd500-editor/backups`
  : new URL('../backups', import.meta.url).pathname);
const BACKUPS = new Lib.Backups(BACKUP_DIR);
// The MCP server (and other local tools) find the running editor through this file; written only for the real (non-demo) server.
const DATA_DIR = process.env.HD500_DATA ?? `${process.env.XDG_DATA_HOME ?? `${process.env.HOME ?? process.env.USERPROFILE}/.local/share`}/hd500-editor`;
const PORT_FILE = `${DATA_DIR}/server.json`;
// Liga/desliga do acesso da IA (MCP). Persistido ao lado do server.json; o demo/testes não escrevem em disco.
const SETTINGS_FILE = `${DATA_DIR}/settings.json`;
let mcpEnabled = true;
if (!DEMO) { try { mcpEnabled = JSON.parse(readFileSync(SETTINGS_FILE, 'utf8')).mcp !== false; } catch {} }
const saveSettings = () => { if (DEMO) return; try { mkdirSync(DATA_DIR, { recursive: true }); writeFileSync(SETTINGS_FILE, JSON.stringify({ mcp: mcpEnabled })); } catch {} };
const wait = ms => new Promise(r => setTimeout(r, ms));

let pod = null, preset = null, selection = { set: 0, preset: 0 }, setNames = [], slotNames = new Map(), lastError = null;
let loadedBody = null, compareStash = null;
const same = (a, b) => a && b && Buffer.compare(a, b) === 0;
const queue = new EditQueue();
const hist = new GestureHistory(() => preset?.body, () => emit('history', status()));
const status = () => ({ comparing: !!compareStash, dirty: !!compareStash || (!!preset && !same(preset.body, loadedBody)), canUndo: hist.canUndo, canRedo: hist.canRedo });
const snapshot = () => { hist.push(); emit('history', status()); };
function resetHistory() { compareStash = null; hist.reset(); loadedBody = Buffer.from(preset.body); }
const sent = new Map();
const isEcho = key => (sent.get(key) ?? 0) > Date.now();
const remember = b => sent.set(editKey(b), Date.now() + 600);

// AI activity (MCP): shown in the UI; auto-clears when the AI stops sending signs of life.
let aiTimer = null;
const aiSignal = data => { emit('ai', data); clearTimeout(aiTimer); if (data.status) aiTimer = setTimeout(() => emit('ai', { status: null }), 12000); };
let stateTimer = null, selectionTimer = null;
const stateSoon = () => { clearTimeout(stateTimer); stateTimer = setTimeout(() => { try { emit('state', view()); emit('history', status()); } catch {} }, 150); };

const clients = new Set();
const emit = (ev, data) => clients.forEach(r => r.write(`event: ${ev}\ndata: ${JSON.stringify(data)}\n\n`));
const view = () => ({ mcp: mcpEnabled, connected: !!pod, comparing: !!compareStash, dirty: !!compareStash || (!!preset && !same(preset.body, loadedBody)), canUndo: hist.idx > 0, canRedo: hist.idx < hist.list.length - 1, selection, setNames, preset: preset?.toJSON(), chain: preset ? Object.fromEntries(Object.entries(chainOf(preset)).map(([k, v]) => [k, v.map(i => i.id)])) : null });

// Logo após uma queda (reset USB, STALL) o sistema reenumera o pedal: por alguns segundos ele some ou falha.
// Nessa janela o connect insiste em vez de devolver "não encontrado"; fora dela, falha na hora (pedal desplugado).
let droppedAt = 0;
const TRANSIENT_USB = /not found|STALL|NO_DEVICE|PIPE|LIBUSB_ERROR_IO|TIMED_OUT|did not answer/i;
async function connect() {
  if (pod) return;
  const until = DEMO ? 0 : droppedAt + 10000;
  for (;;) {
    try { return await connectOnce(); }
    catch (e) { if (Date.now() > until || !TRANSIENT_USB.test(String(e.message))) throw e; await wait(500); }
  }
}
async function connectOnce() {
  if (pod) return;
  try { pod = DEMO ? new DemoPod() : await Pod.connect(); lastError = null; } catch (e) { pod = null; lastError = e.message; throw e; }
  // alterações feitas no painel do pedal
  pod.on('param', ({ item, id, value }) => {
    if (isEcho(`param:${item}:${id}`)) return;
    const it = preset?.items.find(i => i.id === item), p = it?.params.find(p => p.id === id);
    if (p) { preset.setParamValue(item, p.index, value); emit('param', { item, id, value }); }
  });
  pod.on('active', ({ item, active }) => { if (isEcho(`active:${item}`)) return; preset?.setItemActive(item, active); emit('active', { item, active }); });
  pod.on('unknown', ev => emit('unknown', ev));
  // troca de modelo / faixa de expressão no painel mudam vários bytes do preset: relê o buffer inteiro
  pod.on('model', () => panelChanged()); pod.on('saved', () => panelChanged()); pod.on('range', () => panelChanged());
  pod.on('setup', ({ id, value, vtype }) => { // ajuste mexido no painel do pedal: serve para descobrir o que cada id faz
    if (id === SAVE_SIGNAL) panelChanged();
    if (isEcho(`setup:${id}`)) return;
    try { vtype === 1 ? preset?.setSetupFloat(id, value) : preset?.setSetup(id, value); } catch {}
    emit('setup', { id, value, vtype });
  });
  pod.on('selection', () => { clearTimeout(selectionTimer); selectionTimer = setTimeout(() => queue.enqueue(() => refresh()).catch(() => {}), 300); });
  try { await refresh(true); }
  catch (e) { lastError = e.message; await drop(); throw e; }
}
// Sincronia com o painel do pedal, sempre por evento (nunca por consulta periódica: a cada leitura de slot o
// HD500X mostra "sincronizando" e o painel fica preso). Troca de modelo (0x11), faixa de expressão (0x2E/0x2F),
// o aviso de preset salvo (0x36) e o ajuste 0x1C (também visto ao salvar) disparam UMA releitura do buffer e do slot.
const SAVE_SIGNAL = 0x1c;
let panelTimer = null;
function panelChanged() { clearTimeout(panelTimer); panelTimer = setTimeout(() => queue.enqueue(() => syncFromPedal()).catch(() => {}), 600); }
async function syncFromPedal() {
  if (!pod || !preset || compareStash) return;
  let changed = false;
  const cur = await pod.readCurrent();
  if (!same(cur.body, preset.body)) { preset = cur; changed = true; }
  const stored = await pod.readSlot(selection.set, selection.preset);
  if (!same(stored.body, loadedBody)) { // gravado por fora (botão SAVE do pedal, outro editor)
    loadedBody = Buffer.from(stored.body); changed = true;
    const names = slotNames.get(selection.set); if (names) names[selection.preset] = stored.name;
    emit('slot-changed', { set: selection.set, preset: selection.preset, name: stored.name });
  }
  if (changed) { emit('state', view()); emit('history', status()); }
}
async function refresh(first = false) {
  const nextPreset = await pod.readCurrent(), nextSelection = await pod.selection();
  const nextNames = first || !setNames.length ? await pod.setNames() : setNames;
  preset = nextPreset; selection = nextSelection; setNames = nextNames;
  sent.clear(); resetHistory();
  emit('state', view());
}
// After a library write that lands on the slot being edited, reload it so the editor shows what is now stored.
async function reloadIfCurrent(...slots) {
  if (!slots.some(x => x && x.set === selection.set && x.preset === selection.preset)) return;
  await pod.select(selection.set, selection.preset); await wait(150); await refresh();
}
async function drop() {
  clearTimeout(selectionTimer); clearTimeout(stateTimer); clearTimeout(panelTimer);
  try { await Promise.race([pod?.close(), wait(2500)]); } catch {} // dispositivo morto: o fechamento USB pode não responder
  if (pod) droppedAt = Date.now();
  pod = null; preset = null; loadedBody = null; compareStash = null; sent.clear(); hist.reset();
}

// Alterações sem comando próprio (footswitch, controlador, ordem dos blocos, nome…) substituem todo o buffer de edição.
// Relemos o buffer antes, para não sobrescrever o que mudou no painel do pedal nesse meio tempo.
async function mutate(fn) { preset = await pod.readCurrent(); fn(preset); await pod.apply(preset); await wait(200); emit('state', view()); }
async function pushAll() { await pod.apply(preset); await wait(200); emit('state', view()); }

const edits = {
  ...parameterEdits(() => preset, () => pod),
  undo: async () => { if (hist.idx > 0) { const next = new Preset(hist.list[hist.idx - 1]); await pod.apply(next); hist.idx--; preset = next; emit('state', view()); } },
  redo: async () => { if (hist.idx < hist.list.length - 1) { const next = new Preset(hist.list[hist.idx + 1]); await pod.apply(next); hist.idx++; preset = next; emit('state', view()); } },
  model: async ({ item, type }) => { await pod.model(item, type); await wait(300); preset = await pod.readCurrent(); emit('state', view()); },
  midi: async ({ index, bytes }) => mutate(p => bytes.forEach((v, k) => (p.body[0xd84 + index * 6 + k] = v))),
  fs: async ({ item, fs }) => mutate(p => p.setItemFs(item, fs)),
  ctl: async ({ item, index, ctl, lo, hi }) => mutate(p => { p.setParamCtl(item, index, ctl); if (lo != null) p.setParamRange(item, index, lo, hi); }),
  name: async ({ name }) => mutate(p => { p.name = name; }),
  chain: async ({ order }) => mutate(p => p.setFxOrder(order)),                   // [{id, lane}] na ordem 0..7
  raw: async ({ offset, value }) => mutate(p => { p.body[offset] = value; }),
};

// O servidor escuta só em 127.0.0.1, mas qualquer página aberta no navegador pode tentar falar com ele.
// Defesas: o Host precisa ser local (contra DNS rebinding) e todo POST exige um cabeçalho próprio (força preflight CORS, que não permitimos).
const LOCAL_HOST = /^(127\.0\.0\.1|localhost|\[::1\])(:\d+)?$/i;
function guard(req) {
  if (!LOCAL_HOST.test(req.headers.host ?? '')) return 'host not allowed';
  const origin = req.headers.origin;
  if (origin && !LOCAL_HOST.test(new URL(origin).host)) return 'origin not allowed';
  if (req.method !== 'GET' && req.headers['x-hd500-editor'] !== '1') return 'missing X-HD500-Editor header';
  return null;
}
const json = (res, code, body) => { res.writeHead(code, { 'content-type': 'application/json' }); res.end(JSON.stringify(body)); };
const MAX_BODY = 64 * 1024 * 1024; // um pacote com a biblioteca inteira tem ~3 MB
const readBody = req => new Promise((res, rej) => {
  const c = []; let n = 0;
  req.on('data', d => { n += d.length; if (n > MAX_BODY) { rej(new Error('request body too large')); req.destroy(); } else c.push(d); });
  req.on('end', () => { try { res(c.length ? JSON.parse(Buffer.concat(c).toString()) : {}); } catch { rej(new Error('invalid JSON')); } });
});
const progress = (what) => (done, total) => emit('progress', { what, done, total });

const routes = {
  'GET /api/catalog': async () => ({ ...catalog, fs: FS_NAMES, ctl: CTL_NAMES, input1: INPUT1, input2: INPUT2, inZ: INZ, lanes: LANES, sets: SETS, presets: PRESETS_PER_SET }),
  'GET /api/state': async () => { await connect(); return view(); },
  'POST /api/reconnect': async () => { await drop(); await wait(1500); await connect(); return view(); },
  'POST /api/disconnect': async () => { await drop(); emit('state', view()); return { ok: true }; },
  // Compare: audition the version stored in the pedal against the edited one (A/B). Any edit or save exits the comparison first.
  'POST /api/compare': async ({ on }) => {
    if (on && !compareStash) { if (same(preset.body, loadedBody)) return view(); const next = new Preset(loadedBody); await pod.apply(next); compareStash = Buffer.from(preset.body); preset = next; }
    else if (!on && compareStash) { const next = new Preset(compareStash); await pod.apply(next); preset = next; compareStash = null; }
    emit('state', view()); emit('history', status()); return view();
  },
  'POST /api/edit': async b => {
    if (compareStash) { const next = new Preset(compareStash); await pod.apply(next); preset = next; compareStash = null; emit('history', status()); }
    hist.before(b);
    if (FAST_EDITS.has(b.op)) remember(b);
    try { await edits[b.op](b); }
    catch (e) { // o buffer local já mudou mas o pedal pode ter recusado: relê para a UI não mostrar valor que não vale
      try { preset = await pod.readCurrent(); sent.clear(); emit('state', view()); } catch {}
      throw e;
    }
    if (FAST_EDITS.has(b.op)) remember(b);
    if (b.op !== 'undo' && b.op !== 'redo') hist.after(b);
    return { ok: true };
  },
  'POST /api/select': async ({ set, preset: p }) => { await pod.select(set, p); await refresh(); return view(); },
  'POST /api/save': async () => {
    if (compareStash) { const next = new Preset(compareStash); await pod.apply(next); preset = next; compareStash = null; }
    const live = await pod.readCurrent();
    BACKUPS.save(selection.set, selection.preset, await pod.readSlot(selection.set, selection.preset));
    await pod.writeSlot(selection.set, selection.preset, live);
    // The pedal keeps its "edited" asterisk until the preset is loaded again from memory, so reload the slot we just wrote.
    await pod.select(selection.set, selection.preset); await wait(150);
    await refresh(); return view();
  },
  // --- biblioteca ---
  'POST /api/library/slots': async ({ set }) => {
    const names = await pod.slotNames(set, progress('Lendo set ' + (set + 1))); slotNames.set(set, names); return names;
  },
  'POST /api/library/list': async () => { // nomes de todos os presets, para imprimir/compartilhar a lista
    const sets = []; for (let i = 0; i < SETS; i++) sets.push({ name: setNames[i] ?? (await pod.setName(i)), presets: await pod.slotNames(i, (d, t) => emit('progress', { what: 'Lendo nomes', done: i * t + d, total: SETS * t })) });
    return { sets };
  },
  // renomeia um preset de qualquer slot (o corpo do preset guarda o nome). O slot carregado é renomeado só no buffer: salve para gravar.
  'POST /api/library/rename-slot': async ({ set, preset: p, name }) => {
    const n = String(name ?? '').trim().slice(0, 16); if (!n) throw new Error('empty name');
    if (set === selection.set && p === selection.preset) { await edits.name({ name: n }); snapshot(); return { current: true }; }
    const sl = await pod.readSlot(set, p); BACKUPS.save(set, p, sl); sl.name = n; await pod.writeSlot(set, p, sl); return { current: false };
  },
  'POST /api/library/rename-set': async ({ set, name }) => { await pod.renameSet(set, name); setNames = await pod.setNames(); emit('state', view()); return setNames; },
  'POST /api/library/export': async ({ sets }) => Lib.exportBundle(pod, sets, progress('Exportando')),
  'POST /api/library/import': async ({ bundle, map, renameSets }) => ({ written: await Lib.importBundle(pod, bundle, { map, renameSets, backups: BACKUPS, onProgress: progress('Gravando') }) }),
  'POST /api/library/copy': async ({ from, to }) => { await Lib.copySlot(pod, from, to, BACKUPS); await reloadIfCurrent(to); return { ok: true }; },
  // mover = inserir: o preset vai para outra posição do mesmo set e os do meio se deslocam (como no editor oficial)
  'POST /api/library/move': async ({ set, from, to }) => {
    if (from === to) return { ok: true };
    const lo = Math.min(from, to), hi = Math.max(from, to), cur = [];
    for (let i = lo; i <= hi; i++) { const sl = await pod.readSlot(set, i); BACKUPS.save(set, i, sl, 'mover'); cur.push(sl); }
    const moved = from < to ? [...cur.slice(1), cur[0]] : [cur[cur.length - 1], ...cur.slice(0, -1)];
    for (let k = 0; k < moved.length; k++) { await pod.writeSlot(set, lo + k, moved[k]); emit('progress', { what: 'Moving', done: k + 1, total: moved.length }); }
    await reloadIfCurrent(...Array.from({ length: hi - lo + 1 }, (_, k) => ({ set, preset: lo + k })));
    return { ok: true };
  },
  'POST /api/library/swap': async ({ a, b }) => { await Lib.swapSlots(pod, a, b, BACKUPS); await reloadIfCurrent(a, b); return { ok: true }; },
  'POST /api/library/clear': async ({ at }) => { await Lib.clearSlot(pod, at, BACKUPS); await reloadIfCurrent(at); return { ok: true }; },
  'POST /api/library/export-h5e': async ({ set, preset: p }) => {
    const pr = set == null ? preset : await pod.readSlot(set, p);
    return { name: pr.name, data: Lib.presetToH5e(pr).toString('base64') };
  },
  'POST /api/library/import-h5e': async ({ data, to }) => {
    const p = Lib.presetFromH5e(Buffer.from(data, 'base64'));
    if (!to) { preset = p; await pushAll(); return view(); }          // só no buffer de edição
    BACKUPS.save(to.set, to.preset, await pod.readSlot(to.set, to.preset));
    await pod.writeSlot(to.set, to.preset, p); await reloadIfCurrent(to); return { ok: true };
  },
  // First-connection checks (no pedal access needed): what is missing, per platform.
  'GET /api/diagnose': async () => ({
    platform: process.platform, visible: DEMO || deviceVisible(), lastError, kind: Drv.classifyError(lastError), connected: !!pod,
    udev: process.platform === 'linux' ? Drv.udevInstalled() : null,
    ...(process.platform === 'win32' && !DEMO ? await (async () => { const w = await Drv.windowsDriverState(); return { driver: w.state, driverService: w.service ?? null }; })() : { driver: null, driverService: null }),   // driver: 'winusb' | 'other' | 'absent' | 'unknown'
    daemon: process.platform === 'darwin' ? existsSync(process.env.HD500_CTRL_SOCK || '/var/run/hd500audiod.sock') : null,
    canAssist: Drv.canAssist(),
  }),
  // Instalação assistida do acesso USB: Zadig (Windows, UAC) ou regra udev (Linux, polkit). Comandos fixos.
  'POST /api/driver/install': async () => {
    if (process.platform === 'win32') return Drv.launchZadig();
    if (process.platform === 'linux') return Drv.installUdevRule();
    throw new Error('Nothing to install on this system.');
  },
  // AI presence: the MCP says what it is doing so the app can show it.
  'POST /api/ai': async ({ status = null, items = [] }) => { aiSignal({ status: status ? String(status).slice(0, 80) : null, items: items.filter(Number.isInteger) }); return { ok: true }; },
  'GET /api/backups': async () => BACKUPS.list(),
  // Snapshot of the CURRENT edit buffer (what the user is hearing) before an AI session edits it; restorable from the Backups sheet.
  'POST /api/backups/stash': async ({ tag = 'ia' }) => ({ file: BACKUPS.save(selection.set, selection.preset, preset, String(tag).replace(/[^\w-]/g, '').slice(0, 12) || 'ia').split('/').pop() }),
  'GET /api/backups/detailed': async () => BACKUPS.detailed(),
  // restore = write the backup into its original slot (the slot's current content is backed up first)
  'POST /api/backups/restore': async ({ file }) => {
    const info = BACKUPS.detailed().find(b => b.file === file); if (!info) throw new Error('backup not found');
    const p = BACKUPS.read(file);
    BACKUPS.save(info.set, info.preset, await pod.readSlot(info.set, info.preset), 'antes-restaurar');
    await pod.writeSlot(info.set, info.preset, p); await reloadIfCurrent({ set: info.set, preset: info.preset });
    return { ok: true, set: info.set, preset: info.preset, name: p.name };
  },
  'GET /api/mcp': async () => ({ enabled: mcpEnabled }),
  'POST /api/mcp': async ({ enabled }) => {
    if (typeof enabled !== 'boolean') throw new Error('enabled must be true or false');
    mcpEnabled = enabled; saveSettings(); clearTimeout(aiTimer);
    emit('mcp', { enabled }); if (!enabled) emit('ai', { status: null });
    return { enabled };
  },
  // --- firmware propio (POD HD Desktop) --------------------------------------------------------------
  // Construir no toca el pedal: el usuario aporta el .phf oficial y se devuelve uno nuevo para instalarlo
  // con el actualizador de Line 6. Ver docs/firmware-propio.md.
  'GET /api/firmware/effects': async () => listEffects(),
  'GET /api/firmware/mics': async () => MICS,
  'POST /api/firmware/build': async ({ phf, effects = [], cabs = [] }) => {
    if (typeof phf !== 'string' || !phf) throw new Error('missing official firmware file (.phf)');
    if (!Array.isArray(effects) || effects.some(e => typeof e !== 'string' || !/^[\w-]+$/.test(e))) throw new Error('invalid effect list');
    if (!Array.isArray(cabs) || cabs.length > 16) throw new Error('invalid IR cab list (at most 16)');
    const list = cabs.map(c => {
      const name = String(c?.name ?? '').trim().slice(0, 31); if (!name) throw new Error('each IR cab needs a name');
      if (!Array.isArray(c.irs) || !c.irs.length || c.irs.length > 8) throw new Error(`IR cab "${name}": 1 to 8 WAV files`);
      // una sola IR + variantes: se generan las 8 de micrófono (color medio de cada mic del pedal)
      if (c.variants && c.irs.length === 1) {
        const from = Number(c.sourceMic ?? 0); if (!Number.isInteger(from) || from < 0 || from >= MICS.length) throw new Error('invalid source mic');
        return { name, irs: micVariantsFromWav(Buffer.from(String(c.irs[0]), 'base64'), 384, from) };
      }
      return { name, irs: c.irs.map(w => irFromWav(Buffer.from(String(w), 'base64'))) };
    });
    const r = buildFirmware(Buffer.from(phf, 'base64'), { effects, cabs: list });
    return { data: r.data.toString('base64'), report: r.report, ids: r.ids };
  },
  // Carga en vivo de una IR en el cab IR que suena (camino A o B). Necesita el firmware propio instalado.
  'POST /api/firmware/live-ir': async ({ path = 'A', wav }) => {
    const slot = CAB_SLOT[path]; if (!slot) throw new Error('path must be A or B');
    if (typeof wav !== 'string' || !wav) throw new Error('missing WAV');
    const frames = passthroughFrames(irWords(slot, irFromWav(Buffer.from(wav, 'base64'))));
    if (DEMO) return { ok: true, frames: frames.length, demo: true };
    if (pod) await pod.passthrough(frames);
    else { await prepareDevice(); const dev = await openDevice(); try { for (const f of frames) { await dev.send(f); await wait(20); } } finally { await dev.close(); } }
    return { ok: true, frames: frames.length };
  },
  // Instalar en el pedal con su propio modo actualización (sólo POD HD Desktop). Corre en segundo plano:
  // el progreso se consulta con GET /api/firmware/install.
  'POST /api/firmware/install': async ({ phf, confirm }) => {
    if (confirm !== 'INSTALL') throw new Error('confirmation required');
    if (fwJob?.state === 'running') throw new Error('an installation is already running');
    if (typeof phf !== 'string' || !phf) throw new Error('missing firmware file (.phf)');
    return startInstall(Buffer.from(phf, 'base64'));
  },
  'GET /api/firmware/install': async () => (fwJob ? { ...fwJob, onDone: undefined } : { state: 'idle' }),

  // --- biblioteca de cabs IR (reemplazar cabs gratuitos, añadir nuevos, sincronizar la pedalera) ----------------
  'GET /api/irlib': async () => lib().view(),
  'POST /api/irlib/official': async ({ phf }) => { const r = lib().setOfficial(Buffer.from(String(phf), 'base64')); syncCatalog(); return r; },
  'POST /api/irlib/cab': async body => { const e = lib().setCab(body); syncCatalog(); return { key: e.key, id: e.id }; },
  'POST /api/irlib/remove': async ({ key }) => { lib().remove(key); syncCatalog(); return { ok: true }; },
  'POST /api/irlib/effects': async ({ effects }) => { lib().setEffects(effects); syncCatalog(); return { ok: true }; },
  // escuchar un cab de la biblioteca sin instalar (necesita el firmware propio y un cab IR sonando en ese camino)
  'POST /api/irlib/audition': async ({ key, mic = 0, path = 'A' }) => {
    const c = lib().data.cabs.find(x => x.key === key); if (!c) throw new Error('unknown cab');
    const slot = CAB_SLOT[path]; if (!slot) throw new Error('path must be A or B');
    const irs = lib().irsOf(c), frames = passthroughFrames(irWords(slot, irs[Math.min(Number(mic) || 0, irs.length - 1)]));
    if (DEMO) return { ok: true, frames: frames.length, demo: true };
    if (!pod) await connect();
    await pod.passthrough(frames); return { ok: true, frames: frames.length };
  },
  // generar el firmware con toda la biblioteca e instalarlo (mismo trabajo en segundo plano que /firmware/install)
  'POST /api/irlib/sync': async ({ confirm }) => {
    if (confirm !== 'INSTALL') throw new Error('confirmation required');
    if (fwJob?.state === 'running') throw new Error('an installation is already running');
    const built = lib().build();
    const job = await startInstall(built.data);
    job.report = built.report;
    job.onDone = () => { lib().markInstalled(built.hash); syncCatalog(); };
    if (job.state === 'done') job.onDone();                 // demo: termina en el acto
    return { ...job, onDone: undefined };
  },
  'GET /api/globals': async () => pod.globals(),
  // read-only probe of a wider id range (finding where the pedal keeps settings we have not located yet)
  'POST /api/globals/probe': async ({ from = 0, to = 0x3f }) => pod.globals(Array.from({ length: Math.max(0, Math.min(to, 0xff) - from + 1) }, (_, i) => from + i)),
  'POST /api/globals': async ({ id, value }) => {
    if (!Number.isInteger(id) || id < 0 || id > 0xff) throw new Error('invalid global id');
    if (!Number.isInteger(value) || value < 0 || value > 0xffff) throw new Error('invalid global value');
    await pod.setGlobal(id, value); return { ok: true }; },
};

const DEAD_USB = /NO_DEVICE|LIBUSB_ERROR_(IO|PIPE|NOT_FOUND)|LIBUSB_TRANSFER_STALL/;
const MIME = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.css': 'text/css', '.svg': 'image/svg+xml' };
export async function handleRequest(req, res) {
  const url = new URL(req.url, 'http://x'), key = `${req.method} ${url.pathname}`;
  try {
    const denied = guard(req); if (denied) return json(res, 403, { error: denied });
    if ((key.startsWith('POST /api/firmware/') || key.startsWith('POST /api/irlib/')) && req.headers['x-hd500-actor'] === 'ai') return json(res, 403, { error: 'firmware tools are only available from the app window' });
    if (key === 'POST /api/driver/install' && req.headers['x-hd500-actor'] === 'ai') return json(res, 403, { error: 'driver installation is only available from the app window' });
    // Com o MCP desligado a IA só enxerga o catálogo e o próprio estado do interruptor; o resto é recusado.
    if (!mcpEnabled && req.headers['x-hd500-actor'] === 'ai' && key !== 'GET /api/catalog' && key !== 'GET /api/mcp')
      return json(res, 403, { error: 'MCP is turned off in the HD500 Editor app. Ask the user to turn it on (sparkle button in the toolbar).' });
    if (key === 'GET /api/events') { res.writeHead(200, { 'content-type': 'text/event-stream', 'cache-control': 'no-cache' }); res.write('\n'); clients.add(res); req.on('close', () => clients.delete(res)); return; }
    if (routes[key]) {
      const body = req.method === 'POST' ? await readBody(req) : {};
      const editing = key === 'POST /api/edit';
      if (editing && !edits[body.op]) throw new Error(`unknown operation: ${body.op}`);
      if (editing) { try { sanitize(body, preset); } catch (e) { return json(res, 400, { error: e.message }); } }
      if (editing && body.gesture != null && !['start', 'move', 'end'].includes(body.gesture)) throw new Error('invalid gesture');
      const run = async () => {
        const needsPod = !/catalog|reconnect|disconnect|backups\/detailed|backups$|diagnose|api\/ai$|api\/mcp$|driver\/install$|state$|api\/firmware\/|api\/irlib/.test(key);
        if (needsPod && fwJob?.state === 'running') throw new Error('installing firmware: wait until it finishes');
        if (needsPod) await connect();
        if (editing) sanitize(body, preset); // revalida contra o preset atual: uma troca de modelo/preset pode ter rodado antes desta edição
        try { return await routes[key](body); }
        catch (e) { // handle USB morto (pedal reiniciado/recabeado rápido demais para o monitor perceber): derruba e deixa o monitor reconectar
          if (pod && DEAD_USB.test(String(e.message))) { await drop(); emit('state', view()); throw new Error('The pedal was disconnected. Reconnecting…'); }
          throw e;
        }
      };
      const byAI = req.headers['x-hd500-actor'] === 'ai';
      if (editing && byAI) aiSignal({ status: 'Editing the sound', items: Number.isInteger(body.item) ? [body.item] : [] });
      const operation = queue.enqueue(run, editing && FAST_EDITS.has(body.op) ? body : null);
      if (editing && byAI) operation.then(stateSoon, () => {});
      if (editing && FAST_EDITS.has(body.op)) {
        // Acknowledge acceptance without waiting for USB. Ordered failures arrive
        // on the event stream; the client never blocks a knob on a response.
        operation.catch(error => emit('edit-error', { error: error.message, op: body.op }));
        return json(res, 200, { ok: true });
      }
      return json(res, 200, await operation);
    }
    const f = url.pathname === '/' ? 'index.html' : url.pathname.slice(1);
    if (f.includes('..')) return json(res, 400, { error: 'invalid path' });
    const data = readFileSync(new URL(`./public/${f}`, import.meta.url)); // lê antes: ENOENT não pode vir depois do writeHead
    res.writeHead(200, { 'content-type': MIME[f.slice(f.lastIndexOf('.'))] ?? 'application/octet-stream' });
    res.end(data);
  } catch (e) {
    if (res.headersSent) return res.end();
    json(res, e.code === 'ENOENT' ? 404 : 500, { error: e.message });
  }
}
const server = createServer(handleRequest);

// --- firmware propio: instalación en segundo plano y biblioteca de IR -----------------------------------------------
function lib() { return irLib ??= new IrLibrary(join(DATA_DIR, 'firmware')); }
function syncCatalog() { try { const l = lib(), st = l.pending() ? 'pending' : 'installed'; applyIrLibrary(l.catalogOverlay(), st); applyFirmwareFx(l.fxOverlay(), st); } catch {} }
async function startInstall(data) {
  installRegions(data);                                     // valida el formato antes de tocar nada
  if (DEMO) { fwJob = { state: 'done', done: 1, total: 1, demo: true }; return fwJob; }
  if (pod) await drop();                                    // libera el USB del editor
  await prepareDevice();
  const dev = await openDevice();
  if (dev.productId != null && dev.productId !== PID_DESKTOP) { await dev.close(); throw new Error('installing is only supported on the POD HD Desktop'); }
  const job = fwJob = { state: 'running', done: 0, total: 1, startedAt: Date.now() };
  installFirmware(dev, data, p => Object.assign(job, p))
    .then(() => { Object.assign(job, { state: 'done', done: job.total }); job.onDone?.(); })
    .catch(e => Object.assign(job, { state: 'error', error: e.message }))
    .finally(() => dev.close().catch(() => {}));
  return job;
}

// conecta sozinho ao ligar o pedal e solta ao desconectar o cabo
let watching = null, connecting = false;
function watch() {
  watching = setInterval(async () => {
    try {
      if (fwJob?.state === 'running') return;               // instalando firmware: el USB es del instalador
      const here = DEMO || deviceVisible();
      if (pod && (!here || pod.failed)) { await queue.enqueue(async () => { await drop(); emit('state', view()); }); }
      else if (!pod && here && clients.size && !connecting) { connecting = true; try { await queue.enqueue(async () => { await connect(); emit('state', view()); }); } catch {} connecting = false; }
    } catch {}
  }, 2500);
}
export const start = (port = PORT) => new Promise((res, rej) => { server.once('error', rej); server.listen(port, '127.0.0.1', () => { watch(); syncCatalog(); const p = server.address().port; if (!DEMO) { try { mkdirSync(DATA_DIR, { recursive: true }); writeFileSync(PORT_FILE, JSON.stringify({ port: p, pid: process.pid, at: Date.now() })); } catch {} } res(p); }); });
export async function stop() { clearInterval(watching); try { if (!DEMO) unlinkSync(PORT_FILE); } catch {} await drop(); server.close(); }

if (import.meta.url === pathToFileURL(process.argv[1] ?? '').href) { // executado direto: node app/server.mjs
  start().then(p => console.log(`HD500 Editor em http://127.0.0.1:${p}`));
  const bye = async () => { await stop(); process.exit(0); };
  process.on('SIGINT', bye); process.on('SIGTERM', bye); process.on('uncaughtException', e => { console.error(e); bye(); }); process.on('unhandledRejection', e => console.error(e));
}
