/* Notenbild als SVG: ein System mit einer Stimme (Editor) oder der Chorsatz auf zwei Systemen.
   Eingabe ist gui.score_view. Einheit der Zeichnung: ein Zwischenraum des Liniensystems = 10. */

import { GLYPHS } from './glyphs.js';

const LETTERS = 'CDEFGAB';
const PITCH = [0, 2, 4, 5, 7, 9, 11];
const HEAD = 13;                                    // Breite eines Notenkopfs
const BAR_PAD = 14;                                 // Platz hinter einem Taktstrich
const SIGN_WIDTH = 16;                              // Wiederholungszeichen mitten im Takt
const METER_WIDTH = 24;                             // neue Taktart hinter einem Taktstrich
const SHARPS = [38, 35, 39, 36, 33, 37, 34];        // Stufen der Vorzeichnung im Violinschlüssel
const FLATS = [34, 37, 33, 36, 32, 35, 31];
const FONTS = {
  lyric: '13px Georgia, "Times New Roman", serif',
  chord: '12px system-ui, sans-serif',
  degree: '13px Georgia, "Times New Roman", serif',
  cadence: 'italic 12px Georgia, "Times New Roman", serif',
};

const measure = (() => {
  const context = document.createElement('canvas').getContext('2d');
  return (text, font) => { context.font = FONTS[font]; return context.measureText(text).width; };
})();

export const escape = text => String(text).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

/* 'F#4', 'B-3', 'C--5' -> { d: Stufe ab C0, alter, midi } */
export function parseName(name) {
  const letter = LETTERS.indexOf(name[0]);
  const signs = name.slice(1).replace(/\d+$/, '');
  const octave = Number(name.slice(1 + signs.length));
  const alter = signs.startsWith('#') ? signs.length : -signs.length;
  return { d: 7 * octave + letter, letter, alter, midi: 12 * (octave + 1) + PITCH[letter] + alter };
}

export function signatureAlter(letter, signature) {
  const order = signature > 0 ? 'FCGDAEB' : 'BEADGCF';
  return order.slice(0, Math.abs(signature)).includes(LETTERS[letter]) ? Math.sign(signature) : 0;
}

/* Die Stücke aller Stimmen mit Rasterstelle, Takt und Verbindung zum Stück davor. */
function flatten(view) {
  return view.voices.map((bars, voice) => {
    const out = [];
    let step = 0, before = null;
    bars.forEach((bar, number) => bar.forEach(([name, len, tied, fermata]) => {
      const piece = { voice, bar: number, step, len, tied, fermata, tiedIn: !!(before && before.tied), start: step };
      if (name) Object.assign(piece, parseName(name));
      if (piece.tiedIn) { piece.start = before.start; before.next = piece; }
      piece.rest = !name;
      out.push(piece);
      before = piece;
      step += len;
    }));
    return out;
  });
}

/* Klingende Töne für die Wiedergabe: übergebundene Stücke zusammengefasst. */
export function soundingNotes(view) {
  const notes = [];
  for (const pieces of flatten(view)) {
    for (const piece of pieces) {
      if (piece.rest) continue;
      if (piece.tiedIn) notes[notes.length - 1].len += piece.len;
      else notes.push({ step: piece.step, len: piece.len, midi: piece.midi, voice: piece.voice });
    }
  }
  return notes;
}

export const totalSteps = view => view.bars.reduce((sum, length) => sum + length, 0);

const glyph = (name, x, y, extra = '') =>
  `<path d="${GLYPHS[name].path}" transform="translate(${x.toFixed(2)} ${y.toFixed(2)})${extra}"/>`;
const line = (x1, y1, x2, y2, width) =>
  `<path d="M${x1.toFixed(2)} ${y1.toFixed(2)}L${x2.toFixed(2)} ${y2.toFixed(2)}" stroke="currentColor" stroke-width="${width}"/>`;
/* Taktart, um x zentriert, auf dem System mit der obersten Linie bei y. */
const meterMarkup = (meter, x, y) => meter.map((number, row) => {
  const digits = String(number).split('').map(digit => 'digit' + digit);
  let left = x - digits.reduce((sum, digit) => sum + GLYPHS[digit].width, 0) / 2;
  return digits.map(digit => { left += GLYPHS[digit].width; return glyph(digit, left - GLYPHS[digit].width, y + 20 * (row + 1)); }).join('');
}).join('');
const spring = steps => 18 + 8 * Math.log2(Math.max(1, steps));

function degreeMarkup([degree, sign, figures], x, y) {
  const small = sign + figures;
  return `<text x="${x.toFixed(2)}" y="${y}" class="degree">${escape(degree.replace('#', '♯'))}` +
    (small ? `<tspan dy="-4" font-size="9">${escape(small)}</tspan>` : '') + '</text>';
}

/* Waagerechte Aufteilung: Spalten an jeder Stelle, an der etwas steht, mit ihrem natürlichen Abstand. */
function spaceColumns(view, voices, staves, options) {
  const barStarts = [];
  view.bars.reduce((sum, length) => { barStarts.push(sum); return sum + length; }, 0);
  const total = totalSteps(view);
  const steps = new Set(voices.flat().map(piece => piece.step));
  if (options.chords) view.chords.forEach(([step]) => steps.add(step));
  if (options.degrees) { view.degrees.forEach(([step]) => steps.add(step)); view.cadences.forEach(([step]) => steps.add(step)); }
  const columns = [...steps].sort((a, b) => a - b).map(step => ({ step, left: 0, right: 0 }));
  const at = new Map(columns.map(column => [column.step, column]));
  let bar = 0;
  for (const column of columns) {
    while (bar + 1 < barStarts.length && barStarts[bar + 1] <= column.step) bar++;
    column.bar = bar;
    column.first = barStarts[bar] === column.step;
  }

  // Vorzeichen: je System und Takt gilt das letzte auf derselben Höhe
  for (const staff of staves) {
    const pieces = staff.voices.flatMap(voice => voices[voice]).filter(piece => !piece.rest)
      .sort((a, b) => a.step - b.step || a.voice - b.voice);
    let current = -1, state = new Map();
    for (const piece of pieces) {
      if (piece.bar !== current) { current = piece.bar; state = new Map(); }
      if (piece.tiedIn) continue;
      const valid = state.has(piece.d) ? state.get(piece.d) : signatureAlter(piece.letter, view.signature);
      if (piece.alter !== valid) piece.accidental = { '-2': 'doubleFlat', '-1': 'flat', 0: 'natural', 1: 'sharp', 2: 'doubleSharp' }[piece.alter];
      state.set(piece.d, piece.alter);
    }
    if (staff.voices.length === 2) {
      const lower = new Map(voices[staff.voices[1]].map(piece => [piece.step, piece]));
      for (const upper of voices[staff.voices[0]]) {
        const other = lower.get(upper.step);
        if (!other || upper.rest || other.rest) {
          if (other && upper.rest && other.rest && upper.len === other.len) { other.hidden = true; upper.centred = true; }
          continue;
        }
        const shared = upper.d === other.d && upper.alter === other.alter && upper.len < 8 && other.len < 8 &&
          (upper.len % 3 === 0) === (other.len % 3 === 0);
        if (upper.d - other.d <= 1 && !shared) { other.shift = HEAD; at.get(upper.step).right = HEAD; }
        if (upper.accidental && other.accidental && Math.abs(upper.d - other.d) < 6) other.accidentalShift = 11;
      }
    }
    for (const piece of pieces) {
      if (piece.accidental) {
        const column = at.get(piece.step);
        column.left = Math.max(column.left, 14 + (piece.accidentalShift || 0));
      }
    }
  }
  const signs = new Set([...view.repeats.start, ...view.repeats.end]);
  for (const column of columns) if (!column.first && signs.has(column.step)) { column.sign = column.left; column.left += SIGN_WIDTH + 4; }
  for (const [bar, meter] of view.meters.slice(1)) {
    const column = at.get(barStarts[bar]);
    column.meter = { meter, left: column.left };
    column.left += METER_WIDTH;
  }

  columns.forEach((column, i) => {
    column.x = 0;
    const before = columns[i - 1];
    column.advance = before ? spring(column.step - before.step) + before.right + column.left + (column.first ? BAR_PAD : 0) : BAR_PAD + column.left;
  });

  // Texte: je Zeile genug Abstand zum nächsten Wort
  const spread = (items, gap, centred) => {
    for (let i = 1; i < items.length; i++) {
      const [a, b] = [items[i - 1], items[i]];
      const needed = (centred ? (a.width + b.width) / 2 : a.width) + gap;
      let distance = 0;
      for (let c = columns.indexOf(a.column) + 1; c <= columns.indexOf(b.column); c++) distance += columns[c].advance;
      if (distance < needed) b.column.advance += needed - distance;
    }
  };
  const texts = { lyrics: [], chords: [], degrees: [], cadences: [] }, unsure = new Set(view.unsure);
  view.lyrics.forEach(row => {
    const items = [];
    row.forEach((syllable, i) => {
      const column = at.get(view.onsets[i]);
      if (syllable === '_' || !column) return;
      const open = syllable.endsWith('-');
      const text = syllable.replace(/-$/, '').replaceAll('_', ' ');
      items.push({ column, text, open, width: measure(text, 'lyric') });
    });
    spread(items, 7, true);
    texts.lyrics.push(items);
  });
  if (options.chords) {
    texts.chords = view.chords.map(([step, , text]) => ({ column: at.get(step), text, unsure: unsure.has(step), width: measure(text, 'chord') }));
    spread(texts.chords, 6, false);
  }
  if (options.degrees) {
    texts.degrees = view.degrees.map(([step, , parts]) => ({ column: at.get(step), parts, unsure: unsure.has(step), width: measure(parts[0], 'degree') + 0.72 * measure(parts[1] + parts[2], 'degree') }));
    spread(texts.degrees, 6, false);
    texts.cadences = view.cadences.map(([step, , text]) => ({ column: at.get(step), text, width: measure(text, 'cadence') }));
    spread(texts.cadences, 6, false);
  }
  return { columns, at, barStarts, total, texts };
}

/* Verteilt die Takte auf Zeilen und gibt jeder Spalte ihre Stelle. */
function breakSystems(view, layout, width, prefix) {
  const { columns, barStarts, total } = layout;
  const bars = view.bars.map((length, number) => {
    const own = columns.filter(column => column.bar === number);
    const last = own[own.length - 1];
    const tail = last ? spring(barStarts[number] + length - last.step) + last.right : 40;
    return { number, columns: own, tail, width: own.reduce((sum, column) => sum + column.advance, 0) + tail };
  });
  // Der Vorschub der ersten Spalte eines Takts zählt ab der Spalte davor: Ab dem Taktstrich bleibt ein Rest.
  for (const bar of bars) {
    const first = bar.columns[0];
    if (!first) continue;
    const lead = BAR_PAD + first.left;
    const previous = bars[bar.number - 1];
    if (previous) previous.tail = Math.max(previous.tail, first.advance - lead);
    bar.width += lead - first.advance;
    first.advance = lead;
  }
  for (const bar of bars) bar.width = bar.columns.reduce((sum, column) => sum + column.advance, 0) + bar.tail;

  const systems = [];
  for (const bar of bars) {
    const system = systems[systems.length - 1];
    const room = width - prefix(systems.length <= 1);
    if (system && system.natural + bar.width <= room) { system.bars.push(bar); system.natural += bar.width; }
    else systems.push({ bars: [bar], natural: bar.width });
  }
  systems.forEach((system, number) => {
    const start = prefix(number === 0), room = width - start;
    const lastOne = number === systems.length - 1;
    const factor = lastOne ? Math.min(room / system.natural, 1.2) : room / system.natural;
    let x = start;
    system.lines = [];
    system.stops = [];
    for (const bar of system.bars) {
      for (const column of bar.columns) { x += column.advance * factor; column.x = x; system.stops.push([column.step, x]); }
      x += bar.tail * factor;
      system.lines.push({ x, step: barStarts[bar.number] + view.bars[bar.number] });
    }
    system.end = x;
    system.from = barStarts[system.bars[0].number];
    system.to = system.lines[system.lines.length - 1].step;
    system.stops.push([system.to, x]);
    system.last = system.to === total;
    system.number = number;
  });
  return systems;
}

const inSystem = (system, step) => step >= system.from && step < system.to;

/* Zeichnet die Töne einer Stimme in einem System; meldet, wie hoch und tief sie reicht. */
function drawVoice(pieces, staff, system, layout, view, extent) {
  const out = [];
  const single = staff.voices.length === 1;
  const upper = pieces.length && pieces[0].voice === staff.voices[0];
  const yOf = piece => (staff.top - piece.d) * 5;
  const xOf = piece => layout.at.get(piece.step).x + (piece.shift || 0);
  const own = pieces.filter(piece => inSystem(system, piece.step));
  const grow = (top, bottom) => { extent.top = Math.min(extent.top, top); extent.bottom = Math.max(extent.bottom, bottom); };

  // Balken: aufeinanderfolgende Achtel und Sechzehntel desselben Schlags
  const full = Math.round(16 * view.meter[0] / view.meter[1]);
  const beatOf = piece => {
    const length = view.bars[piece.bar];
    const shift = piece.bar === 0 && length < full ? (full - length) % 4 : 0;
    return Math.floor((piece.step - layout.barStarts[piece.bar] + shift) / 4);
  };
  const groups = [];
  for (const piece of own) {
    const group = groups[groups.length - 1], before = group && group[group.length - 1];
    if (before && piece.len < 4 && before.len < 4 && !piece.rest && !before.rest && piece.bar === before.bar &&
        before.step + before.len === piece.step && beatOf(piece) === beatOf(before)) group.push(piece);
    else groups.push([piece]);
  }

  for (const group of groups) {
    const heights = group.filter(piece => !piece.rest).map(yOf);
    const mean = heights.reduce((a, b) => a + b, 0) / (heights.length || 1);
    const up = single ? mean > 20 : upper;
    const sign = up ? -1 : 1;
    const stemX = piece => xOf(piece) + (up ? HEAD - 0.6 : 0.6);
    let tip = piece => up ? Math.min(yOf(piece) - 34, 20) : Math.max(yOf(piece) + 34, 20);
    if (group.length > 1) {
      const [a, b] = [group[0], group[group.length - 1]];
      const slope = Math.max(-8, Math.min(8, 0.35 * (yOf(b) - yOf(a)))) / (stemX(b) - stemX(a));
      const offsets = group.map(piece => yOf(piece) + sign * 30 - slope * (stemX(piece) - stemX(a)));
      const base = up ? Math.min(...offsets) : Math.max(...offsets);
      tip = piece => base + slope * (stemX(piece) - stemX(a));
      const beam = (x1, x2, level) => {
        const y1 = base + slope * (x1 - stemX(a)) - sign * 7.5 * level, y2 = base + slope * (x2 - stemX(a)) - sign * 7.5 * level;
        out.push(`<path class="v${a.voice}" d="M${x1.toFixed(2)} ${y1.toFixed(2)}L${x2.toFixed(2)} ${y2.toFixed(2)}v${-sign * 4.8}L${x1.toFixed(2)} ${(y1 - sign * 4.8).toFixed(2)}z"/>`);
      };
      beam(stemX(a) - 0.6, stemX(b) + 0.6, 0);
      group.forEach((piece, i) => {
        if (piece.len !== 1) return;
        const next = group[i + 1], before = group[i - 1];
        if (next && next.len === 1) beam(stemX(piece) - 0.6, stemX(next) + 0.6, 1);
        else if (!before || before.len !== 1) before ? beam(stemX(piece) - 10, stemX(piece) + 0.6, 1) : beam(stemX(piece) - 0.6, stemX(piece) + 10, 1);
      });
    }
    for (const piece of group) {
      const x = xOf(piece);
      const parts = [];
      if (piece.rest) {
        if (piece.hidden) continue;
        const base = { 16: 16, 24: 16, 32: 16, 8: 8, 12: 8, 4: 4, 6: 4, 2: 2, 3: 2, 1: 1 }[piece.len] || 4;
        const move = single || piece.centred ? 0 : upper ? -20 : 20;
        parts.push(glyph({ 16: 'rest1', 8: 'rest2', 4: 'rest4', 2: 'rest8', 1: 'rest16' }[base], x, (base === 16 ? 10 : 20) + move));
        if (piece.len % 3 === 0) parts.push(`<circle cx="${(x + 16).toFixed(2)}" cy="${15 + move}" r="2.1"/>`);
      } else {
        const y = yOf(piece);
        for (let ledger = -10; ledger >= y; ledger -= 10) parts.push(line(x - 4, ledger, x + HEAD + 4, ledger, 1.1));
        for (let ledger = 50; ledger <= y; ledger += 10) parts.push(line(x - 4, ledger, x + HEAD + 4, ledger, 1.1));
        parts.push(glyph(piece.len >= 16 ? 'head1' : piece.len >= 8 ? 'head2' : 'head4', x, y));
        if (piece.accidental) parts.push(glyph(piece.accidental, layout.at.get(piece.step).x - 2.5 - GLYPHS[piece.accidental].width - (piece.accidentalShift || 0), y));
        if (piece.len % 3 === 0) parts.push(`<circle cx="${(x + (piece.len >= 16 ? 25 : HEAD + 6)).toFixed(2)}" cy="${y % 10 === 0 ? y - 5 : y}" r="2.1"/>`);
        let reach = y;
        if (piece.len < 16) {
          reach = tip(piece);
          parts.push(line(stemX(piece), y + sign * 1.5, stemX(piece), reach, 1.2));
          if (group.length === 1 && piece.len < 4) parts.push(glyph(`flag${up ? 'Up' : 'Down'}${piece.len === 1 ? 16 : 8}`, stemX(piece), reach));
        }
        grow(Math.min(y - 6, reach), Math.max(y + 6, reach));
        piece.reach = [Math.min(y - 6, reach), Math.max(y + 6, reach)];
        const over = single ? !up : upper;       // Bindebogen gegenüber dem Hals; im zweistimmigen System nach außen
        const arc = (x1, x2) => {
          const dy = over ? -7 : 7, h = over ? -6 : 6, w = x2 - x1;
          parts.push(`<path class="tie" d="M${x1.toFixed(2)} ${y + dy}q${(w / 2).toFixed(2)} ${h} ${w.toFixed(2)} 0q${(-w / 2).toFixed(2)} ${h * 0.62} ${(-w).toFixed(2)} 0z"/>`);
        };
        if (piece.next) arc(x + HEAD - 2, inSystem(system, piece.next.step) ? xOf(piece.next) + 2 : system.end - 2);
        if (piece.tiedIn && piece.step === system.from) arc(x - 16, x + 2);
        if (!single) parts.push(`<circle class="hit" cx="${(x + HEAD / 2).toFixed(2)}" cy="${y}" r="9"/>`);     // wo ein Klick den Ton trifft
      }
      out.push(`<g class="note v${piece.voice}" data-voice="${piece.voice}" data-start="${piece.start}" data-step="${piece.step}" data-end="${piece.step + piece.len}">${parts.join('')}</g>`);
    }
  }
  return out.join('');
}

function drawBarline(x, top, bottom, staves, kind) {
  // kind: 'plain', 'final' oder { end, start } für Wiederholungszeichen
  const out = [];
  if (kind === 'plain') out.push(line(x, top, x, bottom, 1.4));
  else if (kind === 'final') out.push(line(x - 6, top, x - 6, bottom, 1.4), line(x - 1.5, top, x - 1.5, bottom, 4));
  else {
    const dots = at => staves.forEach(y => out.push(`<circle cx="${at.toFixed(2)}" cy="${y + 15}" r="2.1"/><circle cx="${at.toFixed(2)}" cy="${y + 25}" r="2.1"/>`));
    out.push(line(x, top, x, bottom, 4));
    if (kind.end) { out.push(line(x - 5, top, x - 5, bottom, 1.4)); dots(x - 10); }
    if (kind.start) { out.push(line(x + 5, top, x + 5, bottom, 1.4)); dots(x + 10); }
  }
  return out.join('');
}

/* Zeichnet view in container und gibt zurück, was die Oberfläche danach bewegt.
   options: zoom (Pixel je Einheit), chords, degrees, events ([[Rasterstelle, Regelname]] über den Noten), label (für
            Vorleseprogramme), onPick(Rasterstelle, hinter dem Ende?, getroffener Ton { voice, start } oder null),
            onDrag(erste, letzte Rasterstelle, losgelassen?) beim Ziehen über die Noten, onLine(Rasterstelle) beim
            Doppelklick */
export function renderScore(container, view, options = {}) {
  const zoom = options.zoom || 0.85;
  const box = getComputedStyle(container);
  const inner = container.clientWidth - parseFloat(box.paddingLeft) - parseFloat(box.paddingRight);
  const width = Math.max(320, inner / zoom - 2);
  const voices = flatten(view);
  const staves = view.voices.length === 4
    ? [{ voices: [0, 1], clef: 'G', top: 38 }, { voices: [2, 3], clef: 'F', top: 26 }]
    : [{ voices: [0], clef: 'G', top: 38 }];
  const signatureWidth = Math.abs(view.signature) * (view.signature > 0 ? 10 : 8.5);
  const prefix = first => 36 + signatureWidth + (first ? 28 : 4);
  const layout = spaceColumns(view, voices, staves, options);
  const systems = breakSystems(view, layout, width, prefix);
  const starts = new Set(view.repeats.start), ends = new Set(view.repeats.end);
  const markers = options.events || [];
  const out = [];
  let y = 0;

  for (const system of systems) {
    const bodies = staves.map(staff => {
      const extent = { top: 0, bottom: 40 };
      return { extent, svg: staff.voices.map(voice => drawVoice(voices[voice], staff, system, layout, view, extent)).join('') };
    });
    const fermatas = voices[0].filter(piece => piece.fermata && !piece.rest && inSystem(system, piece.step));
    const bassFermatas = staves.length > 1 ? voices[3].filter(piece => piece.fermata && !piece.rest && inSystem(system, piece.step)) : [];
    const above = piece => Math.min(-4, piece.reach[0] - 3), below = piece => Math.max(44, piece.reach[1] + 3);
    let top = Math.min(bodies[0].extent.top - 4, ...fermatas.map(piece => above(piece) - 17));
    const parts = [];

    const has = items => items.filter(item => inSystem(system, item.column.step));
    const chords = has(layout.texts.chords);
    if (chords.length) {
      top -= 5;
      chords.forEach(item => parts.push(`<text class="chord${item.unsure ? ' unsure' : ''}" x="${item.column.x.toFixed(2)}" y="${top.toFixed(2)}">${escape(item.text)}</text>`));
      top -= 13;
    }
    const shown = markers.filter(([step]) => inSystem(system, step) || (system.last && step >= system.to));
    if (markers.length) {
      const byStep = new Map();
      shown.forEach(([step, name]) => byStep.set(step, [...(byStep.get(step) || []), name]));
      byStep.forEach((names, step) => {
        const x = positionIn(system, step) + HEAD / 2;
        parts.push(`<g class="event"><title>${escape(names.join(', '))}</title><path d="M${(x - 5).toFixed(2)} ${(top - 9).toFixed(2)}h10l-5 8z"/></g>`);
      });
      top -= 13;
    }

    // Zweites System unter dem Text
    let bottom = bodies[0].extent.bottom;
    const offsets = [0];
    layout.texts.lyrics.forEach(row => {
      const items = has(row);
      if (!items.length) return;
      bottom += 15;
      items.forEach((item, i) => {
        const x = item.column.x + HEAD / 2;
        parts.push(`<text class="lyric" x="${x.toFixed(2)}" y="${bottom.toFixed(2)}">${escape(item.text)}</text>`);
        const next = items[i + 1];
        if (item.open) {
          const from = x + item.width / 2, to = next ? next.column.x + HEAD / 2 - next.width / 2 : from + 12;
          if (to - from > 5) parts.push(`<text class="lyric" x="${((from + to) / 2).toFixed(2)}" y="${bottom.toFixed(2)}">-</text>`);
        }
      });
    });
    if (staves.length > 1) {
      offsets.push(Math.max(70, bottom + 12 - bodies[1].extent.top));
      bottom = offsets[1] + Math.max(bodies[1].extent.bottom, ...bassFermatas.map(piece => below(piece) + 16));
    }
    const lastStaff = offsets[offsets.length - 1] + 40;

    offsets.forEach((offset, number) => {
      const staff = staves[number];
      const down = staff.clef === 'F' ? 10 : 0;            // im Bassschlüssel steht dieselbe Stufe eine Linie tiefer
      const lines = [0, 10, 20, 30, 40].map(dy => line(0, offset + dy, system.end, offset + dy, 0.9)).join('');
      parts.push(`<g class="staff">${lines}</g>`);
      parts.push(glyph(staff.clef === 'G' ? 'clefG' : 'clefF', 6, offset + (staff.clef === 'G' ? 30 : 10)));
      const degrees = view.signature > 0 ? SHARPS : FLATS;
      for (let i = 0; i < Math.abs(view.signature); i++) {
        parts.push(glyph(view.signature > 0 ? 'sharp' : 'flat', 36 + i * (view.signature > 0 ? 10 : 8.5), offset + (38 - degrees[i]) * 5 + down));
      }
      if (system.number === 0) {
        parts.push(meterMarkup(view.meter, 36 + signatureWidth + 15, offset));
      }
      layout.columns.filter(column => column.meter && inSystem(system, column.step)).forEach(column =>
        parts.push(meterMarkup(column.meter.meter, column.x - column.meter.left - METER_WIDTH / 2 - 2, offset)));
      parts.push(`<g transform="translate(0 ${offset.toFixed(2)})">${bodies[number].svg}</g>`);
    });
    fermatas.forEach(piece => parts.push(glyph('fermata', layout.at.get(piece.step).x + (piece.shift || 0) + HEAD / 2, above(piece))));
    bassFermatas.forEach(piece => parts.push(glyph('fermata', layout.at.get(piece.step).x + (piece.shift || 0) + HEAD / 2, offsets[1] + below(piece), ' scale(1 -1)')));

    if (staves.length > 1) parts.push(line(0, 0, 0, lastStaff, 1.4));
    system.lines.forEach(({ x, step }) => {
      // Ein Zeichen für den Anfang gehört am Zeilenende in die nächste Zeile.
      const sign = { end: ends.has(step), start: starts.has(step) && step !== system.to };
      const kind = sign.end || sign.start ? sign : step === layout.total ? 'final' : 'plain';
      parts.push(drawBarline(x, 0, lastStaff, offsets, kind));
    });
    if (starts.has(system.from) && system.number > 0) parts.push(drawBarline(prefix(false) - 4, 0, lastStaff, offsets, { start: true }));
    layout.columns.filter(column => column.sign !== undefined && inSystem(system, column.step)).forEach(column =>
      parts.push(drawBarline(column.x - column.sign - 11, 0, lastStaff, offsets, { end: ends.has(column.step), start: starts.has(column.step) })));

    const degrees = has(layout.texts.degrees), cadences = has(layout.texts.cadences);
    if (degrees.length) {
      bottom += 17;
      degrees.forEach(item => parts.push(`<g${item.unsure ? ' class="unsure"' : ''}>${degreeMarkup(item.parts, item.column.x, bottom)}</g>`));
    }
    if (cadences.length) {
      bottom += 14;
      cadences.forEach(item => parts.push(`<text class="cadence" x="${item.column.x.toFixed(2)}" y="${bottom.toFixed(2)}">${escape(item.text)}</text>`));
    }
    const number = system.bars[0].number + (view.bars[0] < Math.round(16 * view.meter[0] / view.meter[1]) ? 0 : 1);
    if (system.number > 0) parts.push(`<text class="number" x="0" y="-6">${number}</text>`);

    system.y = y - top + 4;                                // Oberkante des ersten Liniensystems im Bild
    system.top = y;
    system.height = bottom - top + 12;
    system.staffHeight = lastStaff;
    out.push(`<g transform="translate(1 ${system.y.toFixed(2)})">${parts.join('')}</g>`);
    y += system.height + 14;
  }

  const height = Math.max(y, 60);
  container.innerHTML = `<svg viewBox="0 0 ${(width + 2).toFixed(1)} ${height.toFixed(1)}" width="${((width + 2) * zoom).toFixed(1)}" height="${(height * zoom).toFixed(1)}" role="img" aria-label="${escape(options.label || 'Noten')}">` +
    `<g class="marks"></g><rect class="cursor" width="3" height="10" visibility="hidden" rx="1.5"/>${out.join('')}</svg>`;
  const svg = container.firstElementChild, cursor = svg.querySelector('.cursor');
  const notes = [...svg.querySelectorAll('.note')].map(element => ({
    element, voice: Number(element.dataset.voice), start: Number(element.dataset.start), step: Number(element.dataset.step),
    end: Number(element.dataset.end) }));

  function positionIn(system, step) {
    const stops = system.stops;
    for (let i = 1; i < stops.length; i++) {
      if (step < stops[i][0]) {
        const [[s0, x0], [s1, x1]] = [stops[i - 1], stops[i]];
        return x0 + (x1 - x0) * Math.max(0, step - s0) / (s1 - s0);
      }
    }
    return system.end;
  }

  /* Die Rasterstelle unter dem Zeiger und ob er hinter dem letzten Ton steht. */
  function under(event) {
    const box = svg.getBoundingClientRect();
    const x = (event.clientX - box.left) / zoom, py = (event.clientY - box.top) / zoom;
    const system = systems.find(s => py < s.top + s.height + 14) || systems[systems.length - 1];
    const stops = system.stops.slice(0, -1);
    const [step] = stops.reduce((a, b) => Math.abs(b[1] + HEAD / 2 - x) < Math.abs(a[1] + HEAD / 2 - x) ? b : a);
    return [step, x > system.end + 6 && system.last];
  }

  let dragged = false;
  if (options.onPick && systems.length) {
    svg.addEventListener('click', event => {
      if (dragged) return;                       // Das Loslassen nach dem Ziehen ist kein Klick
      const note = event.target.closest('.note');
      options.onPick(...under(event), note && { voice: Number(note.dataset.voice), start: Number(note.dataset.start) });
    });
  }
  if (options.onLine && systems.length) svg.addEventListener('dblclick', event => options.onLine(under(event)[0]));
  if (options.onDrag && systems.length) {
    svg.addEventListener('pointerdown', event => {
      dragged = false;
      if (event.button !== 0 || event.pointerType === 'touch') return;      // Auf dem Bildschirm rollt Ziehen die Seite
      const [first] = under(event);
      const report = (at, done) => { const [step] = under(at); options.onDrag(Math.min(first, step), Math.max(first, step), done); };
      const move = at => {
        if (!dragged && Math.hypot(at.clientX - event.clientX, at.clientY - event.clientY) < 6) return;
        dragged = true;
        report(at, false);
      };
      addEventListener('pointermove', move);
      addEventListener('pointerup', at => { removeEventListener('pointermove', move); if (dragged) report(at, true); }, { once: true });
    });
  }

  return {
    /* Wiedergabestelle (Bruchteil einer Rasterstelle) oder null; Returns: Lage der Zeile im Fenster, wenn sie wechselt */
    setCursor(step) {
      const system = step === null ? null : systems.find(s => step < s.to) || systems[systems.length - 1];
      if (!system) { cursor.setAttribute('visibility', 'hidden'); notes.forEach(note => note.element.classList.remove('on')); this.line = null; return null; }
      cursor.setAttribute('visibility', 'visible');
      cursor.setAttribute('x', (positionIn(system, step) + HEAD / 2 - 0.5).toFixed(2));
      cursor.setAttribute('y', (system.y - 8).toFixed(2));
      cursor.setAttribute('height', (system.staffHeight + 16).toFixed(2));
      const now = Math.floor(step + 1e-6);
      if (now !== this.now) { this.now = now; notes.forEach(note => note.element.classList.toggle('on', note.step <= now && now < note.end)); }
      if (this.line === system) return null;
      this.line = system;
      const box = svg.getBoundingClientRect();
      return { top: box.top + system.top * zoom, bottom: box.top + (system.top + system.height) * zoom };
    },
    /* Der gewählte Ton: was zwischen from und to beginnt, mit voice nur in dieser Stimme */
    select(from, to, voice = null) {
      notes.forEach(note => note.element.classList.toggle('sel', from !== null && (voice === null ? note.step >= from && note.step < to
        : note.voice === voice && note.start >= from && note.start < to)));
    },
    /* Unterlegt die Rasterstellen from bis vor to; ohne Angabe nichts */
    mark(from = null, to = null) {
      svg.querySelector('.marks').innerHTML = from === null ? '' : systems.filter(system => from < system.to && to > system.from).map(system => {
        const left = positionIn(system, Math.max(from, system.from)) - 7, right = to < system.to ? positionIn(system, to) - 7 : system.end;
        return `<rect x="${left.toFixed(2)}" y="${(system.y - 10).toFixed(2)}" width="${(right - left).toFixed(2)}" height="${(system.staffHeight + 20).toFixed(2)}" rx="4"/>`;
      }).join('');
    },
    /* Färbt Töne, die anders sind: [[Stimme, Rasterstelle, an der der Ton beginnt]] */
    differ(others) {
      const wanted = new Set(others.map(([voice, start]) => `${voice}/${start}`));
      notes.forEach(note => note.element.classList.toggle('diff', wanted.has(`${note.voice}/${note.start}`)));
    },
    line: null, now: null,
  };
}
