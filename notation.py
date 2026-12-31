"""Notenbild und Export eines Chorsatzes: MusicXML, MIDI, LilyPond, PDF, MP3.

Eingabe ist das Token-Raster des Projekts (ein Token je Sechzehntel): die
Sopran-Quelle mit Taktart- und Tonart-Token und Taktstrichen, dazu die
Unterstimmen. Daraus entsteht ein Notenbild mit

  - Takten laut Quelle: Auftakt und unvollständiger Schlusstakt bleiben
    erhalten (vorher begann jeder Export mit einem vollen Takt, bei Chorälen
    mit Auftakt standen deshalb alle Taktstriche falsch),
  - Taktwechseln, abgelesen an den Taktlängen (bar_meters),
  - Vorzeichnung laut Tonart-Token und tonartgerechter Schreibweise der
    Vorzeichen (harmony.spell_midi; die Tokens kennen nur zwölf feste Namen),
  - Notenwerten, die an Taktstrichen und Schlägen geteilt und übergebunden sind,
  - Stimmnamen und Schlüsseln,
  - Akkordbezeichnungen über dem Satz (config.EXPORT_CHORD_SYMBOLS),
  - dem Liedtext unter dem Sopran und den Wiederholungszeichen, soweit das
    Verzeichnis der Choräle sie kennt (config.EXPORT_LYRICS),
  - Stufen unter dem Bass und den Schlussformeln an den Fermaten
    (config.EXPORT_ANALYSIS, analysis.py).

MusicXML und MIDI schreibt music21 (jede Stimme ein System, Tenor im
oktavierenden Violinschlüssel); den LilyPond-Quelltext schreibt dieses Modul
selbst (Chorsatz auf zwei Systemen wie in den gängigen Choralausgaben, oder
vier Systeme: config.LILYPOND_STAVES), das PDF setzt LilyPond daraus. Text,
Wiederholungszeichen und Analyse stehen in MusicXML, LilyPond und PDF; die
MIDI-Datei enthält nur die Töne, auf Wunsch mit den Wiederholungen
(config.PLAY_REPEATS, played_out). Aus ihr rendert MuseScore die MP3-Datei
(config.EXPORT_MP3, audio.py).

Der Liedtext kommt im Format des Verzeichnisses (bach_chorales.py): je
Textzeile ein String mit einem Wort je Einsatz des Soprans, '_' für einen Ton
ohne Silbe, ein '-' am Ende, wenn das Wort weitergeht, '_' im Wort für ein
Leerzeichen.
"""

import bisect
import itertools
import shutil
import subprocess
from pathlib import Path

import audio
import config as C
from analysis import cadence_rows, church_mode_note, comparison, degree_rows, off_tonic_close
from harmony import (CADENCE_NAMES, classify_pcs, key_name, key_signature, name_to_midi, parse_key, parse_mode,
                     spell_midi, spell_pitch_class)
from token_format import lower_voices

VOICE_NAMES = {4: ('Sopran', 'Alt', 'Tenor', 'Bass'), 3: ('Sopran', 'Alt', 'Bass'),
               2: ('Sopran', 'Bass'), 1: ('Sopran',)}

# Notenwerte in Sechzehnteln -> LilyPond-Dauer
LY_DURATION = {32: '\\breve', 24: '1.', 16: '1', 12: '2.', 8: '2', 6: '4.', 4: '4',
               3: '8.', 2: '8', 1: '16'}
# Klangklasse (harmony.classify_pcs) -> (LilyPond-Akkordzusatz, MusicXML-Akkordart);
# unvollständige Septakkorde heißen wie die vollständigen
CHORD_KINDS = {
    'Dur': ('', 'major'), 'Moll': (':m', 'minor'),
    'vermindert': (':dim', 'diminished'), 'uebermaessig': (':aug', 'augmented'),
    'Dom7': (':7', 'dominant-seventh'), 'Dom7o5': (':7', 'dominant-seventh'),
    'Moll7': (':m7', 'minor-seventh'), 'Moll7o5': (':m7', 'minor-seventh'),
    'Maj7': (':maj7', 'major-seventh'), 'Maj7o5': (':maj7', 'major-seventh'),
    'Halbverm7': (':m7.5-', 'half-diminished-seventh'),
    'Verm7': (':dim7', 'diminished-seventh'), 'MollMaj7': (':m7+', 'minor-major-seventh'),
}

# Raster, auf dem ein Notenwert beginnen darf (in Sechzehnteln ab Taktanfang):
# Viertel und größere Werte auf dem Schlag, punktierte Achtel ebenso
_GRID = {32: 32, 24: 24, 16: 8, 12: 4, 8: 4, 6: 4, 4: 4, 3: 4, 2: 2, 1: 1}

# Ab so vielen gleich langen Takten in Folge ist eine abweichende Taktlänge ein Taktwechsel, darunter ein
# unregelmäßiger Takt
METER_RUN = 3


# ====== VOM TOKEN-RASTER ZUM NOTENBILD ======

def split_duration(pos, length, rest=False):
    """Zerlegt eine Dauer (in Sechzehnteln), die an Taktposition pos beginnt,
    in notierbare Werte. Die Zerlegung zeigt die Schläge: Ein Ton, der neben
    dem Schlag beginnt, wird erst bis zum nächsten Schlag aufgefüllt. Einzige
    Ausnahme ist die Viertel-Synkope auf der zweiten Achtel (Achtel, Viertel,
    Achtel), solange sie nicht über eine Halbe-Grenze reicht."""
    chunks = []
    while length > 0:
        for value in LY_DURATION:
            if value > length:
                continue
            if pos % _GRID[value] == 0:
                break
            if (value == 4 and length == 4 and not rest and pos % 4 == 2
                    and pos // 8 == (pos + 3) // 8):
                break
        chunks.append(value)
        pos += value
        length -= value
    return chunks


def voice_events(tokens):
    """Tokens einer Stimme (eines je Sechzehntel) -> Ereignisse
    [Beginn, Länge, MIDI-Nummer oder None für Pause, Fermate]."""
    events = []
    for step, tok in enumerate(tokens):
        if tok == '_' and events:
            events[-1][1] += 1
            continue
        midi = None if tok == '_' else name_to_midi(tok.rstrip('^'))  # 'R' und Unbekanntes: Pause
        events.append([step, 1, midi, tok.endswith('^')])
    return events


def read_chorale(source, lower_voices, text=None, repeats=None):
    """Sopran-Quelle + Unterstimmen (je eine Token-Liste) -> Notenbild:

      meter:     (Zähler, Nenner) am Anfang
      meters:    [(Takt, (Zähler, Nenner))]: der Anfang und jeder Taktwechsel (bar_meters)
      signature: Zahl der Kreuze (negativ: Bes), None ohne Tonart-Token
      tonic:     Tonklasse der Tonika, None ohne Tonart-Token
      mode:      'major' | 'minor' | None: die Dur- oder Molltonart, in der
                 die Stufen gelesen werden (harmony.parse_key)
      final:     Tonklasse des Grundtons, wie das Tonart-Token ihn nennt; in
                 einer Kirchentonart ein anderer als die Tonika
      key_mode:  Modus, wie das Token ihn nennt (harmony.MODES)
      bars:      Taktlängen in Sechzehnteln, wie sie die Quelle vorgibt
      voices:    je Stimme eine Liste von Takten; je Takt die Stücke
                 (MIDI oder None, Länge in Sechzehnteln, übergebunden, Fermate)
      harmony:   der Klang jedes Schlags (beat_harmony)
      chords:    dasselbe als Akkordbezeichnungen: nur, wo der Klang wechselt
      onsets:    Rasterstellen, an denen ein Ton des Soprans einsetzt
      fermatas:  (Beginn, Länge) der Soprantöne unter einer Fermate
      lyrics:    je Textzeile eine Silbe (oder '_') je Einsatz des Soprans
      repeats:   {'start': Rasterstellen, 'end': Rasterstellen} der
                 Wiederholungszeichen

    text:    Liedtext im Format des Verzeichnisses der Choräle (Modulkopf)
    repeats: Wiederholungen als Paare (erster Ton, letzter Ton), gezählt über
             die Einsätze des Soprans ab 0
    """
    tokens = source.split()
    meter = (4, 4)
    for tok in tokens:
        if '/' in tok:
            try:
                meter = tuple(int(x) for x in tok.split('/'))
            except ValueError:
                pass
            break
    tonic, mode = parse_key(source)
    final, key_mode = parse_mode(source)

    bars, soprano, count = [], [], 0
    for tok in tokens:
        if '/' in tok or ':' in tok:
            continue
        if tok == '|':
            if count:
                bars.append(count)
            count = 0
            continue
        soprano.append(tok)
        count += 1
    if count:
        bars.append(count)

    steps = len(soprano)
    voices = [voice_events(soprano)]
    for voice in lower_voices:
        voices.append(voice_events((list(voice) + ['_'] * steps)[:steps]))
    # Schlusspausen entfallen: Das Stück endet mit dem letzten klingenden Ton.
    # Endet eine Stimme früher, wird ihr letzter Ton bis dorthin verlängert.
    end = max((e[0] + e[1] for events in voices for e in events if e[2] is not None), default=0)
    if end:
        for events in voices:
            while events and (events[-1][2] is None or events[-1][0] >= end):
                events.pop()
            if events:
                events[-1][1] = end - events[-1][0]
            else:
                events.append([0, end, None, False])
        kept = []
        for length in bars:
            if sum(kept) < end:
                kept.append(min(length, end - sum(kept)))
        bars = kept
    # die Fermate gilt dem ganzen Klang: auch die Unterstimmen bekommen sie,
    # auf dem Ton, der am Ende des Sopran-Fermatentons klingt
    for start, length, _, fermata in voices[0]:
        if fermata:
            last = start + length - 1
            for events in voices[1:]:
                for event in events:
                    if event[0] <= last < event[0] + event[1] and event[2] is not None:
                        event[3] = True

    meters = bar_meters(bars, meter)
    meter = meters[0][1]
    harmony = beat_harmony(voices, bars, meter)
    sung = [event for event in voices[0] if event[2] is not None]
    onsets = [event[0] for event in sung]
    marks = {'start': set(), 'end': set()}
    for first, last in repeats or []:
        if 0 <= first <= last < len(sung):
            if first:                   # am Anfang des Stücks steht kein Zeichen
                marks['start'].add(onsets[first])
            marks['end'].add(sung[last][0] + sung[last][1])
    return {
        'meter': meter,
        'meters': meters,
        'signature': key_signature(tonic, mode) if tonic is not None else None,
        'tonic': tonic,
        'mode': mode,
        'final': final,
        'key_mode': key_mode,
        'bars': bars,
        'voices': [_measures(events, bars) for events in voices],
        'harmony': harmony,
        'chords': changes_only(harmony),
        'onsets': onsets,
        'fermatas': [(event[0], event[1]) for event in sung if event[3]],
        'lyrics': [row for row in (_lyric_row(line, len(sung)) for line in text or []) if row],
        'repeats': marks,
    }


def _lyric_row(line, onsets):
    """Eine Textzeile -> je Einsatz des Soprans eine Silbe oder '_'; ohne die
    Leerstellen am Ende. Was über die Einsätze hinausgeht, entfällt."""
    row = line.split(' ')[:onsets]
    while row and row[-1] in ('_', ''):
        row.pop()
    return [syllable or '_' for syllable in row]


def beat_harmony(voices, bars, meter):
    """Der Klang jedes Schlags aus dem klingenden Satz: je Takt eine Liste von
    Abschnitten (Länge in Sechzehnteln, Akkord oder None), ein Abschnitt je
    Schlag. Akkord = (Grundton-Tonklasse, Klangklasse, Bass-Tonklasse).

    Bezeichnet werden nur terzgeschichtete Klänge mit mindestens drei
    klingenden Stimmen. Steht auf dem Schlag ein Vorhalt oder Durchgang, zählt
    der Klang auf der zweiten Achtel (die Auflösung)."""
    steps = sum(bars)
    sounding = [[None] * steps for _ in voices]
    for row, events in zip(sounding, voices):
        for start, length, midi, _ in events:
            row[start:start + length] = [midi] * length

    def label(step):
        pitches = [row[step] for row in sounding if row[step] is not None]
        if len(pitches) < 3:
            return None
        pcs = {p % 12 for p in pitches}
        name, root = classify_pcs(pcs)
        if name == 'Terz-Zweiklang':  # Grundton und Terz, Quinte fehlt
            name = 'Dur' if (root + 4) % 12 in pcs else 'Moll'
        if name not in CHORD_KINDS:
            return None
        bass = min(pitches) % 12
        if name in ('Verm7', 'uebermaessig'):  # symmetrische Klänge: der Basston gilt als Grundton
            root = bass
        return root, name, bass

    full = nominal_bar(meter)
    out, bar_start = [], 0
    for number, bar_length in enumerate(bars):
        # ein Auftakt endet auf einer Schlaggrenze, jeder andere Takt beginnt auf einer
        pos = 0
        shift = (full - bar_length) % 4 if number == 0 and bar_length < full else 0
        segments = []
        while pos < bar_length:
            length = min(4 - (pos + shift) % 4, bar_length - pos)
            step = bar_start + pos
            segments.append((length, label(step) or (label(step + 2) if length > 2 else None)))
            pos += length
        out.append(segments)
        bar_start += bar_length
    return out


def changes_only(bars):
    """Lässt in einer Folge von Abschnitten (Länge, Eintrag) je Takt jeden
    Eintrag weg, der dem zuletzt genannten gleicht: Eine Bezeichnung erscheint
    nur dort, wo sich etwas ändert."""
    out, last = [], None
    for segments in bars:
        row = []
        for length, item in segments:
            if item == last:
                item = None
            elif item is not None:
                last = item
            row.append((length, item))
        out.append(row)
    return out


def beat_chords(voices, bars, meter):
    """Akkordbezeichnungen aus dem klingenden Satz: wie beat_harmony, aber ein
    Akkord erscheint nur dort, wo er sich gegenüber dem zuletzt genannten
    ändert."""
    return changes_only(beat_harmony(voices, bars, meter))


def _measures(events, bars):
    """Verteilt die Ereignisse einer Stimme auf die Takte und zerlegt sie in
    notierbare, übergebundene Werte."""
    out = [[] for _ in bars]
    bar, bar_start = 0, 0
    for start, length, midi, fermata in events:
        pos = start
        while length > 0:
            while pos >= bar_start + bars[bar]:
                bar_start += bars[bar]
                bar += 1
            piece = min(length, bar_start + bars[bar] - pos)
            for chunk in split_duration(pos - bar_start, piece, rest=midi is None):
                length -= chunk
                out[bar].append((midi, chunk, midi is not None and length > 0, fermata))
                fermata = False
            pos += piece
    return out


def nominal_bar(meter):
    """Länge eines vollen Takts in Sechzehnteln."""
    return max(1, round(16 * meter[0] / meter[1]))


def bar_meters(bars, meter):
    """Die Taktarten eines Stücks: [(Index des Takts, (Zähler, Nenner))], zuerst
    die des Anfangs, dann jeder Wechsel.

    Die Quelle nennt nur eine Taktart; wo sie wechselt, zeigen die Taktlängen:
    METER_RUN gleich lange Takte in Folge, die nicht zur geltenden Taktart
    passen, stehen in einer neuen. Ein kürzerer Takt unmittelbar davor ist ihr
    Auftakt."""
    changes, full, index = [(0, meter)], nominal_bar(meter), 0
    while index < len(bars):
        length = bars[index]
        run = next((n for n, other in enumerate(bars[index:]) if other != length), len(bars) - index)
        if length != full and run >= METER_RUN:
            start = index - 1 if index and bars[index - 1] < min(length, full) else index
            unit = meter[1]
            while length * unit % 16:
                unit *= 2
            changes = [change for change in changes if change[0] < start] + [(start, (length * unit // 16, unit))]
            full = length
        index += run
    return changes


def has_pickup(chorale):
    return len(chorale['bars']) > 1 and chorale['bars'][0] < nominal_bar(chorale['meter'])


# ====== WIEDERHOLUNGEN ======

def played_parts(chorale):
    """Die Stücke, die nacheinander klingen, wenn die Wiederholungen gespielt werden: [(von, bis vor)] in Rasterstellen.
    Nach jedem geht es zum Anfang des wiederholten Teils zurück; das letzte reicht bis zum Schluss.

    Vor und nach dem Rücksprung stehen zusammen ganze Takte. Dafür zählt eine Pause am Rand des Teils, wo es nötig ist,
    zu ihm oder nicht: Die Zeichen stehen immer unmittelbar bei den Tönen."""
    marks, meters = chorale['repeats'], chorale['meters']
    lines = list(itertools.accumulate(chorale['bars'], initial=0))
    silent = [midi is None for bar in chorale['voices'][0] for midi, length, *_ in bar for _ in range(length)]
    end = len(silent)

    def sounding(step):
        return next((at for at in range(step, end) if not silent[at]), end)

    def quiet(step):
        return next((at for at in range(step, 0, -1) if not silent[at - 1]), 0)

    def fits(jump):
        stop, start = jump
        bar = bisect.bisect_right(lines, start)
        full = nominal_bar([meter for number, meter in meters if number < bar][-1])
        return (stop - lines[bisect.bisect_left(lines, stop) - 1] + lines[bar] - start) % full == 0
    parts, begin = [], 0
    for stop in sorted(marks['end']):
        start = max(step for step in (0, *marks['start'], *marks['end']) if step < stop)
        jumps = itertools.product((stop, sounding(stop)), (start, quiet(start), sounding(start)))
        stop, start = next(filter(fits, jumps), (stop, start))
        parts.append((begin, stop))
        begin = start
    return parts + [(begin, end)]


def played_out(chorale):
    """Das Notenbild für den Klang mit ausgeschriebenen Wiederholungen (played_parts): Takte, Taktarten, Stimmen, Einsätze
    und Fermaten."""
    out = {'meter': chorale['meter'], 'signature': chorale['signature'], 'bars': [], 'meters': [],
           'voices': [[] for _ in chorale['voices']], 'onsets': [], 'fermatas': []}
    for begin, stop in played_parts(chorale):
        shift, step = sum(out['bars']) - begin, 0
        out['onsets'] += [at + shift for at in chorale['onsets'] if begin <= at < stop]
        out['fermatas'] += [(at + shift, length) for at, length in chorale['fermatas'] if begin <= at < stop]
        for number, length in enumerate(chorale['bars']):
            meter = dict(chorale['meters']).get(number) or meter
            first, last = max(step, begin), min(step + length, stop)
            if first < last:
                if not out['meters'] or out['meters'][-1][1] != meter:
                    out['meters'].append((len(out['bars']), meter))
                out['bars'].append(last - first)
                for played, voice in zip(out['voices'], chorale['voices']):
                    played.append(_pieces_between(voice[number], step, first, last))
            step += length
        for voice in out['voices']:             # Über den Rücksprung klingt kein Ton weiter
            midi, length, _, fermata = voice[-1][-1]
            voice[-1][-1] = (midi, length, False, fermata)
    return out


def _pieces_between(pieces, start, first, last):
    """Die Stücke eines Takts, der an der Rasterstelle start beginnt, von first bis vor last."""
    out = []
    for piece in _cut_pieces(pieces, start, {first, last}):
        if first <= start < last:
            out.append(piece)
        start += piece[1]
    return out


# ====== LILYPOND ======

def ly_pitch(midi, signature):
    """MIDI-Nummer -> LilyPond-Tonname mit deutschen Notennamen und absoluter
    Oktave (c' = eingestrichenes c): fis', b, es'', h,"""
    name = spell_midi(midi, signature or 0)
    letter, accidentals, octave = name[0], name[1:].rstrip('0123456789'), int(name.lstrip('ABCDEFG#-'))
    alter = accidentals.count('#') - accidentals.count('-')
    return _ly_name(letter, alter) + ("'" * (octave - 3) if octave >= 3 else ',' * (3 - octave))


def _ly_name(letter, alter):
    if letter == 'B':
        return {-2: 'heses', -1: 'b', 0: 'h', 1: 'his', 2: 'hisis'}[alter]
    base = letter.lower()
    if alter >= 0:
        return base + 'is' * alter
    if letter in 'EA':  # es, as, eses, asas
        return base + 's' + ('es' if letter == 'E' else 'as') * (-alter - 1)
    return base + 'es' * -alter


def _ly_key(signature, mode):
    position = signature + (3 if mode == 'minor' else 0)  # Platz der Tonika auf der Quintenreihe
    letter, alter = 'FCGDAEB'[(position + 1) % 7], (position + 1) // 7
    return f"\\key {_ly_name(letter, alter)} \\{'minor' if mode == 'minor' else 'major'}"


def _ly_voice(chorale, index, fermata):
    """Noten einer Stimme, ein Takt je Zeile. fermata: '^', '_' oder None
    (Fermaten dieser Stimme über/unter dem System oder gar nicht). Die
    Wiederholungszeichen stehen im Sopran und gelten für alle Stimmen."""
    meters = dict(chorale['meters'])
    lines = []
    last = len(chorale['bars']) - 1
    marks = chorale.get('repeats') if index == 0 else None
    starts, ends = (marks['start'], marks['end']) if marks else ((), ())
    step = 0
    for number, (bar_length, pieces) in enumerate(zip(chorale['bars'], chorale['voices'][index])):
        prefix = ''
        if number in meters:
            full = current = nominal_bar(meters[number])
            if number:
                prefix = '\\time {}/{} '.format(*meters[number])
        if number in meters and bar_length < full and last > 0:
            prefix += f'\\partial 16*{bar_length} '
        elif bar_length != current and not (number == last and bar_length < current):
            # unregelmäßiger Takt in der Quelle: Taktlänge von Hand setzen
            prefix = f'\\set Timing.measureLength = #(ly:make-moment {bar_length}/16) '
            current = bar_length
        notes = []
        for midi, length, tied, has_fermata in pieces:
            if step in ends or step in starts:
                sign = ':|.|:' if step in ends and step in starts else ':|.' if step in ends else '.|:'
                notes.append(f'\\bar "{sign}"')
            text = ('r' if midi is None else ly_pitch(midi, chorale['signature'])) + LY_DURATION[length]
            if has_fermata and fermata and midi is not None:
                text += fermata + '\\fermata'
            notes.append(text + ('~' if tied else ''))
            step += length
        closing = (' \\bar ":|."' if step in ends else ' \\bar "|."') if number == last else ' |'
        lines.append('  ' + prefix + ' '.join(notes) + closing)
    return '\n'.join(lines)


def _ly_lyrics(row):
    """Eine Textzeile (je Einsatz des Soprans eine Silbe oder '_') als Inhalt
    von \\lyricmode: Trennstriche im Wort, eine Linie hinter einer Silbe, die
    über mehrere Töne gesungen wird."""
    items = []
    for index, syllable in enumerate(row):
        if syllable == '_':
            items.append('_')
            continue
        word = syllable.rstrip('-').replace('_', ' ').replace('\\', '').replace('"', "'")
        items.append(f'"{word}"')
        if syllable.endswith('-'):
            items.append('--')
        elif index + 1 < len(row) and row[index + 1] == '_':
            items.append('__')
    return ' '.join(items)


def _ly_numeral(label):
    """(Stufe, Zeichen, Ziffern) -> LilyPond-Markup: Vorzeichen der Stufe als
    Notenvorzeichen, Zeichen und Ziffern hochgestellt, zwei Ziffern
    übereinander wie im Generalbass."""
    degree, sign, figures = label
    parts = []
    if degree[0] in 'b#':
        parts.append('\\raise #0.6 \\fontsize #-3 ' + ('\\flat' if degree[0] == 'b' else '\\sharp'))
        degree = degree[1:]
    parts.append(f'"{degree}"')
    sign = '°' if sign == 'o' else sign
    if len(figures) == 2:
        if sign:
            parts.append(f'\\super "{sign}"')
        parts.append("\\raise #1.7 \\fontsize #-4 \\override #'(baseline-skip . 1.5) "
                     f'\\column {{ "{figures[0]}" "{figures[1]}" }}')
    elif sign or figures:
        parts.append(f'\\super "{sign}{figures}"')
    return parts[0] if len(parts) == 1 else '\\markup \\concat { ' + ' '.join(parts) + ' }'


def _ly_row(chorale, rows, render):
    """Eine Zeile unter dem System als \\lyricmode mit Dauern, ein Takt je
    Zeile. rows: je Takt die Abschnitte (Länge, Eintrag oder None); render
    macht aus einem Eintrag das Markup."""
    lines = []
    for segments in rows:
        items = [f'\\skip {LY_DURATION[length]}' if entry is None else render(entry) + LY_DURATION[length]
                 for length, entry in segments]
        lines.append('  ' + ' '.join(items))
    return '\n'.join(lines)


def _ly_chords(chorale):
    """Akkordbezeichnungen als \\chordmode-Zeile, ein Takt je Zeile."""
    signature = chorale['signature'] or 0
    full = nominal_bar(chorale['meter'])
    lines = []
    for number, segments in enumerate(chorale['chords']):
        bar_length = sum(length for length, _ in segments)
        items = [f'\\partial 16*{bar_length}'] if number == 0 and has_pickup(chorale) and bar_length < full else []
        for length, chord in segments:
            if chord is None:
                items.append('s' + LY_DURATION[length])
                continue
            root, name, bass = chord
            text = _ly_name(*spell_pitch_class(root, signature)) + LY_DURATION[length] + CHORD_KINDS[name][0]
            if bass != root:
                text += '/' + _ly_name(*spell_pitch_class(bass, signature))
            items.append(text)
        lines.append('  ' + ' '.join(items))
    return '\n'.join(lines)


def _ly_header(title, landscape=False, subtitle=None, composer=None, poet=None):
    """Kopf einer LilyPond-Datei. subtitle steht unter dem Titel (etwa die
    BWV-Nummer), composer rechts darüber (von wem der Satz ist), poet links."""
    paper = ['#(set-default-paper-size "a4landscape")'] if landscape else []
    fields = [('title', title or '')] + [(name, text) for name, text in (('subtitle', subtitle), ('composer', composer),
                                                                         ('poet', poet)) if text]
    return ['\\version "2.24.0"', '\\language "deutsch"'] + paper + ['', '\\header {'] + [
        f'  {name} = "{text.replace(chr(34), "")}"' for name, text in fields] + ['  tagline = ##f', '}', '']


def _staff_count(chorale, staves):
    """Zahl der Systeme je Satz: 2 oder 4; bei anderer Stimmenzahl eines je Stimme."""
    voices = len(chorale['voices'])
    return (staves or C.LILYPOND_STAVES) if voices == 4 else voices


def _ly_suffix(number):
    """0, 1, 2, ... -> A, B, ..., Z, BA, ...: LilyPond-Variablen dürfen nur Buchstaben enthalten."""
    suffix = ''
    while True:
        suffix = chr(65 + number % 26) + suffix
        number //= 26
        if not number:
            return suffix


def _ly_variables(chorale, staves, suffix='', first_bar=None):
    """Variablen eines Satzes (Tonart und Takt, Stimmen, Akkorde).

    suffix:    Anhang an die Variablennamen, damit mehrere Sätze in einer
               Datei stehen können
    first_bar: Nummer des ersten vollen Takts. Ein Ausschnitt zählt damit wie
               der ganze Satz.
    Returns (Zeilen, Stimmennamen, Variablennamen, 'gibt es Akkorde?')"""
    voices = len(chorale['voices'])
    names = VOICE_NAMES.get(voices, tuple(f'Stimme {i + 1}' for i in range(voices)))
    variables = [name.lower().replace(' ', '') for name in names]
    variables = [''.join(ch if ch.isalpha() else 'abcdefghij'[int(ch)] for ch in v) + suffix for v in variables]

    meter = chorale['meter']
    key = _ly_key(chorale['signature'], chorale['mode']) if chorale['signature'] is not None else ''
    # \bar "" am Anfang: Nur an einem Taktstrich kann eine Taktnummer stehen
    number = f' \\set Score.currentBarNumber = #{int(first_bar)} \\bar ""' if first_bar is not None else ''
    out = [f'global{suffix} = {{ {key} \\time {meter[0]}/{meter[1]}{number} }}'.replace('{  ', '{ '), '']

    fermatas = ['^', None, None, '_'] if staves == 2 else ['^'] * voices
    for index, variable in enumerate(variables):
        out += [f'{variable} = {{', _ly_voice(chorale, index, fermatas[index]), '}', '']

    chords = bool(C.EXPORT_CHORD_SYMBOLS and any(chord for bar in chorale['chords'] for _, chord in bar))
    if chords:
        out += [f'akkorde{suffix} = \\chordmode {{', _ly_chords(chorale), '}', '']
    return out, names, variables, chords


def _ly_group(names, variables, staves, suffix='', chords=False, label=None, lyrics=(), below=()):
    """Akkordzeile und Chorsystem eines Satzes. label: Name der Fassung; er
    steht dann links vor der Gruppe, an der Stelle der Stimmennamen. lyrics:
    Variablen der Textzeilen, sie stehen unter dem System des Soprans; below:
    (Variable, Einstellungen) der Zeilen unter dem untersten System."""
    out = [f'  \\new ChordNames {{ \\germanChords \\akkorde{suffix} }}'] if chords else []
    # nur eine benannte Stimme kann Text tragen
    soprano = f'\\new Voice = "sopran{suffix}"' if lyrics else '\\new Voice'
    text_lines = [f'    \\new Lyrics \\lyricsto "sopran{suffix}" \\{variable}' for variable in lyrics]
    if label is None:
        out += ['  \\new ChoirStaff <<']
    else:
        out += [f'  \\new ChoirStaff \\with {{ instrumentName = "{label}" shortInstrumentName = "{label}" }} <<']
    if staves == 2:
        for (upper, lower), clef in (((0, 1), 'treble'), ((2, 3), 'bass')):
            name = f'\\markup \\center-column {{ "{names[upper]}" "{names[lower]}" }}'
            out += [f'    \\new Staff \\with {{ instrumentName = {name} }} <<' if label is None else '    \\new Staff <<',
                    f'      \\clef {clef} \\global{suffix}',
                    f'      {soprano if upper == 0 else chr(92) + "new Voice"} {{ \\voiceOne \\{variables[upper]} }}',
                    f'      \\new Voice {{ \\voiceTwo \\{variables[lower]} }}',
                    '    >>']
            out += text_lines if upper == 0 else []
    else:
        for index, (name, variable) in enumerate(zip(names, variables)):
            clef = 'bass' if name == 'Bass' else '"treble_8"' if name == 'Tenor' else 'treble'
            music = f'{soprano} {{ \\{variable} }}' if index == 0 and lyrics else f'\\{variable}'
            out += [f'    \\new Staff \\with {{ instrumentName = "{name}" }} {{' if label is None else '    \\new Staff {',
                    f'      \\clef {clef} \\global{suffix} {music}',
                    '    }']
            out += text_lines if index == 0 else []
    out += [f'    \\new Lyrics \\with {{ {settings} }} \\{variable}' for variable, settings in below]
    return out + ['  >>']


def _ly_analysis(chorale):
    """Stufen unter dem Bass und Schlussformeln an den Fermaten.
    Returns (Variablen als Zeilen, [(Variable, Einstellungen)] der Zeilen
    unter dem System, Legende als Zeilen); alles leer ohne Tonart oder ohne
    einen einzigen Terzklang."""
    degrees = degree_rows(chorale)
    if not any(label for row in degrees for _, label in row):
        return [], [], []
    key = key_name(chorale['tonic'], chorale['mode'])
    left = '\\override LyricText.self-alignment-X = #LEFT'
    out = ['stufen = \\lyricmode {', _ly_row(chorale, degrees, _ly_numeral), '}', '']
    below = [('stufen', f'\\consists "Instrument_name_engraver" instrumentName = "{key}:" {left}')]
    legend = f'Stufen in {key}: Kleinbuchstaben heißen Mollterz, die Ziffern sind die des Generalbasses.'
    church = church_mode_note(chorale)
    if church:
        legend = f'{church} {legend}'
    cadences = cadence_rows(chorale)
    used = [label for row in cadences for _, label in row if label]
    if used:
        out += ['schluesse = \\lyricmode {',
                _ly_row(chorale, cadences, lambda label: f'\\markup \\italic "{label}"'), '}', '']
        below.append(('schluesse', left))
        names = [f'{short} {name}' for short, name in CADENCE_NAMES.items()
                 if any(label.split()[0] == short for label in used)]
        if any('(' in label for label in used):
            names[0] += ' (in Klammern die Stufe, auf der er steht)'
        legend += ' ' + ', '.join(names) + '.'
    close = off_tonic_close(chorale)
    if close:
        legend += f' Der Satz schließt auf {close}, nicht auf dem Grundton der Tonart.'
    return out, below, ['', f'\\markup \\small \\wordwrap-string "{legend}"', '']


# Nummer an jedem vollen Takt (nicht am Auftakt), im Kästchen: So ist sie neben den Akkordbezeichnungen nicht mit einer
# Ziffer zu verwechseln.
_LY_BAR_NUMBERS = (
    '    \\context {', '      \\Score',
    '      barNumberVisibility = #(lambda (number position) (= (ly:moment-main-numerator position) 0))',
    '      \\override BarNumber.break-visibility = ##(#f #t #t)',
    '      \\override BarNumber.stencil = #(make-stencil-boxer 0.1 0.25 ly:text-interface::print)', '    }')


def line_starts(chorale):
    """Rasterstellen, an denen die Zeilen beginnen: am ersten Ton und an jedem nach einer Fermate."""
    onsets, ends = chorale['onsets'], [start + length for start, length in chorale['fermatas']]
    return onsets[:1] + [next(onset for onset in onsets if onset >= end) for end in ends if end <= onsets[-1]]


def _time_rows(chorale, tempo):
    """Je Takt (Länge, Zeit in der Klangdatei wie '0:06' oder None) zu jedem Ton des Soprans; die Zeit steht am Anfang
    jeder Zeile."""
    starts, rows, step = set(line_starts(chorale)), [], 0
    for bar in chorale['voices'][0]:
        row = []
        for _, length, *_ in bar:
            seconds = int(played_at(chorale, step, tempo))
            row.append((length, f'{seconds // 60}:{seconds % 60:02d}' if step in starts else None))
            step += length
        rows.append(row)
    return rows


def lilypond_source(chorale, title=None, staves=None, subtitle=None, composer=None, tempo=None):
    """LilyPond-Quelltext des Satzes. staves=2: Sopran+Alt und Tenor+Bass auf
    je einem System; staves=4: jede Stimme auf eigenem System. tempo: Viertel
    je Minute der Klangdatei; dann steht über jeder Zeile, wann sie dort
    beginnt, und an jedem Takt seine Nummer."""
    staves = _staff_count(chorale, staves)
    out, names, variables, chords = _ly_variables(chorale, staves)
    out = _ly_header(title, subtitle=subtitle, composer=composer) + out
    lyrics = [f'text{_ly_suffix(number)}' for number in range(len(chorale.get('lyrics') or []))]
    for variable, row in zip(lyrics, chorale.get('lyrics') or []):
        out += [f'{variable} = \\lyricmode {{', '  ' + _ly_lyrics(row), '}', '']
    rows, below, legend = _ly_analysis(chorale) if C.EXPORT_ANALYSIS else ([], [], [])
    out += rows
    if tempo:
        out += ['zeiten = \\lyricmode {', _ly_row(chorale, _time_rows(chorale, tempo),
                                               lambda time: f'\\markup \\bold "{time}"'), '}', '']
    out += ['\\score {', '  <<'] if chords or tempo else ['\\score {']
    out += ['  \\new Lyrics \\with { \\override LyricText.self-alignment-X = #LEFT } \\zeiten'] if tempo else []
    out += _ly_group(names, variables, staves, chords=chords, lyrics=lyrics, below=below)
    out += ['  >>'] if chords or tempo else []
    layout = ['  \\layout {', '    indent = 18\\mm', *_LY_BAR_NUMBERS, '  }'] if tempo else \
        ['  \\layout { indent = 18\\mm }']
    return '\n'.join(out + layout + ['}'] + (legend or ['']))


def lilypond_sheet(chorale, numbers, title=None, composer=None, poet=None, others=()):
    """LilyPond-Quelltext eines Liedblatts (song_sheet.py): eine Melodie und alle ihre Textzeilen. numbers: je Textzeile
    die Nummer der Strophe, die mit ihr beginnt, oder None; others: [(Nummer, Verse)] der Strophen, die nur als Text unter
    der Melodie stehen."""
    out, _, (melody,), _ = _ly_variables(chorale, 1)
    out, sung = _ly_header(title, composer=composer, poet=poet) + out, []
    for place, (number, row) in enumerate(zip(numbers, chorale['lyrics'])):
        variable = f'text{_ly_suffix(place)}'
        out += [f'{variable} = \\lyricmode {{', '  ' + _ly_lyrics(row), '}', '']
        name = f'\\markup \\bold "{number}."' if number else '""'
        # vor jeder Strophe etwas mehr Abstand als zwischen den Durchgängen einer Wiederholung
        apart = 2.8 if None not in numbers else 3.1 if number else 2.6
        sung += [f'    \\new Lyrics \\with {{ instrumentName = {name} shortInstrumentName = {name}',
                 '      \\override InstrumentName.self-alignment-X = #RIGHT',
                 f'      \\override VerticalAxisGroup.nonstaff-nonstaff-spacing.minimum-distance = #{apart} }}',
                 f'      \\lyricsto "melodie" \\{variable}']
    indent = '7\\mm' if any(numbers) else '0'
    out += ['\\paper { ragged-bottom = ##t system-system-spacing.padding = #2.5 }', '', '\\score {', '  <<',
            f'    \\new Staff {{ \\clef treble \\global \\new Voice = "melodie" {{ \\{melody} }} }}', *sung, '  >>',
            f'  \\layout {{ indent = {indent} short-indent = {indent}',
            '    \\context { \\Score \\remove "Bar_number_engraver" }',
            '    \\context { \\Lyrics \\override LyricHyphen.minimum-distance = #1 } }', '}', '']      # Trennstriche immer
    cells = []
    for number, verses in others:
        lines = ' '.join('"{}"'.format(verse.replace('\\', '').replace('"', "'")) for verse in verses)
        cells.append(f'  \\column {{ \\line {{ "{number}." \\column {{ {lines} }} }} \\vspace #0.6 }}')
    if cells:
        out += ['\\markup \\vspace #1', '\\markup \\italic "Diese Strophen passen nicht genau auf die Melodie:"',
                '\\markup \\vspace #0.5', "\\markuplist \\override #'(padding . 6) \\table #'(-1 -1) {", *cells,
                *(['  ""'] if len(cells) % 2 else []), '}', '']
    return '\n'.join(out)


def lilypond_comparison(sections, title=None, first_bar=None, staves=None, subtitle=None):
    """LilyPond-Quelltext für dieselbe Stelle in mehreren Fassungen (excerpts.py):
    ein einziges Notenbild, in dem die Fassungen als Gruppen untereinander
    stehen. Jeder Schlag steht so in allen Fassungen an derselben Stelle der
    Zeile, und ein Zeilenumbruch trifft alle Fassungen am selben Takt.

    sections:  Liste von (Name der Fassung, Notenbild aus read_chorale); alle
               mit derselben Taktfolge
    first_bar: Nummer des ersten vollen Takts; jeder volle Takt bekommt dann
               seine Nummer, gezählt wie im ganzen Satz
    subtitle:  Zeile unter dem Titel (etwa die Stelle des Ausschnitts)

    Bis zu vier Fassungen stehen auf einer Seite im Querformat."""
    if len({(tuple(chorale['meter']), tuple(chorale['bars'])) for _, chorale in sections}) != 1:
        raise ValueError("Die Fassungen haben nicht dieselbe Taktfolge")
    labels = [label.replace('"', '') for label, _ in sections]
    out = _ly_header(title, landscape=len(sections) <= 4, subtitle=subtitle)
    groups = []
    for number, (label, (_, chorale)) in enumerate(zip(labels, sections)):
        suffix = _ly_suffix(number)
        count = _staff_count(chorale, staves)
        lines, names, variables, chords = _ly_variables(chorale, count, suffix, first_bar)
        out += lines
        groups += _ly_group(names, variables, count, suffix, chords, label=label)
    indent = max(18, round(2.1 * max(len(label) for label in labels) + 4))   # Platz für den längsten Namen
    out += ['\\score {', '  <<'] + groups + ['  >>', '  \\layout {', f'    indent = {indent}\\mm',
            f'    short-indent = {indent}\\mm',
            '    \\context { \\ChoirStaff \\consists "Instrument_name_engraver" }']
    if first_bar is not None:
        out += _LY_BAR_NUMBERS
    return '\n'.join(out + ['  }', '}', ''])


def render_pdf(ly_path):
    """Setzt eine .ly-Datei mit LilyPond zu PDF (gleicher Name, .pdf).
    Returns: Pfad des PDFs oder None, wenn LilyPond fehlt oder scheitert."""
    binary = shutil.which('lilypond')
    if binary is None:
        return None
    ly_path = Path(ly_path)
    try:
        result = subprocess.run(
            [binary, '--loglevel=ERROR', '-dno-point-and-click', '-o', str(ly_path.with_suffix('')), str(ly_path)],
            capture_output=True, text=True, timeout=180)
    except (OSError, subprocess.TimeoutExpired) as error:
        print(f"LilyPond: {error}")
        return None
    pdf = ly_path.with_suffix('.pdf')
    if result.returncode != 0 or not pdf.exists():
        print(f"LilyPond konnte {ly_path} nicht setzen: {result.stderr.strip()[:500]}")
        return None
    return pdf


# ====== MUSICXML / MIDI (music21) ======

def to_music21(chorale, title=None, chords=False, composer=None, annotations=False):
    """Notenbild -> music21-Score mit expliziten Takten (Auftakt als Takt 0).

    chords=True setzt die Akkordbezeichnungen über den Sopran; annotations=True
    den Liedtext unter den Sopran, die Wiederholungszeichen und (mit
    config.EXPORT_ANALYSIS) Stufen und Schlussformeln unter den Bass. Beides ist
    für MusicXML gedacht: Im MIDI-Export würden die Akkorde mitklingen.

    Ein Wiederholungszeichen mitten im Takt teilt ihn in zwei Takte derselben
    Nummer, wie es MusicXML verlangt; Töne, die darüber hinwegklingen, werden
    geteilt und übergebunden. Kurze Takte (Auftakt, Taktteile, Schlusstakt)
    bleiben kurz."""
    from music21 import bar, clef, expressions, harmony, key, metadata, meter, note, stream, tie

    voices = len(chorale['voices'])
    names = VOICE_NAMES.get(voices, tuple(f'Stimme {i + 1}' for i in range(voices)))
    pickup = has_pickup(chorale)
    meters = dict(chorale['meters'])
    marks = chorale.get('repeats') if annotations else None
    starts, ends = (marks['start'], marks['end']) if marks else (set(), set())
    lyrics = (chorale.get('lyrics') or []) if annotations else []
    below = _texts_below(chorale) if annotations and C.EXPORT_ANALYSIS else {}

    score = stream.Score()
    if title:
        score.insert(0, metadata.Metadata(title=title))
        if composer:
            score.metadata.composer = composer
    for index, (name, bars) in enumerate(zip(names, chorale['voices'])):
        part = stream.Part(id=name)
        part.partName = name
        part.partAbbreviation = name[0]
        tied_in = False
        step, onset = 0, 0
        open_word = [False] * len(lyrics)     # je Textzeile: geht das Wort der letzten Silbe weiter?
        for number, pieces in enumerate(bars):
            bar_start = step
            measure = stream.Measure(number=number if pickup else number + 1)
            measures = [(step, measure)]      # ein Takt der Quelle; mehrere, wenn ein Wiederholungszeichen ihn teilt
            if number == 0:
                measure.insert(0, clef.BassClef() if name == 'Bass'
                               else clef.Treble8vbClef() if name == 'Tenor' else clef.TrebleClef())
                if chorale['signature'] is not None:
                    measure.insert(0, key.KeySignature(chorale['signature']))
            if number in meters:
                measure.insert(0, meter.TimeSignature('{}/{}'.format(*meters[number])))
                full = nominal_bar(meters[number])
            for midi, length, tied, fermata in _cut_pieces(pieces, step, starts | ends):
                if step > bar_start and step in starts | ends:
                    measure = stream.Measure(number=measure.number)
                    measure.showNumber = stream.enums.ShowNumber.NEVER
                    measures.append((step, measure))
                if step == measures[-1][0] and step in starts:
                    measure.leftBarline = bar.Repeat(direction='start')
                if midi is None:
                    element = note.Rest()
                else:
                    element = note.Note(spell_midi(midi, chorale['signature'] or 0))
                    if tied or tied_in:
                        element.tie = tie.Tie('continue' if tied and tied_in else 'start' if tied else 'stop')
                    if fermata:
                        element.expressions.append(expressions.Fermata())
                        element.expressions[-1].type = 'upright'        # über dem System; music21 setzt sie darunter
                    if index == 0 and not tied_in:
                        for row, syllables in enumerate(lyrics):
                            syllable = syllables[onset] if onset < len(syllables) else '_'
                            if syllable != '_':
                                goes_on = syllable.endswith('-')
                                syllabic = (('middle' if goes_on else 'end') if open_word[row]
                                            else 'begin' if goes_on else 'single')
                                element.lyrics.append(note.Lyric(text=syllable.rstrip('-').replace('_', ' '),
                                                                 number=row + 1, syllabic=syllabic))
                                open_word[row] = goes_on
                        onset += 1
                tied_in = tied
                element.quarterLength = length / 4
                measure.append(element)
                step += length
                if step in ends:
                    measure.rightBarline = bar.Repeat(direction='end')

            def insert(at, element):
                """Setzt ein Zeichen an die Rasterstelle at, in den Takt, der sie enthält."""
                first, target = [(first, target) for first, target in measures if first <= at][-1]
                target.insert((at - first) / 4, element)

            if chords and name == names[0]:
                at = bar_start
                for length, chord in chorale['chords'][number]:
                    if chord is not None:
                        root, kind, bass = chord
                        insert(at, harmony.ChordSymbol(
                            root=_m21_name(root, chorale['signature']),
                            bass=_m21_name(bass, chorale['signature']), kind=CHORD_KINDS[kind][1]))
                    at += length
            if name == names[-1]:
                for at in sorted(at for at in below if bar_start <= at < step):
                    words = expressions.TextExpression(below[at])
                    words.placement = 'below'
                    insert(at, words)
            if pickup and number == 0:
                measures[0][1].showNumber = stream.enums.ShowNumber.NEVER  # MusicXML: implicit="yes"
            # Ein Auftakt endet mit dem vollen Takt, jeder andere kurze Takt beginnt mit ihm. Ohne die Angabe, was
            # vor und nach einem Taktteil fehlt, füllt music21 ihn beim Schreiben mit unsichtbaren Pausen auf.
            bar_offset = max(0, full - (step - bar_start)) if number in meters else 0
            for (first, measure), end in zip(measures, [first for first, _ in measures[1:]] + [step]):
                measure.paddingLeft = (bar_offset + first - bar_start) / 4
                measure.paddingRight = max(0, full - bar_offset - (end - bar_start)) / 4
                part.append(measure)
        score.insert(0, part)
    return score


def _cut_pieces(pieces, start, cuts):
    """Teilt die Stücke eines Takts, der an der Rasterstelle start beginnt, an
    den Stellen cuts: Ein Ton, der über eine solche Stelle klingt, wird zu
    zwei übergebundenen."""
    out, step = [], start
    for midi, length, tied, fermata in pieces:
        for cut in sorted(cut for cut in cuts if step < cut < step + length):
            out.append((midi, cut - step, midi is not None, fermata))
            fermata = False
            length -= cut - step
            step = cut
        out.append((midi, length, tied, fermata))
        step += length
    return out


def _texts_below(chorale):
    """Stufen und Schlussformeln als Text unter dem Bass: {Rasterstelle: Text}."""
    out = {}
    for rows, render in ((degree_rows(chorale), ''.join), (cadence_rows(chorale), str)):
        step = 0
        for segments in rows:
            for length, entry in segments:
                if entry is not None:
                    out[step] = f'{out[step]}  {render(entry)}' if step in out else render(entry)
                step += length
    return out


def _m21_name(pc, signature):
    letter, alter = spell_pitch_class(pc, signature or 0)
    return letter + ('#' * alter if alter > 0 else '-' * -alter)


# ====== EXPORT ======

def write_midi(chorale, path, title=None, composer=None, tempo=None):
    """Schreibt das Notenbild als MIDI-Datei. tempo: Viertel je Minute (None: 120). An den Fermaten hält der Satz an
    (config.FERMATA_HOLD); mit dem Faktor 1 bleibt die Datei, wie music21 sie schreibt."""
    score = to_music21(chorale, title, composer=composer)
    if tempo:
        from music21.tempo import MetronomeMark
        score.parts[0].getElementsByClass('Measure')[0].insert(0, MetronomeMark(number=tempo))
    score.write('midi', fp=str(path))
    if C.FERMATA_HOLD != 1:
        division, tracks = audio.read_midi(path)
        ends = [(start + length) / 4 for start, length in chorale['fermatas']]
        audio.write_midi(path, division, audio.with_fermatas(division, tracks, ends, C.FERMATA_HOLD))


def played_at(chorale, step, tempo=120):
    """Wann der Schritt in der MIDI-Datei beginnt (write_midi), in Sekunden."""
    held = sum(start + length <= step for start, length in chorale['fermatas'])
    return (step / 4 + held * (C.FERMATA_HOLD - 1)) * 60 / tempo


def compare_versions(source, versions, text=None, degrees=True):
    """Harmonische Analyse mehrerer Sätze derselben Melodie als Textzeilen
    (analysis.comparison). versions: [(Name, Satz als Token-Text)], Bachs Satz
    zuerst; text: Liedtext aus dem Verzeichnis der Choräle."""
    return comparison([(name, read_chorale(source, lower_voices(setting), text)) for name, setting in versions],
                      degrees=degrees)


def export_chorale(source, lower_voices, filename, title=None, subtitle=None, composer=None, text=None,
                   repeats=None, play_repeats=None):
    """Schreibt filename.mid und filename.mxl, dazu je nach config
    filename.ly (EXPORT_LILYPOND), filename.pdf (EXPORT_PDF) und filename.mp3
    (EXPORT_MP3). Fehlen die Programme dafür, bleibt nur die jeweilige Datei
    aus.

    title: Überschrift (Standard: der Dateiname); subtitle: Zeile darunter im
    Notenbild (etwa die BWV-Nummer); composer: von wem der Satz ist; text und
    repeats: Liedtext und Wiederholungen aus dem Verzeichnis der Choräle
    (config.EXPORT_LYRICS; Format bei read_chorale); play_repeats: ob die
    Wiederholungen in MIDI und MP3 klingen (None: config.PLAY_REPEATS).
    Returns: Liste der geschriebenen Dateien."""
    chorale = read_chorale(source, lower_voices, text, repeats)
    title = title if title is not None else Path(filename).name
    written = []

    sound = played_out(chorale) if (C.PLAY_REPEATS if play_repeats is None else play_repeats) else chorale
    write_midi(sound, filename + '.mid', title, composer)
    if not C.EXPORT_LYRICS:
        chorale = read_chorale(source, lower_voices)
    to_music21(chorale, title, chords=C.EXPORT_CHORD_SYMBOLS, composer=composer,
               annotations=True).write('musicxml', fp=filename + '.mxl')
    written += [filename + '.mid', filename + '.mxl']

    if C.EXPORT_LILYPOND or C.EXPORT_PDF:
        ly_path = Path(filename + '.ly')
        ly_path.write_text(lilypond_source(chorale, title, subtitle=subtitle, composer=composer), encoding='utf-8')
        written.append(str(ly_path))
        if C.EXPORT_PDF:
            pdf = render_pdf(ly_path)
            if pdf is not None:
                written.append(str(pdf))
            elif shutil.which('lilypond') is None:
                print("Kein PDF: `lilypond` ist nicht installiert (die .ly-Datei liegt vor).")

    if C.EXPORT_MP3:
        mp3 = audio.render_checked(filename + '.mid')
        if mp3 is not None:
            written.append(str(mp3))
        elif audio.musescore_binary() is None:
            print("Keine MP3-Datei: MuseScore ist nicht installiert (die .mid-Datei liegt vor).")
    return written
