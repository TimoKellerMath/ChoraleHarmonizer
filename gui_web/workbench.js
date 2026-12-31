/* Die Werkbank der Ansicht «Sätze»: zwei Fassungen vergleichen, eine Stelle neu schreiben lassen, Töne verschieben.

   Was dabei entsteht, liegt nur in der Seite, bis «Sichern» daraus einen neuen Lauf macht: { label, setting, root, past,
   place }. root nennt die gespeicherte Fassung, aus der es entstanden ist. Mit place { from, start, stop, search } ist es
   ein Vorschlag, eine von mehreren neuen Fassungen dieser Stelle in der Fassung from. Ohne ist es ein Entwurf, an dem
   weitergearbeitet wird; past sind seine früheren Stände.

   Anzeigen tut app.js. Was es dafür beisteuert, bekommt bind als host:
     setting()               der Satz mit allen Fassungen (gui.setting_view)
     version()               die Nummer der gezeigten
     score()                 ihr Notenbild (score.renderScore)
     show(number)            zeigt eine andere Fassung
     open(dir, name, label)  holt einen Satz und zeigt diese Fassung
     follow(update)          verfolgt einen Auftrag, den der Server angenommen hat
     saved()                 liest die Liste der Läufe neu */

import { $, api, clock, duration, option, placeName, player, roughly } from './page.js';
import { escape, soundingNotes, totalSteps } from './score.js';

const LEAD = 8, TAIL = 4;           // Was beim Abwechseln vor und hinter einer Stelle mitklingt, in Sechzehnteln
const VOICE_NAMES = ['Sopran', 'Alt', 'Tenor', 'Bass'];

let host = null;
let tool = null;                    // 'compare', 'change' oder keins
let marked = null;                  // [von, bis vor]: die markierten Schläge
let note = null;                    // { voice, start }: der gewählte Ton
let found = null;                   // { labels: [gezeigte, andere], places, notes, at }: der Vergleich
let request = 0;                    // Nummer des letzten Vergleichs; eine ältere Antwort gilt nicht mehr
let settled = false;                // Beim Abwechseln bleibt der Vergleich, wie er ist, auch wenn die Fassung wechselt
let work = Promise.resolve();       // Schritte von Hand, einer nach dem anderen

// ====== WAS NOCH NICHT GESICHERT IST ======

const unsaved = new Map((() => { try { return JSON.parse(localStorage.getItem('unsaved')) || []; } catch { return []; } })());
const own = (dir = host.setting().dir, name = host.setting().name) => unsaved.get(`${dir}/${name}`) || [];

function keepInMind(entries, { dir, name } = host.setting()) {
  if (entries.length) unsaved.set(`${dir}/${name}`, entries); else unsaved.delete(`${dir}/${name}`);
  try { localStorage.setItem('unsaved', JSON.stringify([...unsaved])); } catch { /* dann nur, solange die Seite offen ist */ }
}

/* Die ungesicherten Fassungen eines Satzes, wie gui.setting_view sie erwartet */
export const extras = (dir, name) => own(dir, name).map(({ label, setting, root }) => ({ label, setting, root }));
export const forget = (dir, name) => keepInMind([], { dir, name });

const shown = () => host.setting().versions[host.version()];
const numberOf = label => host.setting().versions.findIndex(entry => entry.label === label);
const entryOf = version => own().find(entry => entry.label === version.label);
const address = () => ({ dir: host.setting().dir, name: host.setting().name });
const reload = label => host.open(host.setting().dir, host.setting().name, label);

function freeLabel(name) {
  for (let number = 1; ; number++) {
    const label = number === 1 ? name : `${name} ${number}`;
    if (numberOf(label) < 0) return label;
  }
}

/* Der Entwurf, an dem die gezeigte Fassung weitergeht: sie selbst, oder ein neuer. Aus einem Vorschlag wird dabei der
   nächste Stand der Fassung, für die er gemacht ist, und die übrigen Vorschläge fallen weg. */
function draft() {
  const version = shown(), entry = entryOf(version);
  $('rewrite-says').textContent = '';
  if (entry && !entry.place) return entry;
  const rest = own().filter(other => !other.place);
  const target = entry && rest.find(other => other.label === entry.place.from);
  if (target) { target.past.push(target.setting); target.setting = entry.setting; keepInMind(rest); return target; }
  const before = entry ? host.setting().versions[numberOf(entry.place.from)] : null;
  const fresh = { label: freeLabel('Entwurf'), setting: version.setting, root: entry ? entry.root : version.label, past: before ? [before.setting] : [] };
  keepInMind([...(entry ? rest : own()), fresh]);
  return fresh;
}

// ====== STELLE UND TON ======

function mark(from, to) {
  marked = from === null ? null : [from, to];
  if (!writing) $('rewrite-says').textContent = '';
  $('mark-from').value = marked ? from : '';
  $('mark-to').value = marked ? to : '';
  showChange();
  decorate();
}

/* Die ganzen Schläge um die Rasterstellen first bis last */
function beatsAround(first, last) {
  const beats = host.setting().beats;
  return [beats.findLast(beat => beat <= first), beats.find(beat => beat > last) ?? beats[beats.length - 1]];
}

export function dragged(first, last, done) {
  if (tool !== 'change') use('change');
  note = null;
  mark(...beatsAround(first, last));
  if (done) $('rewrite').focus({ preventScroll: true });
}

/* Ein Doppelklick markiert die ganze Zeile. */
export function line(step) {
  if (tool !== 'change') return;
  const [from, to] = shown().layout.lines.find(([begin, end]) => begin <= step && step < end) || shown().layout.lines[0];
  note = null;
  mark(...beatsAround(from, to - 1));
}

/* Ein Klick ins Notenbild; target: der getroffene Ton oder null */
export function picked(target) {
  if (tool !== 'change') return;
  note = target && target.voice > 0 ? target : null;
  showChange();
  decorate();
}

const tonesOf = voice => soundingNotes(shown().layout).filter(tone => tone.voice === voice);

function choose(voice, tone) {
  if (tone) { note = { voice, start: tone.step }; player.preview(tone.midi); showChange(); decorate(); }
}

function neighbour(direction) {
  const tones = tonesOf(note.voice);
  choose(note.voice, tones[tones.findIndex(tone => tone.step === note.start) + direction]);
}

/* Der Ton einer Stimme, der beim gewählten oder an der Stelle der Wiedergabe klingt */
function pickVoice(voice) {
  const step = note ? note.start : player.now();
  choose(voice, tonesOf(voice).find(tone => tone.step + tone.len > step));
}

/* Verschiebt den gewählten Ton um eine Stufe oder einen Halbton. */
function move(by, chromatic) {
  work = work.then(async () => {
    if (!note) return;
    const { voice, start } = note;
    try {
      const answer = await api('/api/move', { ...address(), setting: shown().setting, voice, step: start, by, chromatic });
      const entry = draft();
      entry.past.push(entry.setting);
      entry.setting = answer.setting;
      keepInMind(own());
      note = { voice, start: answer.step };
      await reload(entry.label);
      const tone = tonesOf(voice).find(({ step }) => step === answer.step);
      if (tone) player.preview(tone.midi);
    } catch (error) { $('note-says').textContent = error.message; }
  });
}

function undo() {
  work = work.then(async () => {
    const entry = entryOf(shown());
    if (!entry || entry.place || !entry.past.length) return;
    entry.setting = entry.past.pop();
    keepInMind(own());
    await reload(entry.label);
  });
}

/* Verwirft die gezeigte Fassung; danach steht der nächste Vorschlag da oder das, woraus sie entstanden ist. */
async function discard() {
  const { label, root, place } = entryOf(shown());
  const rest = own().filter(entry => entry.label !== label), next = place && rest.find(entry => entry.place);
  keepInMind(rest);
  await reload(next ? next.label : place && numberOf(place.from) >= 0 ? place.from : root);
}

async function save() {
  const entry = entryOf(shown()), stop = clock($('unsaved-time'));
  $('store').disabled = true;
  $('unsaved-says').textContent = 'Schreibt Noten und Klang.';
  try {
    const answer = await api('/api/save', { ...address(), setting: entry.setting, root: entry.root });
    keepInMind(own().filter(other => other !== entry && !(entry.place && other.place)));
    const seconds = stop();
    await host.saved();
    await host.open(answer.dir, answer.name, answer.label);
    $('unsaved-says').textContent = `Gesichert als ${answer.label} in output/${answer.dir}, nach ${duration(seconds)}. Der alte Lauf ist unverändert.`;
    $('unsaved').hidden = false;
  } catch (error) { stop(); $('unsaved-says').textContent = error.message; }
  $('store').disabled = false;
}

// ====== NEU SCHREIBEN ======

let writing = false;
const sameAsMarked = entry => !!(entry && entry.place && marked && entry.place.start === marked[0] && entry.place.stop === marked[1]);

/* Lässt die markierten Schläge der gezeigten Fassung neu schreiben. Steht dort schon ein Vorschlag für dieselbe Stelle,
   kommen weitere dazu, die auch anders sind als die gehörten. */
async function rewrite() {
  const [start, stop] = marked;
  const ideas = own().filter(entry => entry.place), idea = entryOf(shown());
  const more = sameAsMarked(idea);
  writing = true;
  $('rewrite-says').textContent = '';
  if (idea && idea.place && !more) await reload(draft().label);       // An ihm geht es weiter, also bleibt er
  const from = more ? idea.place.from : shown().label;
  const base = own().find(entry => entry.label === from) || host.setting().versions[numberOf(from)];
  showChange();
  try {
    host.follow(await api('/api/rewrite', { ...address(), setting: base.setting, root: base.root || base.label, from, start, stop,
      first: more ? 1 + Math.max(...ideas.map(entry => entry.place.search)) : 1, known: more ? ideas.map(entry => entry.setting) : [] }));
  } catch (error) { writing = false; showChange(); $('rewrite-says').textContent = error.message; }
}

/* Der Stand des Auftrags; fertige Fassungen kommen als Vorschläge zum Satz. */
export async function progress(update) {
  const { state, about, result } = update;
  if (!writing && state !== 'running') return;       // vor dem Laden der Seite schon fertig
  writing = state === 'running';
  $('rewrite-time').textContent = !writing ? '' : duration(Math.floor(update.seconds)) +
    (update.rest === null ? '' : update.rest < 1 ? ', gleich fertig' : `, noch etwa ${roughly(update.rest)}`);
  const last = update.lines.filter(text => text.trim() && !text.startsWith('(beendet')).pop();
  $('rewrite-says').textContent = {
    running: update.started || about.warm ? `Schreibt Fassung ${update.started || 1} von ${update.versions}.` : `Lädt das Modell ${about.model.replace(/^models\//, '')}.`,
    cancelled: 'Abgebrochen.', failed: `Das ging nicht: ${last || 'Das Programm hat sich beendet.'}`, done: '' }[state];
  showChange();
  if (state !== 'done') return;
  const before = own(about.dir, about.name), here = host.setting();
  const ideas = before.filter(entry => entry.place);
  const more = ideas.length > 0 && ['from', 'start', 'stop'].every(key => ideas[0].place[key] === about[key]);
  const first = more ? ideas.length + 1 : 1;
  if (result.length) {
    keepInMind([...before.filter(entry => more || !entry.place), ...result.map(([search, setting], i) => ({ label: `Vorschlag ${first + i}`,
      setting, root: about.root, past: [], place: { from: about.from, start: about.start, stop: about.stop, search } }))], about);
  }
  const count = { 0: 'Keine neue Fassung', 1: 'Nur eine Fassung', [update.versions]: `${update.versions} Fassungen` }[result.length] || `Nur ${result.length} Fassungen`;
  $('rewrite-says').textContent = `${count} nach ${duration(update.seconds)}.` + (result.length === update.versions ? ''
    : ' Mehr passt hier nicht, ohne öfter gegen die Regeln zu verstoßen. Wer mehr Schläge markiert, bekommt mehr Auswahl.');
  if (result.length && here && here.dir === about.dir && here.name === about.name) await reload(`Vorschlag ${first}`);
}

function showChange() {
  if (tool !== 'change') return;
  const entry = entryOf(shown()), change = shown().change;
  $('rewrite').disabled = !marked || writing;
  $('rewrite').textContent = sameAsMarked(entry) ? 'Weitere Fassungen' : 'Neu schreiben';
  $('rewrite-cancel').hidden = !writing;
  $('rewrite-hint').hidden = !!marked;
  $('note-moves').hidden = !note;
  $('note-says').textContent = note ? `${VOICE_NAMES[note.voice]}, ${placeName(shown().layout, note.start)}`
    : 'Von Hand: Klick auf einen Ton von Alt, Tenor oder Bass, oder wähl ihn mit den Tasten A, T und B. Die Pfeiltasten verschieben ihn.';
  $('unsaved').hidden = !change;
  $('unsaved-time').textContent = '';
  $('unsaved-buttons').hidden = !entry;
  if (!change) return;
  const list = events => [...events].sort((a, b) => b[3] - a[3]).map(([, rule, where, grave]) =>
    `<span${grave ? ' class="grave"' : ''}>${escape(rule.replaceAll('_', ' '))} (${escape(where)})</span>`).join(', ');
  $('unsaved-says').innerHTML = `<b>${escape(shown().label)}</b> gegenüber ${escape(change.root)}: ` + (change.places.length
    ? `anders in ${escape(change.places.map(([, , where]) => where).join('; '))}. ` : 'unverändert. ') +
    (change.new.length ? `Neue Regelereignisse: ${list(change.new)}. ` : change.places.length ? 'Keine neuen Regelereignisse. ' : '') +
    (change.gone.length ? `Weggefallen: ${change.gone.map(([, rule, where]) => escape(`${rule.replaceAll('_', ' ')} (${where})`)).join(', ')}.` : '');
  if (!entry) return;
  $('unsaved-keep').hidden = !entry.place;
  $('unsaved-undo').hidden = !!entry.place;
  $('unsaved-undo').disabled = !entry.past.length;
  $('unsaved-turns').disabled = !change.places.length;
}

/* Was eine ungesicherte Fassung an ernsten Regelereignissen mitbringt, Parallelen etwa, steht immer über den Noten. */
export const fresh = (step, rule) => !!shown().unsaved && shown().change.new.some(([at, name, , grave]) => grave && at === step && name === rule);

// ====== VERGLEICHEN ======

/* Wer zur gezeigten Fassung passt: die, aus der sie entstanden ist, sonst dieselbe wie vorher. Zwei ganze Fassungen
   unterscheiden sich fast überall; dort zählen zuerst nur andere Klänge. */
function showPartners() {
  const { versions } = host.setting(), entry = entryOf(shown());
  const before = $('compare-with').value === shown().label && found ? found.labels[0] : $('compare-with').value;
  const others = versions.filter(version => version !== shown()).map(version => version.label);
  $('compare-with').replaceChildren(...others.map(label => option(label, label)));
  const wanted = entry ? (entry.place && others.includes(entry.place.from) ? entry.place.from : entry.root) : before;
  $('compare-with').value = others.includes(wanted) ? wanted : others[0];
  showChords();
}

function showChords() {
  const other = host.setting().versions[numberOf($('compare-with').value)];
  $('compare-chords').checked = !shown().change && !(other && other.change);
}

async function compare() {
  const number = ++request, [first, second] = [shown().label, $('compare-with').value];
  const other = host.setting().versions[numberOf(second)];
  found = null;
  decorate();
  $('places').replaceChildren();
  if (!other) { $('place-says').textContent = 'Es gibt nur diese eine Fassung.'; return; }
  let answer;
  try { answer = await api('/api/compare', { ...address(), setting: shown().setting, other: other.setting, chords: $('compare-chords').checked }); }
  catch (error) { $('place-says').textContent = error.message; return; }
  if (number !== request) return;
  found = { labels: [first, second], ...answer, at: null };
  $('places').replaceChildren(...found.places.map((place, i) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = place.where;
    button.onclick = () => hear(i);
    return button;
  }));
  const chords = $('compare-chords').checked ? 'mit anderen Klängen' : 'mit anderen Tönen';
  $('place-says').textContent = found.places.length
    ? `${found.places.length === 1 ? 'Eine Stelle' : `${found.places.length} Stellen`} ${chords}. Ein Klick spielt eine davon abwechselnd in beiden Fassungen.`
    : `Keine Stelle ${chords}.`;
  decorate();
}

/* Spielt eine Stelle abwechselnd in zwei Fassungen, zuerst in der gezeigten. */
function takeTurns(start, stop, first, second) {
  const { layout } = shown(), [begin] = layout.lines.findLast(([from]) => from <= start) || [0];
  $('mp3').pause();
  let now = first;
  player.repeat(Math.max(begin, start - LEAD), Math.min(totalSteps(layout), stop + TAIL), () => {
    now = now === first ? second : first;
    host.show(numberOf(now));
  });
}

const endTurns = () => { if (player.loop) player.pause(); };

function hear(at) {
  const { start, stop } = found.places[at];
  found.at = at;
  settled = true;
  if (shown().label !== found.labels[0]) host.show(numberOf(found.labels[0]));
  takeTurns(start, stop, ...found.labels);
  settled = false;
  sayPlace();
  decorate();
}

/* Was an der gewählten Stelle anders ist, und welche Fassung gerade klingt */
export function sayPlace() {
  if (tool !== 'compare' || !found || found.at === null) return;
  const { where, text } = found.places[found.at];
  [...$('places').children].forEach((button, i) => button.setAttribute('aria-pressed', i === found.at));
  $('place-says').innerHTML = `${escape(where)}, ${escape(found.labels[0])} statt ${escape(found.labels[1])}: <b>${escape(text)}</b>.` +
    (player.loop ? ` Es klingt: ${escape(shown().label)}.` : '');
}

// ====== ANZEIGE ======

function use(name) {
  tool = name;
  endTurns();
  for (const [other, button] of [['compare', 'tool-compare'], ['change', 'tool-change']]) {
    $(button).setAttribute('aria-pressed', other === tool);
    $(other).hidden = other !== tool;
  }
  $('bench').hidden = !tool;
  if (!tool || !host.setting()) return decorate();
  if (tool === 'compare') { showPartners(); compare(); } else { showChange(); decorate(); }
}

/* Was die Werkbank im Notenbild der gezeigten Fassung hervorhebt */
export function decorate() {
  const score = host.score();
  if (!score) return;
  const places = tool !== 'compare' || !found ? [] : found.at === null ? found.places : [found.places[found.at]];
  score.mark(...(tool === 'change' && marked ? marked : places.length === 1 ? [places[0].start, places[0].stop] : []));
  score.differ(tool === 'compare' && found
    ? found.notes[Math.max(0, found.labels.indexOf(shown().label))].filter(([, step]) => places.some(({ start, stop }) => start <= step && step < stop))
    : tool === 'change' && shown().change ? shown().change.notes : []);
  score.select(tool === 'change' && note ? note.start : null, note ? note.start + 1 : null, note ? note.voice : null);
}

/* Ein Satz ist geöffnet: other sagt, ob es ein anderer ist als vorher. */
export function opened(other) {
  const { beats, versions: [{ layout }] } = host.setting();
  if (other) { marked = note = found = null; $('rewrite-says').textContent = ''; }
  const names = beats.slice(0, -1).map(beat => placeName(layout, beat));
  $('mark-from').replaceChildren(option('', '–'), ...names.map((name, i) => option(beats[i], name)));
  $('mark-to').replaceChildren(option('', '–'), ...names.map((name, i) => option(beats[i + 1], name)));
  if (marked) { [$('mark-from').value, $('mark-to').value] = marked; }
}

/* Eine andere Fassung steht im Notenbild. */
export function versionShown() {
  if (tool === 'compare') { if (player.loop || settled) sayPlace(); else { showPartners(); compare(); } }
  if (tool === 'change') { if (note && !tonesOf(note.voice).some(tone => tone.step === note.start)) note = null; showChange(); }
}

/* Tasten der Werkbank; Returns: ob sie eine war */
export function key(event) {
  const control = event.ctrlKey || event.metaKey;
  const actions = tool === 'change' ? { ...(note && !control && {
    ArrowUp: () => move(1, event.shiftKey), ArrowDown: () => move(-1, event.shiftKey),
    ArrowLeft: () => neighbour(-1), ArrowRight: () => neighbour(1) }),
    ...(control ? { z: undo } : { a: () => pickVoice(1), t: () => pickVoice(2), b: () => pickVoice(3) }), ...((note || marked) && { Escape: () => { note = null; mark(null); } }) }
    : tool === 'compare' && found && found.at !== null && !control ? {
      ArrowLeft: () => hear(Math.max(0, found.at - 1)), ArrowRight: () => hear(Math.min(found.places.length - 1, found.at + 1)) } : {};
  const action = actions[event.key];
  if (action) { event.preventDefault(); action(); }
  return !!action;
}

export function bind(given) {
  host = given;
  $('tool-compare').onclick = () => use(tool === 'compare' ? null : 'compare');
  $('tool-change').onclick = () => use(tool === 'change' ? null : 'change');
  $('compare-with').onchange = () => { endTurns(); showChords(); compare(); };
  $('compare-chords').onchange = () => { endTurns(); compare(); };
  const choose = () => {
    const beats = host.setting().beats, from = $('mark-from').value, to = $('mark-to').value;
    if (from === '' && to === '') return mark(null);
    const begin = from === '' ? beats[beats.indexOf(Number(to)) - 1] : Number(from);
    mark(begin, Number(to) > begin ? Number(to) : beats[beats.indexOf(begin) + 1]);
  };
  $('mark-from').onchange = $('mark-to').onchange = choose;
  $('rewrite').onclick = rewrite;
  $('rewrite-cancel').onclick = () => api('/api/cancel', {});
  $('note-moves').onclick = event => {
    const button = event.target.closest('[data-by]');
    if (button) move(Number(button.dataset.by), button.dataset.chromatic === '');
  };
  $('unsaved-turns').onclick = () => {
    const entry = entryOf(shown()), places = shown().change.places;
    const [start, stop] = entry.place ? [entry.place.start, entry.place.stop] : [places[0][0], places[places.length - 1][1]];
    takeTurns(start, stop, entry.label, entry.place && numberOf(entry.place.from) >= 0 ? entry.place.from : entry.root);
  };
  $('unsaved-keep').onclick = () => reload(draft().label);
  $('unsaved-undo').onclick = undo;
  $('unsaved-drop').onclick = discard;
  $('store').onclick = save;
}
