/* Oberfläche: Editor der Melodie, Läufe, Ansicht der fertigen Sätze. Alles Musikalische rechnet gui.py.
   Vergleichen und Ändern fertiger Sätze steht in workbench.js. */

import { GLYPHS } from './glyphs.js';
import { Picker } from './picker.js';
import { $, api, clock, duration, option, placeName, player, roughly, VOICES } from './page.js';
import { Player } from './player.js';
import { escape, renderScore, signatureAlter, soundingNotes, totalSteps } from './score.js';
import * as bench from './workbench.js';

const LENGTHS = [[1, 'Sechzehntel (3)'], [2, 'Achtel (4)'], [3, 'punktierte Achtel'], [4, 'Viertel (5)'], [6, 'punktierte Viertel'],
  [8, 'Halbe (6)'], [12, 'punktierte Halbe'], [16, 'Ganze (7)']];
const UPBEATS = { 0: 'keiner', 1: 'Sechzehntel', 2: 'Achtel', 4: 'Viertel', 6: 'Viertel punktiert', 8: 'Halbe', 12: 'Halbe punktiert' };
const LETTERS = { c: 0, d: 1, e: 2, f: 3, g: 4, a: 5, h: 6 };
const CLASSES = [0, 2, 4, 5, 7, 9, 11];

let info = null;                 // /api/info
let view = 'melody';

// ====== MELODIE ======

const emptyMelody = () => ({ title: '', author: '', meter: '4/4', upbeat: 0, key: '', notes: [], repeats: [], text: ['', ''], bars: null });
let melody = emptyMelody();
let selected = -1;               // Nummer des gewählten Tons oder der Pause in melody.notes; -1: vor dem ersten
let length = 4;                  // Notenwert der nächsten Eingabe
let past = [], future = [];
let checked = null;              // Antwort auf /api/check zum jetzigen Stand, null solange sie aussteht
let shownView = null;            // Notenbild im Editor
let editorScore = null;
let importNotes = [];            // Hinweise der zuletzt gelesenen Datei
let importError = null;
let checkNumber = 0;

const startOf = index => melody.notes.slice(0, index).reduce((sum, note) => sum + note.len, 0);
const soundsBefore = index => melody.notes.slice(0, index).filter(note => note.midi !== null).length;

function adopt(state) {
  const fresh = { ...emptyMelody(), ...state };
  fresh.text = [0, 1].map(row => (state.text || [])[row] || '');
  return fresh;
}

/* Jede Änderung läuft hier durch: Stand merken, ändern, prüfen lassen. Fertig ist sie, wenn die Noten gezeichnet sind. */
function edit(change) {
  past.push(JSON.stringify([melody, selected]));
  if (past.length > 300) past.shift();
  future = [];
  change();
  return afterChange();
}

function travel(from, to) {
  if (!from.length) return;
  to.push(JSON.stringify([melody, selected]));
  [melody, selected] = JSON.parse(from.pop());
  afterChange();
}

function afterChange() {
  selected = Math.max(-1, Math.min(selected, melody.notes.length - 1));
  try { localStorage.setItem('melody', JSON.stringify(melody)); } catch { /* dann eben nicht über das Neuladen hinweg */ }
  showFields();
  forgetSheet();
  return checkMelody();
}

async function checkMelody() {
  const number = ++checkNumber;
  checked = null;
  awaitHarmony();
  showRunState();
  let answer;
  try {
    answer = await api('/api/check', { state: melody, model: $('model').value });
  } catch (error) {
    answer = { layout: null, error: error.message, notes: [] };
  }
  if (number !== checkNumber) return;      // inzwischen hat sich die Melodie wieder geändert
  checked = answer;
  if (answer.layout || !melody.notes.some(note => note.midi !== null)) shownView = answer.layout;
  drawEditor();
  showMessages();
  showRunState();
}

function drawEditor() {
  $('editor-empty').hidden = melody.notes.length > 0;
  if (!shownView) { $('editor-score').replaceChildren(); editorScore = null; }
  else {
    const analysed = harmony?.layout && $('harmony').open && $('harmony-shown').checked;
    editorScore = renderScore($('editor-score'), analysed ? harmony.layout : shownView, { zoom: 1, label: `Melodie ${melody.title}`,
      onPick: pickNote, chords: analysed, degrees: analysed });
    showSelection();
  }
  if (view === 'melody') loadPlayer(shownView);
}

function pickNote(step, behind) {
  let at = 0;
  selected = behind ? melody.notes.length - 1 : melody.notes.findIndex(note => (at += note.len) > step);
  showSelection();
  if (!player.playing) player.seek(startOf(Math.max(0, selected)));
}

function showSelection() {
  const note = melody.notes[selected];
  if (editorScore) note ? editorScore.select(startOf(selected), startOf(selected) + note.len) : editorScore.select(null);
  const value = note ? note.len : length;
  for (const button of $('lengths').children) button.setAttribute('aria-pressed', Number(button.dataset.len) === value);
  $('fermata').setAttribute('aria-pressed', !!(note && note.fermata));
  $('fermata').disabled = $('repeat-here').disabled = !note || note.midi === null;
  $('up').disabled = $('down').disabled = !note || note.midi === null;
  $('remove').disabled = !note;
  $('undo').disabled = !past.length;
  $('redo').disabled = !future.length;
  showKept();
}

function showMessages() {
  const out = [];
  const add = (text, error, transpose) => {
    const p = document.createElement('p');
    p.textContent = text;
    if (error) p.className = 'error';
    if (transpose) {
      const button = document.createElement('button');
      button.type = 'button';
      button.textContent = `Um ${transpose > 0 ? '+' : '−'}${Math.abs(transpose)} Halbtöne versetzen`;
      button.onclick = () => transposeAll(transpose);
      p.append(button);
    }
    out.push(p);
  };
  if (importError) add(importError, true);
  importNotes.forEach(text => add(text));
  if (checked && melody.notes.length) {
    if (checked.error) add(checked.error, true, checked.transpose);
    // Der Vorschlag gehört zu dem Hinweis, der ihn macht: dem über die Lage der Melodie.
    checked.notes.forEach(text => add(text, false, /Halbtöne\)\./.test(text) ? checked.transpose : null));
  }
  $('messages').replaceChildren(...out);
}

// ------ Harmonische Analyse ------

let harmony = null;              // Antwort auf /api/harmony zum jetzigen Stand, null solange sie aussteht
let harmonyTimer;

/* Fragt nach der Analyse, sobald die Melodie einen Augenblick lang bleibt, wie sie ist. */
function awaitHarmony() {
  clearTimeout(harmonyTimer);
  harmony = null;
  $('harmony').hidden = !melody.notes.some(note => note.midi !== null);
  if (!$('harmony').hidden && ($('harmony').open || accompanied())) harmonyTimer = setTimeout(loadHarmony, 250);
}

/* Die Klänge der Analyse zum Mitspielen, die Melodie bleibt im Vordergrund. */
const accompanied = () => pressed('with-harmony');
const accompaniment = () => !accompanied() || !harmony ? [] : harmony.sound.flatMap(([step, len, tones]) =>
  tones.map((midi, i) => ({ step, len, midi, voice: 3 - i, level: 0.5 })));

async function loadHarmony() {
  const number = checkNumber, begun = performance.now();
  $('harmony-about').textContent = 'Rechnet …';
  let answer;
  try { answer = await api('/api/harmony', { state: melody, model: $('model').value }); }
  catch (error) { answer = { layout: null, sound: [], lines: [], about: error.message }; }
  if (number !== checkNumber) return;             // inzwischen hat sich die Melodie wieder geändert
  harmony = answer;
  $('harmony-about').textContent = answer.about + (answer.layout ? ` Gerechnet in ${duration((performance.now() - begun) / 1000)}.` : '');
  $('harmony-lines').innerHTML = '<thead><tr><th>Zeile</th><th>Schlusston</th><th>Bach schlösse wohl</th><th>Anteil</th><th>sonst</th><th>der Satz soll schließen auf</th></tr></thead><tbody>' +
    answer.lines.map(row => `<tr><td><button type="button" data-line="${row.line}">${row.line + 1}${row.text ? '  ' + escape(row.text) : ''}</button></td>` +
      `<td>${escape(row.tone)}</td><td class="ending">${escape(row.ending)}</td><td>${row.share} %</td><td class="ending">${escape(row.others)}</td>` +
      `<td>${closeChoice(row)}</td></tr>`).join('') + '</tbody>';
  drawEditor();
}

/* Die Auswahl des Schlussklangs einer Zeile: die sechs Dreiklänge, in denen ihr Schlusston vorkommt. */
const closeChoice = row => `<select data-close="${row.line}" aria-label="Schlussklang der Zeile ${row.line + 1}"><option value="">frei</option>` +
  row.choices.map(({ close, name, degree, share }) => `<option value="${close}"${String(close) === String(row.close) ? ' selected' : ''}>` +
    `${escape(name)}  (${escape(degree)}, ${share} %)</option>`).join('') + '</select>';

/* Der gewählte Klang steht beim letzten Ton seiner Zeile: Er wandert mit ihm und verschwindet mit ihm. */
function closingNotes() {
  const sounding = melody.notes.filter(note => note.midi !== null);
  return sounding.filter((note, index) => note.fermata || index === sounding.length - 1);
}

const chosenCloses = () => closingNotes().filter(note => note.close).length;

function fitClose(note) {
  if (!note.close) return;
  const [root, third] = note.close, step = ((note.midi - root) % 12 + 12) % 12;
  if (![0, third === 'M' ? 4 : 3, 7].includes(step)) delete note.close;
}

function bindHarmony() {
  $('harmony').open = localStorage.getItem('harmony') !== 'zu';
  $('harmony').addEventListener('toggle', () => {
    localStorage.setItem('harmony', $('harmony').open ? 'auf' : 'zu');
    if ($('harmony').open && !harmony) awaitHarmony(); else drawEditor();
  });
  $('harmony-shown').onchange = drawEditor;
  rememberSwitch('with-harmony', () => { if (accompanied() && !harmony) awaitHarmony(); else drawEditor(); });
  $('harmony-lines').addEventListener('click', event => {
    const button = event.target.closest('[data-line]');
    if (button) player.seek(harmony.layout.lines[button.dataset.line][0]);
  });
  $('harmony-lines').addEventListener('change', event => {
    const note = closingNotes()[event.target.dataset.close], [root, third] = event.target.value.split(',');
    edit(() => { if (third) note.close = [Number(root), third]; else delete note.close; });
  });
}

// ------ Eingabe ------

function shiftForInsert(onset) {
  melody.repeats = melody.repeats.map(([a, b]) => onset <= a ? [a + 1, b + 1] : onset <= b ? [a, b + 1] : [a, b]);
  melody.text = melody.text.map(row => {
    const words = row.split(/\s+/).filter(Boolean);
    if (onset < words.length) words.splice(onset, 0, '_');
    return onset < words.length ? words.join(' ') : row;
  });
}

function shiftForRemoval(onset) {
  melody.repeats = melody.repeats.map(([a, b]) => onset < a ? [a - 1, b - 1] : onset <= b ? [a, b - 1] : [a, b]).filter(([a, b]) => a <= b);
  melody.text = melody.text.map(row => {
    const words = row.split(/\s+/).filter(Boolean);
    if (onset >= words.length) return row;
    words.splice(onset, 1);
    return words.join(' ');
  });
}

function insert(midi) {
  edit(() => {
    const index = selected + 1;
    if (midi !== null) shiftForInsert(soundsBefore(index));
    melody.notes.splice(index, 0, { midi, len: length, fermata: false });
    melody.bars = null;
    selected = index;
  });
  if (midi !== null) player.preview(midi);
}

function insertLetter(letter) {
  let pitch = letter === 'b' ? 10 : CLASSES[LETTERS[letter]];
  // Mit gewählter Tonart gilt ihre Vorzeichnung, wie auf dem Papier; h und b heißen immer, was sie sagen.
  if (melody.key && shownView && letter !== 'b' && letter !== 'h') pitch += signatureAlter(LETTERS[letter], shownView.signature);
  const before = melody.notes.slice(0, selected + 1).reverse().find(note => note.midi !== null);
  const near = before ? before.midi : 69;
  let midi = near + ((pitch - near) % 12 + 12) % 12;
  if (midi - near > 6) midi -= 12;
  insert(midi);
}

function setLength(value) {
  length = value;
  const note = melody.notes[selected];
  if (note && note.len !== value) edit(() => { note.len = value; melody.bars = null; });
  else showSelection();
}

function dotted() {
  const value = melody.notes[selected] ? melody.notes[selected].len : length;
  const next = value % 3 === 0 ? value / 3 * 2 : value * 1.5;
  if (LENGTHS.some(([len]) => len === next)) setLength(next);
}

function toggleFermata() {
  const note = melody.notes[selected];
  if (note && note.midi !== null) edit(() => {
    note.fermata = !note.fermata;
    if (!note.fermata) delete note.close;
  });
}

function remove() {
  if (selected < 0) return;
  edit(() => {
    if (melody.notes[selected].midi !== null) shiftForRemoval(soundsBefore(selected));
    melody.notes.splice(selected, 1);
    melody.bars = null;
    selected = selected > 0 || !melody.notes.length ? selected - 1 : 0;
  });
}

function move(interval) {
  const note = melody.notes[selected];
  if (!note || note.midi === null || note.midi + interval < 48 || note.midi + interval > 96) return;
  edit(() => { note.midi += interval; fitClose(note); });
  player.preview(note.midi);
}

function choose(index) {
  if (!melody.notes.length) return;
  selected = Math.max(-1, Math.min(melody.notes.length - 1, index));
  showSelection();
  if (!player.playing) player.seek(startOf(Math.max(0, selected)));
}

function transposeAll(interval) {
  const pitches = melody.notes.filter(note => note.midi !== null).map(note => note.midi + interval);
  if (!pitches.length || Math.min(...pitches) < 36 || Math.max(...pitches) > 100) return;
  edit(() => {
    melody.notes.forEach(note => {
      if (note.midi !== null) note.midi += interval;
      if (note.close) note.close = [((note.close[0] + interval) % 12 + 12) % 12, note.close[1]];
    });
    if (melody.key) {
      const group = info.keys.find(({ mode }) => melody.key.endsWith(':' + mode));
      const at = group.keys.findIndex(([token]) => token === melody.key);
      melody.key = group.keys[((at + interval) % 12 + 12) % 12][0];
    }
  });
}

// ------ Felder ------

const repeatsText = () => melody.repeats.map(([a, b]) => `${a + 1}-${b + 1}`).join(', ');

function barLength(meter) { const [count, unit] = meter.split('/').map(Number); return 16 * count / unit; }

function showFields() {
  const put = (id, value) => { if ($(id).value !== value) $(id).value = value; };
  put('title', melody.title);
  put('author', melody.author);
  if (![...$('key').options].some(item => item.value === melody.key)) $('key').append(option(melody.key, melody.key));
  put('key', melody.key);
  if (![...$('meter').options].some(item => item.value === melody.meter)) $('meter').append(option(melody.meter, melody.meter));
  put('meter', melody.meter);
  const bar = barLength(melody.meter);
  const values = [...new Set([...Object.keys(UPBEATS).map(Number), melody.upbeat])].filter(value => value < bar).sort((a, b) => a - b);
  $('upbeat').replaceChildren(...values.map(value => option(value, UPBEATS[value] || `${value} Sechzehntel`)));
  $('upbeat').value = melody.upbeat;
  put('repeats', repeatsText());
  put('text0', melody.text[0]);
  put('text1', melody.text[1]);
  showSelection();
}

function readRepeats() {
  const text = $('repeats').value.trim();
  if (!text || /^keine$/i.test(text)) return [];
  const spans = text.split(',').map(part => /^\s*(\d+)\s*[-–]\s*(\d+)\s*$/.exec(part));
  return spans.every(Boolean) ? spans.map(([, a, b]) => [a - 1, b - 1]) : null;
}

function bindFields() {
  const bind = (id, apply) => $(id).addEventListener('change', () => edit(() => apply($(id).value)));
  bind('title', value => { melody.title = value; });
  bind('author', value => { melody.author = value; });
  bind('key', value => { melody.key = value; });
  bind('meter', value => { melody.meter = value; melody.upbeat = Math.min(melody.upbeat, barLength(value) - 1); melody.bars = null; });
  bind('upbeat', value => { melody.upbeat = Number(value); melody.bars = null; });
  bind('text0', value => { melody.text[0] = value; });
  bind('text1', value => { melody.text[1] = value; });
  $('repeats').addEventListener('change', () => {
    const spans = readRepeats();
    $('repeats').setCustomValidity(spans ? '' : 'Erwartet werden Töne von-bis, etwa 1-14.');
    if (spans) edit(() => { melody.repeats = spans; }); else $('repeats').reportValidity();
  });
  $('repeats').addEventListener('input', () => $('repeats').setCustomValidity(''));
  $('repeat-here').onclick = () => {
    const last = soundsBefore(selected);
    const before = melody.repeats.filter(([, b]) => b < last);
    edit(() => { melody.repeats = [...before, [before.length ? before[before.length - 1][1] + 1 : 0, last]]; });
  };
  $('lower').onclick = () => transposeAll(-1);
  $('higher').onclick = () => transposeAll(1);
  $('fields').addEventListener('submit', event => event.preventDefault());
}

function noteIcon(len) {
  const head = len >= 16 ? 'head1' : len >= 8 ? 'head2' : 'head4', wide = len >= 16 ? 19.6 : 13;
  const flag = len < 4 ? `<path d="${GLYPHS[len === 1 ? 'flagUp16' : 'flagUp8'].path}" transform="translate(12.4 -33)"/>` : '';
  const stem = len < 16 ? '<path d="M12.4 -1V-33" stroke="currentColor" stroke-width="1.6"/>' : '';
  const dot = len % 3 === 0 ? `<circle cx="${wide + 7}" cy="0" r="2.6"/>` : '';
  return `<svg viewBox="-4 -38 34 48" aria-hidden="true"><path d="${GLYPHS[head].path}"/>${stem}${flag}${dot}</svg>`;
}

function buildEntry() {
  for (const [len, name] of LENGTHS) {
    const button = document.createElement('button');
    button.type = 'button';
    button.dataset.len = len;
    button.title = name;
    button.setAttribute('aria-label', name);
    button.innerHTML = noteIcon(len);
    button.onclick = () => setLength(len);
    $('lengths').append(button);
  }
  const names = ['c', 'cis', 'd', 'es', 'e', 'f', 'fis', 'g', 'gis', 'a', 'b', 'h'];
  let white = 0;
  for (let midi = 60; midi <= 81; midi++) {
    const button = document.createElement('button'), black = [1, 3, 6, 8, 10].includes(midi % 12);
    button.type = 'button';
    button.className = black ? 'black' : 'white';
    button.setAttribute('aria-label', names[midi % 12] + (midi >= 72 ? ' zweigestrichen' : ' eingestrichen'));
    button.tabIndex = -1;
    if (black) button.style.left = `${white * 23 - 8}px`;
    else { white++; button.textContent = names[midi % 12]; }
    button.onclick = () => insert(midi);
    $('piano').append(button);
  }
  // Mit der Maus geklickte Knöpfe behalten den Fokus nicht: Sonst löste die nächste Taste sie noch einmal aus.
  for (const area of [$('entry'), $('undo').parentElement, document.querySelector('footer')]) {
    area.addEventListener('mousedown', event => { if (event.target.closest('button')) event.preventDefault(); });
  }
  $('rest').onclick = () => insert(null);
  $('fermata').onclick = toggleFermata;
  $('remove').onclick = remove;
  $('up').onclick = () => move(1);
  $('down').onclick = () => move(-1);
  $('undo').onclick = () => travel(past, future);
  $('redo').onclick = () => travel(future, past);
}

document.addEventListener('keydown', event => {
  if (event.target.closest('input, textarea, select, audio, summary, a')) return;
  const onButton = event.target.closest('button');
  const key = event.key, control = event.ctrlKey || event.metaKey;
  const act = action => { event.preventDefault(); action(); };
  if (key === ' ' && !onButton && !control) return act(togglePlay);
  if (view === 'settings') {
    const number = Number(key);
    if (!setting || bench.key(event)) return;
    if (!control && !event.altKey && number >= 1 && number <= setting.versions.length) act(() => chooseVersion(number - 1));
    return;
  }
  if (control && key.toLowerCase() === 'z') return act(() => event.shiftKey ? travel(future, past) : travel(past, future));
  if (control && key.toLowerCase() === 'y') return act(() => travel(future, past));
  if (key === 'ArrowUp' || key === 'ArrowDown') return act(() => move((key === 'ArrowUp' ? 1 : -1) * (control ? 12 : 1)));
  if (control || event.altKey) return;
  if (key === 'ArrowLeft') return act(() => choose(selected - 1));
  if (key === 'ArrowRight') return act(() => choose(selected + 1));
  if (key === 'Home') return act(() => choose(0));
  if (key === 'End') return act(() => choose(melody.notes.length - 1));
  if (key === 'Delete' || key === 'Backspace') return act(remove);
  if (key === 'Enter' && !onButton) return act(toggleFermata);
  if (key === '0') return act(() => insert(null));
  if (key === '.' || key === ',') return act(dotted);
  if (/^[3-7]$/.test(key)) return act(() => setLength(2 ** (Number(key) - 3)));
  if (/^[a-h]$/i.test(key)) return act(() => insertLetter(key.toLowerCase()));
});

// ------ Dateien ------

let lastFile = null;

const toBase64 = file => new Promise((resolve, reject) => {
  const reader = new FileReader();
  reader.onload = () => resolve(reader.result.slice(reader.result.indexOf(',') + 1));
  reader.onerror = () => reject(reader.error);
  reader.readAsDataURL(file);
});

/* Eine andere Melodie in den Editor; at: der gewählte Ton, sonst der letzte. */
function takeOver(state, notes = [], at = Infinity) {
  importNotes = notes;
  importError = null;
  return edit(() => { melody = adopt(state); selected = Math.min(at, melody.notes.length - 1); });
}

async function readFile(file, part) {
  lastFile = file;
  try {
    const { state, notes } = await api('/api/import', { name: file.name, data: await toBase64(file), part: part || null });
    $('part-field').hidden = $('reread').hidden = !part && !notes.some(note => note.includes('Feld Stimme'));
    takeOver(state, notes);
  } catch (error) {
    importError = `${file.name}: ${error.message}`;
    importNotes = [];
    $('part-field').hidden = $('reread').hidden = !(error.part || part);
    showMessages();
  }
}

const plain = text => text.toLowerCase().replace(/’/g, "'");

let chorales = [], choralePicker = null;

async function loadChorales() {
  chorales = await api('/api/chorales?model=' + encodeURIComponent($('model').value));
  const unseen = chorales.filter(entry => !entry.training).length;
  $('chorale-about').textContent = `${unseen} von ${chorales.length} Chorälen sind nicht für das Training verwendet` +
    (info.models.length ? ` (Modell ${$('model').value.replace(/^models\//, '')}).` : '. Kein Modell vorhanden: Es gelten die Teilung aus config.py und die ohne MELODY_ALIGNMENT zusammen.');
  choralePicker.offer();
}

/* Eine Zahl sucht nach der Riemenschneider- und der BWV-Nummer, alles andere in der ganzen Zeile. */
function findChorales(typed) {
  const words = plain(typed).replace(/bwv\s*/g, 'bwv ');
  const fits = entry => /^\d+$/.test(words)
    ? String(entry.riemenschneider) === words || entry.bwv.split('.')[0] === words
    : plain(`${entry.title} bwv ${entry.bwv} ${entry.key}`).includes(words);
  return chorales.filter(entry => fits(entry) && !($('unseen-only').checked && entry.training));
}

async function pickChorale(entry) {
  try {
    const { state, notes } = await api(`/api/chorale?number=${entry.number}&model=${encodeURIComponent($('model').value)}`);
    takeOver(state, notes);
  } catch (error) { importError = error.message; showMessages(); return false; }
}

function bindChorales() {
  choralePicker = new Picker($('chorale-field'), { find: findChorales, pick: pickChorale,
    none: '<span></span><span>Kein Choral passt dazu.</span>',
    row: entry => `<span>${entry.riemenschneider}</span><span>${escape(entry.title)} <small>BWV ${escape(entry.bwv)}, ${escape(entry.key)}</small></span>` +
      (entry.training ? '' : '<span class="badge">nicht im Training</span>') });
  $('unseen-only').addEventListener('change', () => choralePicker.offer());
}

function bindFiles() {
  $('open').onclick = () => $('file').click();
  $('file').onchange = () => { if ($('file').files[0]) { $('part').value = ''; readFile($('file').files[0]); } $('file').value = ''; };
  $('reread').onclick = () => lastFile && readFile(lastFile, $('part').value.trim());
  $('part').addEventListener('keydown', event => { if (event.key === 'Enter') $('reread').click(); });
  info.examples.forEach(([name, title]) => $('example').append(option(name, title)));
  $('example').onchange = async () => {
    const name = $('example').value;
    $('example').value = '';                      // dieselbe Melodie lässt sich so noch einmal wählen
    $('example').blur();
    try { const { state, notes } = await api('/api/example?name=' + encodeURIComponent(name)); takeOver(state, notes); }
    catch (error) { importError = error.message; showMessages(); }
  };
  $('clear').onclick = () => { takeOver(emptyMelody()); };
  $('save').onclick = async () => {
    try {
      const { name, text } = await api('/api/text', { state: melody });
      const link = document.createElement('a');
      link.href = URL.createObjectURL(new Blob([text], { type: 'text/plain' }));
      link.download = name;
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 10000);
    } catch (error) { importError = error.message; showMessages(); }
  };
  $('make-sheet').onclick = $('sheet-all').onchange = makeSheet;
  const editor = $('melody');
  editor.addEventListener('dragover', event => { event.preventDefault(); $('editor').classList.add('drop'); });
  editor.addEventListener('dragleave', event => { if (!editor.contains(event.relatedTarget)) $('editor').classList.remove('drop'); });
  editor.addEventListener('drop', event => {
    event.preventDefault();
    $('editor').classList.remove('drop');
    if (event.dataTransfer.files[0]) { $('part').value = ''; readFile(event.dataTransfer.files[0]); }
  });
}

const FILE_NAMES = { pdf: 'PDF', mp3: 'MP3', mid: 'MIDI', mxl: 'MusicXML', ly: 'LilyPond' };
const outputUrl = path => '/output/' + path.split('/').map(encodeURIComponent).join('/');

/* Verweise auf die Dateien eines Laufs, {Art: Pfad unter output/} */
const fileLinks = files => Object.entries(files).map(([type, path]) =>
  `<a href="${escape(outputUrl(path))}" target="_blank" rel="noopener">${FILE_NAMES[type]}</a>`);

/* Die Melodie allein mit allen Strophen, die auf sie passen */
async function makeSheet() {
  const own = JSON.stringify(melody), stop = clock($('sheet-time'));
  $('make-sheet').disabled = $('sheet-all').disabled = true;
  $('sheet').hidden = false;
  $('sheet-progress').className = '';
  $('sheet-state').textContent = 'Setze das Liedblatt …';
  $('sheet-files').innerHTML = $('sheet-says').innerHTML = '';
  try {
    const { files, says, refused } = await api('/api/sheet', { state: melody, text: $('invent-text').value, all: $('sheet-all').checked });
    $('sheet-state').textContent = `Liedblatt gesetzt in ${duration(stop())}:`;
    $('sheet-files').innerHTML = fileLinks(files).join(' ');
    $('sheet-says').innerHTML = says.map(line => `<li>${escape(line)}</li>`).join('');
    $('sheet-all-field').hidden = !refused && !$('sheet-all').checked;
  } catch (error) {
    stop();
    $('sheet-progress').className = 'error';
    $('sheet-state').textContent = error.message;
  }
  $('make-sheet').disabled = $('sheet-all').disabled = false;
  if (JSON.stringify(melody) !== own) forgetSheet();      // inzwischen geändert
}

/* Ein Liedblatt gilt nur für die Melodie, wie sie war. */
function forgetSheet() {
  $('sheet').hidden = $('sheet-all-field').hidden = true;
  $('sheet-all').checked = false;
}

// ====== MELODIE ERFINDEN ======

const MODES = { major: 'Dur', minor: 'Moll', dorian: 'dorisch', phrygian: 'phrygisch', mixolydian: 'mixolydisch' };
const OPENINGS = 6;              // so viele Anfänge auf einmal
let inventNumber = 0;            // Nummer des letzten Vorschlags zu diesen Angaben und diesem Anfang
let begun = null;                // was daran schon feststand: {begin, keep}, so viele erste Zeilen einer Melodie, oder
                                 // {begin, line, rhythm}, alles außer dieser Zeile; null: nichts
let inventing = false;
let openings = [];               // [{number, state, layout, score}], die gezeigten
let openingNumber = 0;           // Nummer des letzten Anfangs zu diesen Angaben
let openingRun = 0;              // Wer Anfänge holt, hört auf, wenn sich diese Zahl ändert
const sampler = new Player();    // spielt die Anfänge
let sampled = null;              // der, der gerade klingt
let readingNumber = 0;

function showInventKeys() {
  const final = Math.max(0, $('invent-key').selectedIndex);
  const { keys } = info.keys.find(entry => entry.mode === $('invent-mode').value);
  $('invent-key').replaceChildren(...keys.map(([token, name]) => option(token, name)));
  $('invent-key').selectedIndex = final;
}

function showInventType() {
  const [, title, says] = info.melody_types.find(([name]) => name === $('invent-type').value);
  $('invent-says').textContent = `Typ „${title}“: ${says}.`;
}

/* Lässt die Verse lesen, die vertont werden; stress: [Vers, Wort, Silbe], deren Betonung umgelegt wird. */
async function readText(stress) {
  const number = ++readingNumber;
  let answer;
  try {
    answer = await api('/api/verses', { text: $('invent-text').value, type: $('invent-type').value,
      double: $('invent-double').checked, stress });
  }
  catch (error) { answer = { verses: [], reasons: [error.message] }; }
  if (number !== readingNumber) return;           // inzwischen hat sich der Text wieder geändert
  if (stress && answer.text !== undefined) $('invent-text').value = answer.text;
  $('verses').replaceChildren(...answer.verses.map((words, verse) => {
    const row = document.createElement('p');
    words.forEach(({ syllables, marks }, word) => {
      const group = document.createElement('span');
      group.append(...syllables.map((text, syllable) => {
        const button = document.createElement('button');
        button.type = 'button';
        button.textContent = text.replace(/_/g, ' ');
        button.setAttribute('aria-pressed', marks[syllable] === 2);
        button.onclick = async () => {
          await readText([verse, word, syllable]);
          $('verses').children[verse]?.children[word]?.children[syllable]?.focus();
        };
        return button;
      }));
      row.append(group, ' ');
    });
    return row;
  }));
  $('reading').hidden = !answer.verses.length && !answer.reasons.length;
  $('reasons').hidden = $('force-field').hidden = !answer.reasons.length;
  $('reasons').textContent = answer.reasons.length ? `Der Text eignet sich nicht für einen Choral. ${answer.reasons.join(' ')}` : '';
}

// ------ Texte aus dem Projekt ------

let songs = [], songPicker = null;

async function loadSongs() {
  const { groups, songs: found } = await api('/api/songs');
  songs = found;
  $('song').placeholder = `Aus ${songs.length} Texten wählen oder suchen: Titel, erster Vers, BWV-Nummer`;
  $('song-about').textContent = `${songs.filter(song => song.suited).length} von ${songs.length} Texten eignen sich für einen Choral. Die übrigen lassen sich mit „trotzdem vertonen“ versuchen.`;
  $('song-groups').replaceChildren(...['', ...groups].map(group => {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = group || 'alle';
    button.dataset.group = group;
    button.setAttribute('aria-pressed', !group);
    button.onclick = () => {
      [...$('song-groups').children].forEach(each => each.setAttribute('aria-pressed', each === button));
      songPicker.offer();
    };
    return button;
  }));
  songPicker.offer();
}

function findSongs(typed) {
  const words = plain(typed).split(/\s+/), group = $('song-groups').querySelector('[aria-pressed=true]')?.dataset.group;
  const text = song => plain(`${song.group} ${song.title} ${song.verse} ${song.source} ${song.scheme} ${song.mode}`);
  return songs.filter(song => (!group || song.group === group) && (song.suited || !$('suited-only').checked) &&
    words.every(word => text(song).includes(word)));
}

/* Der Text kommt mit seiner Lesart in das Textfeld; was die Felder zu einem anderen sagten, gilt nicht mehr. */
async function pickSong(entry) {
  try {
    const { title, text, mode } = await api(`/api/song?number=${entry.number}`);
    $('invent-text').value = text;
    $('invent-lines').value = '';
    $('invent-double').checked = $('invent-force').checked = false;
    if (mode) { $('invent-mode').value = mode; showInventKeys(); }
    freshWishes();
    sayInvented(`„${title}“ steht im Textfeld` + (mode ? `, der Modus steht auf ${MODES[mode]}.` : '.'));
    readText();
  } catch (error) { sayInvented(error.message, true); return false; }
}

function bindSongs() {
  songPicker = new Picker($('song-field'), { find: findSongs, pick: pickSong, none: '<span>Kein Text passt dazu.</span>',
    row: song => `<span>${escape(song.title)} <small>${[song.source, song.mode, song.scheme, `${song.stanzas} Strophe${song.stanzas === 1 ? '' : 'n'}`].filter(Boolean).map(escape).join(', ')}</small></span>` +
      (song.suited ? '' : '<span class="badge no">eignet sich nicht</span>') });
  $('suited-only').addEventListener('change', () => songPicker.offer());
}

// ------ Wünsche an Zeilen ------

const WISHES = { end: 'Schlusston', top: 'höchster Ton', bottom: 'tiefster Ton' };

function addWish() {
  const row = document.createElement('div'), line = document.createElement('input'), remove = document.createElement('button');
  const kind = document.createElement('select'), tone = document.createElement('select');
  row.className = 'row';
  Object.assign(line, { type: 'number', min: 1, max: 40, value: selectedLine() || 1 });
  kind.append(...Object.entries(WISHES).map(([name, title]) => option(name, title)));
  tone.append(option('', 'Ton wählen'), ...info.tones.map(([midi, name]) => option(midi, name)));
  kind.setAttribute('aria-label', 'Was');
  tone.setAttribute('aria-label', 'Ton');
  Object.assign(remove, { type: 'button', textContent: 'Entfernen', onclick: () => { row.remove(); countWishes(); freshWishes(); } });
  const label = document.createElement('label');
  label.append('Zeile', line);
  row.append(label, kind, tone, remove);
  $('line-wishes').append(row);
  line.focus();
}

/* [[Zeile, Name aus WISHES, MIDI-Nummer], ...]; ein Wunsch ohne Ton ist noch keiner. */
const lineWishes = () => [...$('line-wishes').children].map(row => [...row.querySelectorAll('input, select')].map(field => field.value))
  .filter(([line, , tone]) => line && tone);
const wishedRange = () => [$('range-low').value || null, $('range-high').value || null];

/* Auch zugeklappt soll zu sehen sein, dass Wünsche gelten. */
function countWishes() {
  const count = lineWishes().length + (wishedRange().some(Boolean) ? 1 : 0);
  $('wishes-count').textContent = count ? `: ${count} ${count === 1 ? 'gilt' : 'gelten'}` : '';
}

function bindWishes() {
  for (const id of ['range-low', 'range-high']) $(id).append(option('', 'frei'), ...info.tones.map(([midi, name]) => option(midi, name)));
  $('add-wish').onclick = addWish;
  $('wishes').addEventListener('change', countWishes);
}

/* Neue Angaben: Die Vorschläge zählen wieder von vorn. */
function freshWishes() {
  inventNumber = openingNumber = 0;
  openingRun++;
  sayInvented('');
}

// ------ Vorschläge ------

function sayInvented(text, error) {
  $('invent-progress').className = error ? 'error' : '';
  $('invent-state').textContent = text;
}

const compose = more => api(more.line ? '/api/renew' : '/api/compose', { key: $('invent-key').value, type: $('invent-type').value,
  meter: $('invent-meter').value, lines: $('invent-lines').value.trim(), text: $('invent-text').value,
  double: $('invent-double').checked, seed: $('invent-seed').value, force: $('invent-force').checked,
  wishes: lineWishes(), range: wishedRange(), model: $('model').value, ...more });

const keptLines = keep => keep === 1 ? 'Zeile 1' : `Zeilen 1 bis ${keep}`;

/* Ein Vorschlag in den Editor. start: wie begun. Steht darin dasselbe schon fest wie beim letzten Vorschlag, folgt der
   nächste zu diesem. */
async function invent(start, more) {
  if (inventing) return;
  const again = start && begun && inventNumber && standing(start) === standing(begun);
  const number = (start ? again : more) ? inventNumber + 1 : 1;
  if (again) start = begun;
  openingRun++;
  inventing = true;
  showKept();
  $('invent-start').disabled = $('invent-more').disabled = $('invent-openings').disabled = true;
  sayInvented(start?.line ? `Erfinde Zeile ${start.line} …` : start ? 'Erfinde den Rest …' : 'Erfinde eine Melodie …');
  const stop = clock($('invent-time'));
  try {
    const { state, notes, kept, first } = await compose({ number, ...start });
    inventNumber = number;
    begun = start;
    sayInvented(`Nr. ${number} steht im Editor, erfunden in ${duration(stop())}` + (start?.line ? `; neu ist nur Zeile ${start.line}.` :
      start ? `; ${keptLines(start.keep)} ${start.keep === 1 ? 'ist' : 'sind'} geblieben.` : '.'));
    takeOver(state, notes, first ?? (kept && kept - 1)).then(rollToNotes);
    if (first !== undefined && !player.playing) player.seek(startOf(first));       // Abspielen beginnt mit der neuen Zeile
  } catch (error) { stop(); sayInvented(error.message, true); }
  inventing = false;
  $('invent-start').disabled = $('invent-more').disabled = $('invent-openings').disabled = false;
  showKept();
}

/* Liegen die Noten unterhalb des Fensters, rollt die Seite zu ihnen. Die Knöpfe stehen dann ganz oben und bleiben dort,
   solange jemand „Noch eine“ drückt; sind zu viele Anfänge dazwischen, beginnt das Fenster mit den Noten. */
function rollToNotes() {
  const [editor, buttons] = [$('editor'), $('invent-start')].map(element => element.getBoundingClientRect());
  const room = innerHeight - document.querySelector('footer').offsetHeight;
  if (editor.bottom > room) scrollBy({ top: (editor.top - buttons.top < room / 2 ? buttons : editor).top - 12, behavior: 'smooth' });
}

/* Was schon feststeht und klingt, als Text zum Vergleichen */
function standing({ begin, keep, line, rhythm }) {
  let number = 1;
  const notes = begin.notes.filter(note => { const own = number; if (note.fermata) number++; return line ? own !== line : own <= keep; });
  return JSON.stringify([begin.key, begin.meter, begin.upbeat, line, rhythm, notes.map(({ midi, len }) => [midi, len])]);
}

const editorMelody = () => JSON.parse(JSON.stringify(melody));
const allButLine = line => ({ begin: editorMelody(), line, rhythm: $('line-rhythm').checked });

/* In der wievielten Zeile der gewählte Ton steht; 0, wenn keiner gewählt ist. */
const selectedLine = () => melody.notes[selected] ? 1 + melody.notes.slice(0, selected).filter(note => note.fermata).length : 0;

function showKept() {
  const keep = selectedLine();
  $('invent-rest').disabled = inventing || !keep;
  $('invent-rest').textContent = keep ? `${keptLines(keep)} behalten, Rest erfinden` : 'Zeilen behalten, Rest erfinden';
  $('invent-line').disabled = inventing || !keep;
  $('invent-line').textContent = keep ? `Zeile ${keep} neu erfinden` : 'Zeile neu erfinden';
}

// ------ Anfänge zum Aussuchen ------

async function suggestOpenings() {
  const run = ++openingRun, first = openingNumber + 1;
  stopSample();
  openings = [];
  $('openings').replaceChildren();
  $('openings').hidden = false;
  const stop = clock($('invent-time'));
  try {
    for (let number = first; number < first + OPENINGS; number++) {
      sayInvented(`Erfinde Anfänge … ${number - first} von ${OPENINGS}`);
      const answer = await compose({ number, openings: true });
      if (run !== openingRun) return;
      openingNumber = number;
      openings.push(addOpening({ number, ...answer }));
    }
    sayInvented(`Anfänge ${first} bis ${openingNumber}, erfunden in ${duration(stop())}. Derselbe Knopf bringt die nächsten.`);
  } catch (error) { if (run === openingRun) sayInvented(error.message, true); } finally { stop(); }
}

function addOpening(opening) {
  const item = document.createElement('li'), row = document.createElement('div');
  opening.box = document.createElement('div');
  opening.box.className = 'score';
  row.className = 'bar';
  const button = (text, action) => {
    const element = document.createElement('button');
    element.type = 'button';
    caption(element, opening, text);
    element.onclick = action;
    row.append(element);
    return element;
  };
  opening.play = button('Anhören', () => sample(opening));
  button('Weiterführen', () => { stopSample(); invent({ begin: adopt(opening.state), keep: 1 }); });
  item.append(opening.box, row);
  $('openings').append(item);
  drawOpening(opening);
  return opening;
}

function caption(button, opening, text) {
  button.textContent = text;
  button.setAttribute('aria-label', `Anfang ${opening.number}: ${text}`);
}

function drawOpening(opening) {
  opening.score = renderScore(opening.box, opening.layout, { zoom: 0.8, label: `Anfang ${opening.number}` });
}

function sample(opening) {
  const again = opening === sampled;
  stopSample();
  if (again) return;
  player.pause();
  $('mp3').pause();
  sampled = opening;
  caption(opening.play, opening, 'Anhalten');
  sampler.setTempo(player.tempo);
  sampler.load(soundingNotes(opening.layout), totalSteps(opening.layout));
  sampler.play();
}

/* Ohne Töne hört der Spieler auch dann auf, wenn der Browser den Klang noch gar nicht freigegeben hat. */
function stopSample() {
  sampler.stop();
  sampler.load([], 0);
  endSample();
}

function endSample() {
  if (!sampled) return;
  caption(sampled.play, sampled, 'Anhören');
  sampled.score.setCursor(null);
  sampled = null;
}

function bindInvention() {
  $('invent-mode').replaceChildren(...info.keys.map(({ mode }) => option(mode, MODES[mode] || mode)));
  $('invent-mode').onchange = showInventKeys;
  showInventKeys();
  $('invent-type').replaceChildren(...info.melody_types.map(([name, title]) => option(name, title)));
  $('invent-type').value = info.melody_type;
  $('invent-type').onchange = () => { showInventType(); readText(); };
  $('invent-double').onchange = () => readText();
  showInventType();
  $('invent').addEventListener('change', event => {
    if (event.target.id !== 'invent-force' && !event.target.closest('.picker')) freshWishes();
  });
  let pending;
  $('invent-text').addEventListener('input', () => { clearTimeout(pending); pending = setTimeout(readText, 300); });
  const act = (id, action) => { $(id).onclick = () => { if ($('invent').reportValidity()) action(); }; };
  $('invent').addEventListener('submit', event => { event.preventDefault(); invent(null); });
  act('invent-more', () => invent(begun?.line ? allButLine(begun.line) : begun, true));
  act('invent-rest', () => invent({ begin: editorMelody(), keep: selectedLine() }));
  act('invent-line', () => invent(allButLine(selectedLine())));
  act('invent-openings', suggestOpenings);
  sampler.onTick = step => { if (sampled) sampled.score.setCursor(step); };
  sampler.onState = playing => { if (!playing) endSample(); };
}

// ====== LÄUFE ======

let job = null, jobLines = [];
let readyModel = null, readyTimer = 0;   // das Modell, das der Server für den nächsten Lauf bereithält

const kind = () => document.querySelector('input[name=kind]:checked').value;
const chosenPresets = () => [...$('presets').querySelectorAll('input:checked')].map(box => box.value);

function showRunState() {
  const running = job && job.state === 'running';
  let reason = '';
  if (!info.models.length) reason = `Kein fertig trainiertes Modell unter models/ (erwartet: ${info.default_model}). Auf diesem Rechner lässt sich nichts setzen.`;
  else if (info.missing.length) reason = `Es fehlen Pakete: ${info.missing.join(', ')}.`;
  else if (running) reason = '';
  else if (!chosenPresets().length) reason = 'Wähl mindestens eine Fassung.';
  else if (kind() === 'melody') {
    if (!melody.notes.length) reason = 'Es fehlt die Melodie.';
    else if (!checked) reason = '';
    else if (checked.error) reason = 'Die Melodie lässt sich so noch nicht setzen (siehe Meldung oben).';
  }
  $('run-reason').textContent = reason;
  const closes = kind() === 'melody' ? chosenCloses() : 0;
  $('run-closes').textContent = closes ? `Der Satz schließt ${closes === 1 ? 'eine Zeile' : `${closes} Zeilen`} so, wie du es in der harmonischen Analyse gewählt hast.`
    : 'Worauf eine Zeile schließt, kannst du in der harmonischen Analyse wählen.';
  $('run-closes').hidden = kind() !== 'melody';
  $('run-repeats').closest('label').hidden = kind() === 'melody' && !melody.repeats.length;
  $('start').disabled = !!reason || running || (kind() === 'melody' && !checked);
  $('cancel').hidden = !running;
  showForecast();
}

const runRequest = () => ({ kind: kind(), state: melody, count: $('count').value, presets: chosenPresets(), seed: $('seed').value,
  analysis: $('run-analysis').checked, play_repeats: $('run-repeats').checked, model: $('model').value });

let forecastFor = '';            // wonach die Schätzung zuletzt gefragt hat

/* Sagt neben dem Knopf, wie lange das Setzen dauern wird, sobald es dazu einen früheren Lauf gibt. */
async function showForecast() {
  if ($('start').disabled) { $('run-forecast').textContent = forecastFor = ''; return; }
  const request = runRequest();
  const wanted = JSON.stringify([request.kind, request.kind === 'melody' ? startOf(melody.notes.length) : request.count, request.presets.length, request.model]);
  if (wanted === forecastFor) return;
  forecastFor = wanted;
  let seconds = null;
  try { ({ seconds } = await api('/api/forecast', request)); } catch { /* dann eben ohne Schätzung */ }
  if (wanted === forecastFor) $('run-forecast').textContent = seconds ? `Das dauert etwa ${roughly(seconds)}.` : '';
}

/* Sagt, welches Modell geladen ist. Der Server entlädt es irgendwann von selbst, deshalb fragt die Seite ab und zu nach. */
function showLoaded(model) {
  if (model !== readyModel) forecastFor = '';
  readyModel = model;
  const waiting = readyModel && !(job && job.state === 'running');
  $('loaded').hidden = !waiting;
  $('loaded-says').textContent = waiting ? `Das Modell ${readyModel} ist geladen, damit beginnt ein Lauf sofort.` +
    (info.keep_minutes ? ` ${info.keep_minutes} Minuten nach dem letzten Lauf wird es entladen.` : '') : '';
  clearTimeout(readyTimer);
  if (waiting) readyTimer = setTimeout(async () => {
    try { showLoaded((await api('/api/job')).loaded); showForecast(); } catch { /* der Server ist beendet */ }
  }, 60000);
}

function showJob(update) {
  if (!update || update.state === 'none') return;
  if (!job || job.number !== update.number) jobLines = [];
  job = update;
  if ('loaded' in update) showLoaded(update.loaded);
  if (update.about) { showRunState(); return bench.progress(update); }     // neue Fassungen einer Stelle, kein Lauf
  jobLines = [...jobLines.slice(0, update.since), ...update.lines];
  $('job').hidden = false;
  const log = $('job-log'), atEnd = log.scrollTop + log.clientHeight >= log.scrollHeight - 5;
  log.textContent = jobLines.join('\n');
  if (atEnd) log.scrollTop = log.scrollHeight;
  $('job-state').textContent = {
    running: update.started ? `Setzt Fassung ${Math.min(update.started, update.versions)} von ${update.versions}.` : 'Lädt Daten und Modell.',
    done: `Fertig nach ${duration(update.seconds)}: output/${update.dir}`, cancelled: `Abgebrochen nach ${duration(update.seconds)}.`,
    failed: `Der Lauf ist nach ${duration(update.seconds)} gescheitert. Die Ausgabe des Programms sagt, woran.` }[update.state];
  $('job-time').textContent = update.state !== 'running' ? '' : duration(Math.floor(update.seconds)) +
    (update.rest === null ? '' : update.rest < 1 ? ', gleich fertig' : `, noch etwa ${roughly(update.rest)}`);
  const bar = $('job-progress');
  bar.hidden = update.state !== 'running';
  if (update.started) { bar.max = update.versions; bar.value = update.started - 0.5; } else bar.removeAttribute('value');
  $('job-open').hidden = update.state !== 'done';
  if (update.state === 'failed') $('job').querySelector('details').open = true;
  showRunState();
}

async function followJob() {
  while (job && job.state === 'running') {
    await new Promise(resolve => setTimeout(resolve, 700));
    try { showJob(await api(`/api/job?since=${job.next}`)); }
    catch { $('job-state').textContent = 'Der Server antwortet nicht.'; await new Promise(resolve => setTimeout(resolve, 3000)); }
  }
  if (job && job.state === 'done' && job.dir) await loadRuns();
}

function bindRun() {
  $('run').addEventListener('change', showRunState);
  $('model').addEventListener('change', () => { checkMelody(); loadChorales(); });
  $('run').addEventListener('submit', async event => {
    event.preventDefault();
    $('start').disabled = true;
    try {
      showJob(await api('/api/run', runRequest()));
      followJob();
    } catch (error) { showRunState(); $('run-reason').textContent = error.message; }
  });
  $('cancel').onclick = () => api('/api/cancel', {});
  $('unload').onclick = async () => { showLoaded((await api('/api/unload', {})).loaded); showForecast(); };
  $('job-open').onclick = async () => {
    const own = () => runs.find(entry => entry.dir === job.dir);
    if (!own()) await loadRuns();                 // eben erst fertig: Die Liste kennt den Lauf noch nicht
    if (own() && own().chorales.length) openSetting(own().dir, own().chorales[0].name);
  };
}

// ====== SÄTZE ======

let runs = [], setting = null, version = 0, settingScore = null;
const shownEvents = new Set();

async function loadRuns() {
  runs = await api('/api/runs');
  const open = new Set([...$('runs').querySelectorAll('details[open]')].map(element => element.dataset.dir));
  $('runs').replaceChildren(...runs.map(run => {
    const box = document.createElement('details');
    box.dataset.dir = run.dir;
    box.open = open.has(run.dir) || !!(setting && setting.dir === run.dir);
    box.innerHTML = `<summary>${escape(run.dir === '.' ? 'output' : run.dir)}</summary>` + (run.error ? `<p>${escape(run.error)}</p>` : '');
    for (const chorale of run.chorales) {
      const button = document.createElement('button');
      button.type = 'button';
      button.dataset.name = chorale.name;
      button.innerHTML = `${escape(chorale.title)} <small>${escape(chorale.key)}${chorale.bwv ? ', BWV ' + escape(chorale.bwv) : ''}</small>`;
      button.onclick = () => openSetting(run.dir, chorale.name);
      box.append(button);
    }
    return box;
  }));
  if (!runs.length) $('runs').textContent = 'Unter output/ liegen noch keine Sätze.';
  markCurrent();
}

function markCurrent() {
  for (const box of $('runs').querySelectorAll('details')) {
    for (const button of box.querySelectorAll('button')) {
      const current = !!setting && setting.dir === box.dataset.dir && setting.name === button.dataset.name;
      button.setAttribute('aria-current', current);
      if (current) box.open = true;
    }
  }
}

/* Holt einen Satz mit allen Fassungen, auch den ungesicherten. Passen die nicht mehr dazu, geht es ohne sie. */
async function fetchSetting(dir, name) {
  const extras = bench.extras(dir, name);
  try { return await api('/api/setting', { dir, name, extras }); }
  catch (error) { if (!extras.length) throw error; bench.forget(dir, name); return api('/api/setting', { dir, name }); }
}

/* label: die Fassung, die zu sehen sein soll */
async function openSetting(dir, name, label = null) {
  let fresh;
  try { fresh = await fetchSetting(dir, name); }
  catch (error) { showView('settings'); $('setting').hidden = true; $('setting-empty').hidden = false; $('setting-empty').textContent = error.message; return; }
  // Derselbe Choral aus einem anderen Lauf: Fassung und Stelle bleiben, damit sich beide vergleichen lassen.
  const before = setting && setting.versions[version].label, other = !setting || setting.dir !== dir || setting.name !== name;
  const same = setting && setting.title === fresh.title && totalSteps(setting.versions[0].layout) === totalSteps(fresh.versions[0].layout);
  if (!same) { player.pause(); player.position = 0; }
  setting = fresh;
  bench.opened(other);
  version = setting.versions.findIndex(entry => entry.label === (label || (same ? before : 'ausgewogen')));
  if (version < 0) version = Math.max(0, setting.versions.findIndex(entry => !entry.bach));
  history.replaceState(null, '', `#${encodeURIComponent(dir)}/${encodeURIComponent(name)}`);
  $('setting-empty').hidden = true;
  $('setting').hidden = false;
  $('setting-title').textContent = setting.title;
  $('setting-training').hidden = setting.training === null;
  $('setting-training').className = setting.training ? '' : 'badge';
  $('setting-training').textContent = setting.training ? 'im Training verwendet' : 'nicht im Training';
  $('setting-about').textContent = [setting.versions[0].layout.key, setting.bwv && `BWV ${setting.bwv}`,
    setting.riemenschneider && `Riemenschneider ${setting.riemenschneider}`, setting.subtitle,
    setting.model && `Modell ${setting.model.replace(/^(\.\/)?models\//, '')}`,
    setting.seed !== null && setting.seed !== undefined && `Seed ${setting.seed}`, ...setting.options].filter(Boolean).join(' · ');
  $('versions').replaceChildren(...setting.versions.map((entry, number) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = entry.label;
    button.className = entry.unsaved ? 'unsaved' : '';
    button.title = [number < 9 && `Taste ${number + 1}`, entry.unsaved && 'noch nicht gesichert'].filter(Boolean).join(', ');
    button.onclick = () => chooseVersion(number);
    return button;
  }));
  showView('settings');
  showVersion(version);
  markCurrent();
}

/* Wer selbst eine Fassung wählt, beendet das Abwechseln an einer Stelle (workbench.js). */
function chooseVersion(number) {
  player.leave();
  showVersion(number);
}

function showVersion(number) {
  version = number;
  const { files, seconds } = setting.versions[number];
  [...$('versions').children].forEach((button, i) => button.setAttribute('aria-pressed', i === number));
  $('files').innerHTML = fileLinks(files)
    .concat(setting.analysis ? [`<a href="${escape(outputUrl(setting.analysis))}" target="_blank" rel="noopener">Analyse des Verzeichnisses</a>`] : [])
    .concat(seconds ? [`<span>gesetzt in ${duration(seconds[0])}, Noten und Klang in ${duration(seconds[1])}</span>`] : []).join(' ');
  const audio = $('mp3');
  audio.hidden = !files.mp3;
  if (files.mp3 && audio.getAttribute('src') !== outputUrl(files.mp3)) {
    const at = audio.currentTime, playing = !audio.paused;    // alle Fassungen einer Melodie laufen gleich lang
    audio.src = outputUrl(files.mp3);
    if (at > 0) audio.addEventListener('loadedmetadata', () => { audio.currentTime = at; }, { once: true });
    if (playing) audio.play();
  } else if (!files.mp3) audio.removeAttribute('src');
  showEndings();
  showEvents();
  drawSetting();
  bench.versionShown();
}

function drawSetting() {
  if (!setting || view !== 'settings') return;
  const { layout, label } = setting.versions[version];
  settingScore = renderScore($('setting-score'), layout, { zoom: 0.9, chords: $('with-chords').checked, degrees: $('with-degrees').checked,
    events: layout.events.filter(([step, name]) => shownEvents.has(name) || bench.fresh(step, name)), label: `${setting.title}, ${label}`,
    onPick: (step, beyond, note) => { player.seek(step); bench.picked(note); }, onDrag: bench.dragged, onLine: bench.line });
  bench.decorate();
  loadPlayer(layout);
}

/* Die Zeilenschlüsse der gesicherten Fassungen und der gezeigten */
function showEndings() {
  const wanted = (_, number) => !setting.versions[number].unsaved || number === version;
  const head = `<thead><tr><th>Zeile</th>${setting.versions.filter(wanted).map(entry => `<th>${escape(entry.label)}</th>`).join('')}</tr></thead>`;
  const body = setting.endings.map((row, i) => `<tr><td><button type="button" data-line="${i}">${i + 1}${row.text ? '  ' + escape(row.text) : ''}</button></td>` +
    row.cells.filter(wanted).map(cell => `<td class="ending${cell.same ? '' : ' other'}">${escape(cell.text)}</td>`).join('') + '</tr>').join('');
  $('endings').innerHTML = head + `<tbody>${body}</tbody>`;
  $('summary').replaceChildren(...setting.summary.map(text => Object.assign(document.createElement('p'), { textContent: text })));
}

const countEvents = entry => entry.layout.events.reduce((counts, [, name]) => counts.set(name, (counts.get(name) || 0) + 1), new Map());

function showEvents() {
  const counts = countEvents(setting.versions[version]);
  const bach = version > 0 && setting.versions[0].bach ? countEvents(setting.versions[0]) : null;
  const names = [...new Set([...counts.keys(), ...(bach ? bach.keys() : [])])];
  names.sort((a, b) => (counts.get(b) || 0) - (counts.get(a) || 0) || a.localeCompare(b));
  const total = map => [...map.values()].reduce((sum, count) => sum + count, 0);
  $('events-about').textContent = `${total(counts)} in dieser Fassung` + (bach ? `, ${total(bach)} in Bachs Satz (Zahl in Klammern).` : '.') +
    ' Ein Klick zeigt die Stellen über den Noten.';
  $('events').replaceChildren(...names.map(name => {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = `${name.replaceAll('_', ' ')} ${counts.get(name) || 0}` + (bach ? ` (${bach.get(name) || 0})` : '');
    button.setAttribute('aria-pressed', shownEvents.has(name));
    button.onclick = () => { shownEvents.has(name) ? shownEvents.delete(name) : shownEvents.add(name); button.setAttribute('aria-pressed', shownEvents.has(name)); drawSetting(); };
    return button;
  }));
}

function bindSettings() {
  $('with-chords').onchange = $('with-degrees').onchange = drawSetting;
  $('endings').addEventListener('click', event => {
    const button = event.target.closest('[data-line]');
    if (button) player.seek(setting.versions[version].layout.lines[button.dataset.line][0]);
  });
  bench.bind({ setting: () => setting, version: () => version, score: () => settingScore, show: showVersion, open: openSetting,
    follow: update => { showJob(update); followJob(); }, saved: loadRuns });
  $('to-editor').onclick = () => { showView('melody'); takeOver(setting.state); };
  $('mp3').addEventListener('play', () => player.pause());
}

// ====== WIEDERGABE ======

let loaded = null;

/* Die Stücke, die nacheinander klingen: mit dem Schalter im Fuß jeder wiederholte Teil zweimal */
const playedParts = layout => pressed('with-repeats') ? layout.played : undefined;

function loadPlayer(layout) {
  loaded = layout;
  $('with-harmony').hidden = view !== 'melody' || !layout;
  $('with-repeats').hidden = !layout || layout.played.length === 1;
  if (!layout) { player.pause(); player.load([], 0); showPlace(null); [...$('mutes').children].forEach(button => { button.hidden = true; }); return; }
  player.load([...soundingNotes(layout), ...(view === 'melody' ? accompaniment() : [])], totalSteps(layout), playedParts(layout));
  const count = layout.voices.length;
  [...$('mutes').children].forEach((button, voice) => { button.hidden = count === 1 || voice >= count; });
  // Im Editor klingt die Melodie immer, auch wenn der Sopran bei den Sätzen abgeschaltet ist.
  VOICES.forEach((_, voice) => player.mute(voice, count > 1 && muted[voice]));
  showPlace(player.playing || player.position ? player.now() : null);
}

const muted = [false, false, false, false];
const pressed = id => $(id).getAttribute('aria-pressed') === 'true';

/* Ein Schalter im Fuß, an den sich die Seite beim nächsten Mal erinnert */
function rememberSwitch(id, changed) {
  $(id).setAttribute('aria-pressed', localStorage.getItem(id) === 'an');
  $(id).onclick = () => {
    $(id).setAttribute('aria-pressed', !pressed(id));
    localStorage.setItem(id, pressed(id) ? 'an' : 'aus');
    changed();
  };
}

function showPlace(step) {
  const score = view === 'melody' ? editorScore : settingScore;
  const box = score ? score.setCursor(step) : null;
  if (box && player.playing) {
    const low = innerHeight - document.querySelector('footer').offsetHeight - 10;
    const panel = view === 'settings' ? $('bench') : null, high = panel && getComputedStyle(panel).position === 'sticky' ? panel.offsetHeight + 8 : 0;
    if (box.top < high || box.bottom > low) scrollBy({ top: box.top - high - 20, behavior: 'smooth' });
  }
  $('place').textContent = loaded && step !== null
    ? placeName(loaded, Math.min(step, totalSteps(loaded) - 1)) + (player.again() ? ', zweites Mal' : '') : '';
}

function togglePlay() {
  if (player.playing) return player.pause();
  $('mp3').pause();
  stopSample();
  player.play();
}

function bindPlayer() {
  player.onTick = showPlace;
  player.onState = playing => { $('play').textContent = playing ? 'Anhalten' : 'Abspielen'; bench.sayPlace(); };
  $('play').onclick = togglePlay;
  $('stop').onclick = () => player.stop();
  rememberSwitch('with-repeats', () => loadPlayer(loaded));
  $('tempo').oninput = () => {
    $('tempo-value').textContent = $('tempo').value;
    for (const each of [player, sampler]) each.setTempo(Number($('tempo').value));
  };
  VOICES.forEach((name, voice) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = name;
    button.setAttribute('aria-pressed', true);
    button.onclick = () => {
      muted[voice] = !muted[voice];
      button.setAttribute('aria-pressed', !muted[voice]);
      player.mute(voice, muted[voice]);
      $('setting-score').classList.toggle('mute' + voice, muted[voice]);
    };
    $('mutes').append(button);
  });
}

// ====== START ======

function showView(name) {
  const changed = view !== name;
  view = name;
  $('melody').hidden = name !== 'melody';
  $('settings').hidden = name !== 'settings';
  $('show-melody').setAttribute('aria-pressed', name === 'melody');
  $('show-settings').setAttribute('aria-pressed', name === 'settings');
  if (!changed) return;
  player.pause();
  player.position = 0;
  $('mp3').pause();
  stopSample();
  if (name === 'melody') { history.replaceState(null, '', '#'); drawEditor(); openings.forEach(drawOpening); }
  else if (setting) { history.replaceState(null, '', `#${encodeURIComponent(setting.dir)}/${encodeURIComponent(setting.name)}`); drawSetting(); }
  else { loadPlayer(null); history.replaceState(null, '', '#saetze'); }
}

async function start() {
  info = await api('/api/info');
  $('model-state').textContent = info.models.length && !info.missing.length ? '' :
    info.models.length ? `Zum Setzen fehlen Pakete: ${info.missing.join(', ')}` : 'Ohne Modell: Eingeben, Prüfen, Ansehen, Anhören';
  $('model').replaceChildren(...(info.models.length ? info.models.map(path => option(path, path.replace(/^models\//, ''))) : [option('', 'keines vorhanden')]));
  $('model').disabled = !info.models.length;
  info.presets.forEach(name => {
    const label = document.createElement('label');
    label.className = 'check';
    label.innerHTML = `<input type="checkbox" value="${escape(name)}" ${name === 'ausgewogen' ? 'checked' : ''}> ${escape(name)}`;
    $('presets').append(label);
  });
  $('key').append(option('', 'aus der Melodie vorschlagen'));
  for (const { mode, keys } of info.keys) {
    const group = document.createElement('optgroup');
    group.label = MODES[mode] || mode;
    group.append(...keys.map(([token, name]) => option(token, name)));
    $('key').append(group);
  }
  info.meters.forEach(meter => $('meter').append(option(meter, meter)));

  buildEntry();
  bindFields();
  bindHarmony();
  bindFiles();
  bindChorales();
  bindInvention();
  bindWishes();
  bindSongs();
  bindRun();
  bindSettings();
  bindPlayer();
  $('show-melody').onclick = () => showView('melody');
  $('show-settings').onclick = () => showView('settings');
  let pending;
  addEventListener('resize', () => {
    clearTimeout(pending);
    pending = setTimeout(() => { if (view === 'melody') { drawEditor(); openings.forEach(drawOpening); } else drawSetting(); }, 120);
  });

  try { melody = adopt(JSON.parse(localStorage.getItem('melody')) || {}); } catch { melody = emptyMelody(); }
  selected = melody.notes.length - 1;
  showFields();
  checkMelody();
  await Promise.all([loadRuns(), loadChorales()]);
  const [dir, name] = location.hash.slice(1).split('/').map(decodeURIComponent);
  if (name && runs.some(run => run.dir === dir)) await openSetting(dir, name);
  else if (dir === 'saetze') showView('settings');
  showJob(await api('/api/job'));
  followJob();
  await loadSongs();
}

start().catch(error => { $('model-state').textContent = `Die Oberfläche lädt nicht: ${error.message}`; });
