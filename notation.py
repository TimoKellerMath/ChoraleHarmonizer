"""Notenbild und Export eines Chorsatzes: MusicXML, MIDI, LilyPond, PDF, MP3.

Eingabe ist das Token-Raster des Projekts (ein Token je Sechzehntel): die
Sopran-Quelle mit Taktart- und Tonart-Token und Taktstrichen, dazu die
Unterstimmen. Daraus entsteht ein Notenbild mit

  - Takten laut Quelle: Auftakt und unvollständiger Schlusstakt bleiben
    erhalten (vorher begann jeder Export mit einem vollen Takt, bei Chorälen
    mit Auftakt standen deshalb alle Taktstriche falsch),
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
MIDI-Datei enthält nur die Töne, einmal durchgespielt. Aus ihr rendert
MuseScore die MP3-Datei (config.EXPORT_MP3, audio.py).

Der Liedtext kommt im Format des Verzeichnisses (bach_chorales.py): je
Textzeile ein String mit einem Wort je Einsatz des Soprans, '_' für einen Ton
ohne Silbe, ein '-' am Ende, wenn das Wort weitergeht, '_' im Wort für ein
Leerzeichen.
"""

import shutil
import subprocess
from pathlib import Path

import config as C
from analysis import cadence_rows, church_mode_note, comparison, degree_rows, off_tonic_close
from audio import musescore_binary, render_checked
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

      meter:     (Zähler, Nenner)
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

    harmony = beat_harmony(voices, bars, meter)
    sung = [event for event in voices[0] if event[2] is not None]
    onsets = [event[0] for event in sung]
    marks = {'start': set(), 'end': set()}
    for first, last in repeats or []:
        if 0 <= first <= last < len(sung):
            marks['start'].add(onsets[first])
            marks['end'].add(sung[last][0] + sung[last][1])
    marks['start'].discard(0)           # am Anfang des Stücks steht kein Zeichen
    return {
        'meter': meter,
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


def has_pickup(chorale):
    return len(chorale['bars']) > 1 and chorale['bars'][0] < nominal_bar(chorale['meter'])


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
    full = nominal_bar(chorale['meter'])
    current = full
    lines = []
    last = len(chorale['bars']) - 1
    marks = chorale.get('repeats') if index == 0 else None
    starts, ends = (marks['start'], marks['end']) if marks else ((), ())
    step = 0
    for number, (bar_length, pieces) in enumerate(zip(chorale['bars'], chorale['voices'][index])):
        prefix = ''
        if number == 0 and bar_length < full and last > 0:
            prefix = f'\\partial 16*{bar_length} '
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


def _ly_header(title, landscape=False, subtitle=None, composer=None):
    """Kopf einer LilyPond-Datei. subtitle steht unter dem Titel (etwa die
    BWV-Nummer), composer rechts darüber (von wem der Satz ist)."""
    paper = ['#(set-default-paper-size "a4landscape")'] if landscape else []
    fields = [('title', title or '')] + [(name, text) for name, text in (('subtitle', subtitle), ('composer', composer))
                                         if text]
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


def lilypond_source(chorale, title=None, staves=None, subtitle=None, composer=None):
    """LilyPond-Quelltext des Satzes. staves=2: Sopran+Alt und Tenor+Bass auf
    je einem System; staves=4: jede Stimme auf eigenem System."""
    staves = _staff_count(chorale, staves)
    out, names, variables, chords = _ly_variables(chorale, staves)
    out = _ly_header(title, subtitle=subtitle, composer=composer) + out
    lyrics = [f'text{_ly_suffix(number)}' for number in range(len(chorale.get('lyrics') or []))]
    for variable, row in zip(lyrics, chorale.get('lyrics') or []):
        out += [f'{variable} = \\lyricmode {{', '  ' + _ly_lyrics(row), '}', '']
    rows, below, legend = _ly_analysis(chorale) if C.EXPORT_ANALYSIS else ([], [], [])
    out += rows
    out += ['\\score {', '  <<'] if chords else ['\\score {']
    out += _ly_group(names, variables, staves, chords=chords, lyrics=lyrics, below=below)
    out += ['  >>'] if chords else []
    return '\n'.join(out + ['  \\layout { indent = 18\\mm }', '}'] + (legend or ['']))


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
        # Nummer an jedem vollen Takt (nicht am Auftakt), im Kästchen: So ist
        # sie neben den Akkordbezeichnungen nicht mit einer Ziffer zu verwechseln.
        out += ['    \\context {', '      \\Score',
                '      barNumberVisibility = #(lambda (number position) (= (ly:moment-main-numerator position) 0))',
                '      \\override BarNumber.break-visibility = ##(#f #t #t)',
                '      \\override BarNumber.stencil = #(make-stencil-boxer 0.1 0.25 ly:text-interface::print)',
                '    }']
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
    geteilt und übergebunden."""
    from music21 import bar, clef, expressions, harmony, key, metadata, meter, note, stream, tie

    voices = len(chorale['voices'])
    names = VOICE_NAMES.get(voices, tuple(f'Stimme {i + 1}' for i in range(voices)))
    pickup = has_pickup(chorale)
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
                measure.insert(0, meter.TimeSignature(f"{chorale['meter'][0]}/{chorale['meter'][1]}"))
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
                measures[0][1].padAsAnacrusis()
                measures[0][1].showNumber = stream.enums.ShowNumber.NEVER  # MusicXML: implicit="yes"
            for _, measure in measures:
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

def compare_versions(source, versions, text=None, degrees=True):
    """Harmonische Analyse mehrerer Sätze derselben Melodie als Textzeilen
    (analysis.comparison). versions: [(Name, Satz als Token-Text)], Bachs Satz
    zuerst; text: Liedtext aus dem Verzeichnis der Choräle."""
    return comparison([(name, read_chorale(source, lower_voices(setting), text)) for name, setting in versions],
                      degrees=degrees)


def export_chorale(source, lower_voices, filename, title=None, subtitle=None, composer=None, text=None,
                   repeats=None):
    """Schreibt filename.mid und filename.mxl, dazu je nach config
    filename.ly (EXPORT_LILYPOND), filename.pdf (EXPORT_PDF) und filename.mp3
    (EXPORT_MP3). Fehlt LilyPond oder MuseScore, bleibt nur die jeweilige
    Datei aus.

    title: Überschrift (Standard: der Dateiname); subtitle: Zeile darunter im
    Notenbild (etwa die BWV-Nummer); composer: von wem der Satz ist; text und
    repeats: Liedtext und Wiederholungen aus dem Verzeichnis der Choräle
    (config.EXPORT_LYRICS; Format bei read_chorale).
    Returns: Liste der geschriebenen Dateien."""
    chorale = read_chorale(source, lower_voices, *((text, repeats) if C.EXPORT_LYRICS else ()))
    title = title if title is not None else Path(filename).name
    written = []

    to_music21(chorale, title, composer=composer).write('midi', fp=filename + '.mid')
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
        mp3 = render_checked(filename + '.mid')
        if mp3 is not None:
            written.append(str(mp3))
        elif musescore_binary() is None:
            print("Keine MP3-Datei: MuseScore ist nicht installiert (die .mid-Datei liegt vor).")
    return written
