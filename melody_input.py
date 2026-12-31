"""Eigene Melodien einlesen: Aus MusicXML oder Token-Text wird eine Quelle, wie der Datensatz sie hat.

chorale_harmonizer.py setzt damit Melodien, die nicht aus Bachs Chorälen
stammen:

    python chorale_harmonizer.py MELODIE.musicxml [weitere Dateien] [--key G:dorian] ...

Zwei Formate:

  .musicxml, .mxl, .xml   MusicXML, wie MuseScore es speichert. Die Melodie
                          ist die einzige Stimme oder die oberste.
  jede andere Endung      Text im Token-Format des Datensatzes
                          (token_format.py), ein Token je Sechzehntel:
                              # Kommentar
                              Titel: Morgenlied
                              Verfasser: N. N.
                              Text: Der Tag be- ginnt mit Licht
                              4/4 G:dorian G4 _ _ _ | G4 _ _ _ A4 _ _ _ B-4 _ _ _ C5 _ _ _ | D5^ _ _ _ ...
                          Töne heißen C, C#, D, E-, E, F, F#, G, G#, A, B-, B
                          mit Oktave (C4 ist das eingestrichene c, B das
                          deutsche h); '^' hinter dem Ton ist eine Fermate,
                          '_' hält den Ton, 'R' ist eine Pause, '|' ein
                          Taktstrich. '[:' und ':]' umschließen einen
                          wiederholten Teil ('[:' am Anfang darf fehlen).
                          Zeilen 'Titel:', 'Verfasser:', 'Text:' und
                          'Schlussklänge:' (wie --closes) davor sind
                          freiwillig; der Text hat ein Wort je Ton, '-' am
                          Ende, wenn das Wort weitergeht, '_' für einen Ton
                          ohne Silbe. Eine zweite Zeile 'Text:' gehört zum
                          zweiten Durchgang einer Wiederholung.

Was gelesen wird und was die Kommandozeile überschreibt (MelodyOptions):

  Taktart und Auftakt   aus Taktangabe und Taktstrichen; --meter und --upbeat
                        setzen die Taktstriche neu
  Fermaten              an den Zeilenenden. Ohne sie kennen Modell und Suche
                        keine Zeilen: Dann bricht das Einlesen ab und sagt,
                        was fehlt. --fermatas nennt die Töne (gezählt ab 1)
  Tonart mit Modus      der Grundton, auf dem der Satz schließen soll, und
                        Dur, Moll, dorisch, phrygisch oder mixolydisch
                        (--key F#:phrygian). MusicXML nennt den Modus nur,
                        wenn er in der Datei eigens gesetzt ist; die
                        Vorzeichnung allein ersetzt ihn nicht. Fehlt die
                        Tonart, wird sie aus der Melodie vorgeschlagen
                        (key_suggestion.py), und die Ausgabe sagt, wie oft
                        ein solcher Vorschlag trifft
  Schlussklänge         worauf eine Zeile schließen soll, wenn es nicht das
                        Modell entscheidet: --closes 2=G:major (Zeilen ab 1),
                        ein Dreiklang, in dem ihr Schlusston vorkommt
  Wiederholungszeichen  --repeats 1-14 (Töne, gezählt ab 1) oder 'keine'
  Liedtext              der ersten Strophe, für das Notenbild (--text)
  Titel und Verfasser   für die Kopfzeile (--title, --author)

Der Weg vom Notentext zum Raster ist der des Datensatzes (bach_chorales.py):
Übergebundene Töne werden wie dort neu angeschlagen, und jeder Ton heißt mit
einem der zwölf festen Namen. Akkordsymbole über der Melodie bleiben unbeachtet:
Die Harmonik setzt das Modell.

Geprüft wird vor dem Setzen, und jede Meldung sagt, was zu tun ist
(MelodyError): Notenwerte unter einem Sechzehntel, Triolen und
Vorschlagsnoten; mehrere Töne zugleich; mehrere Stimmen, wenn nicht klar ist,
welche die Melodie ist; eine Taktart oder Töne, die das Modell vom Sopran
nicht kennt (mit der Transposition, mit der die Melodie passt: --transpose).

Aufruf (liest und prüft die Dateien, ohne zu setzen; nennt Quelle, Tonart und Hinweise):
    python melody_input.py DATEI [DATEI ...] [--key G:dorian] [--meter 3/4] [--upbeat 1]
        [--fermatas 7,14,21] [--closes 2=G:major] [--repeats 1-14] [--text "..."] [--title "..."]
        [--author "..."] [--part N] [--transpose N]
"""

import argparse
import collections
import dataclasses
import re
import sys
import zlib
from pathlib import Path

import config as C
from harmony import (MODES, THIRD_MODES, key_name, key_token, name_to_midi, parse_mode, triad, triad_name,
                     triads_with)
from key_suggestion import count_tables, hit_rate_text, suggest_key
from token_format import model_source, source_steps, token_to_midi

MUSICXML_SUFFIXES = ('.musicxml', '.mxl', '.xml')
PITCH_NAMES = ('C', 'C#', 'D', 'E-', 'E', 'F', 'F#', 'G', 'G#', 'A', 'B-', 'B')   # die zwölf Namen des Datensatzes
NOTE_HINT = "Töne heißen C, C#, D, E-, E, F, F#, G, G#, A, B-, B mit Oktave (C4 ist das eingestrichene c, B das deutsche h)"
MODE_ALIASES = {'ionian': 'major', 'aeolian': 'minor', 'dur': 'major', 'moll': 'minor', 'dorisch': 'dorian',
                'phrygisch': 'phrygian', 'mixolydisch': 'mixolydian'}
PLACEHOLDERS = {'', 'title', 'titel', 'untitled', 'untitled score', 'unbenannt', 'composer', 'komponist',
                'composer / arranger', 'subtitle', 'untertitel',   # was MuseScore in leere Kopffelder schreibt
                'music21 fragment', 'music21'}                     # und music21, wenn es eine Datei ohne Kopf schreibt
INTERVAL_NAMES = ('', 'einen Halbton', 'einen Ganzton', 'eine kleine Terz', 'eine große Terz', 'eine Quarte',
                  'einen Tritonus', 'eine Quinte', 'eine kleine Sexte', 'eine große Sexte', 'eine kleine Septime',
                  'eine große Septime', 'eine Oktave')
NOTHING = ('keine', 'none', '-', '')     # womit eine Option streicht, was in der Datei steht
RARE_METER = 5   # eine Taktart aus weniger Trainingschorälen als so vielen kennt das Modell kaum


class MelodyError(ValueError):
    """Die Melodie lässt sich so nicht setzen; die Meldung sagt, was zu tun ist."""


@dataclasses.dataclass
class Melody:
    """Eine eingelesene Melodie, bevor sie zur Quelle wird."""
    steps: list                 # ein Token je Sechzehntel: Tonname am Einsatz ('^' unter einer Fermate), 'R', '_'
    bars: set                   # Rasterstellen, an denen ein Takt beginnt (ohne den Anfang)
    meter: str = None           # '4/4'
    key: tuple = None           # (Tonklasse des Grundtons, Modus), wenn Datei oder Kommandozeile sie nennen
    key_origin: str = None      # 'Datei' oder 'Kommandozeile'
    text: list = dataclasses.field(default_factory=list)      # Textzeilen im Format des Verzeichnisses
    repeats: list = dataclasses.field(default_factory=list)   # [erster Ton, letzter Ton], Einsätze ab 0
    closes: list = dataclasses.field(default_factory=list)    # gewählte Schlussklänge: [Zeile ab 0, Tonklasse des
                                                              # Grundtons, Terz 'M' | 'm']
    title: str = None
    author: str = None
    notes: list = dataclasses.field(default_factory=list)     # Hinweise für die Ausgabe

    def onsets(self):
        """Rasterstellen der Töne."""
        return [position for position, token in enumerate(self.steps) if token not in ('_', 'R')]


@dataclasses.dataclass
class MelodyOptions:
    """Zusatzangaben von der Kommandozeile; None lässt stehen, was die Datei sagt."""
    key: str = None          # Tonart-Token, 'F#:phrygian'
    meter: str = None        # '3/4'
    upbeat: float = None     # Länge des Auftakts in Vierteln (0: Volltakt)
    fermatas: str = None     # Töne mit Fermate, gezählt ab 1: '7,14,21,28'
    closes: str = None       # Schlussklänge je Zeile, gezählt ab 1: '2=G:major,4=E:minor'; 'keine'
    repeats: str = None      # wiederholte Teile als Töne von-bis, gezählt ab 1: '1-14'; 'keine'
    text: list = None        # Textzeilen
    title: str = None
    author: str = None
    part: str = None         # Stimme der Datei: Nummer ab 1 oder Name
    transpose: int = None    # Halbtöne, aufwärts positiv
    one_line: bool = False   # ohne eine Fermate ist alles eine Zeile (der Anfang einer Melodie in compose.py)


# ====== TONHÖHEN UND TONART ======

def midi_to_token(midi):
    """MIDI-Nummer -> Tonname des Datensatzes (61 -> 'C#4', 70 -> 'B-4')."""
    return f"{PITCH_NAMES[midi % 12]}{midi // 12 - 1}"


def read_key(text):
    """Tonart von Hand ('G:dorian', 'f#:phrygisch', 'Bb:major') -> (Tonklasse
    des Grundtons, Modus). MelodyError, wenn das keine Tonart ist."""
    name, _, mode = text.strip().partition(':')
    mode = MODE_ALIASES.get(mode.strip().lower(), mode.strip().lower())
    name = name.strip()
    spelled = name[:1].upper() + name[1:].replace('b', '-').replace('♭', '-').replace('♯', '#')
    final = parse_mode(f"{spelled}:{mode}")[0] if re.fullmatch(r'[A-G][#-]{0,2}', spelled) else None
    if final is None or mode not in MODES:
        raise MelodyError(f"'{text}' ist keine Tonart. Erwartet wird Grundton:Modus, etwa G:major, B-:minor oder "
                          f"F#:phrygian; Modi: {', '.join(MODES)}.")
    return final, mode


def read_closes(text):
    """Gewählte Schlussklänge von Hand: '2=G:major, 4=e:moll' (Zeilen ab 1) -> [[1, 7, 'M'], [3, 4, 'm']]."""
    thirds, closes = {mode: third for third, mode in THIRD_MODES.items()}, {}
    for part in filter(None, (part.strip() for part in text.replace(';', ',').split(','))):
        line, _, chord = part.partition('=')
        try:
            root, mode = read_key(chord)
            closes[int(line) - 1] = root, thirds[mode]
        except (ValueError, KeyError) as error:
            raise MelodyError(f"--closes '{part}': Erwartet wird die Nummer der Zeile und ihr Klang, etwa 2=G:major oder "
                              f"4=E:minor, mehrere durch Kommas getrennt.") from error
        if int(line) < 1:
            raise MelodyError(f"--closes '{part}': Die Zeilen sind ab 1 gezählt.")
    return [[line, *closes[line]] for line in sorted(closes)]


def closes_text(closes):
    """Das Gegenstück zu read_closes."""
    return ', '.join(f"{line + 1}={key_token(root, THIRD_MODES[third])}" for line, root, third in closes)


def transposed(token, interval):
    """Ein Sopran-Token um interval Halbtöne versetzt ('_' und 'R' bleiben)."""
    if token in ('_', 'R'):
        return token
    return midi_to_token(token_to_midi(token) + interval) + ('^' if token.endswith('^') else '')


def interval_name(interval, sentence_start=False):
    """'eine große Terz tiefer' für -4; sentence_start: mit großem Anfangsbuchstaben."""
    name = f"{INTERVAL_NAMES[min(abs(interval), 12)]} {'höher' if interval > 0 else 'tiefer'}"
    return name[:1].upper() + name[1:] if sentence_start else name


# ====== MUSICXML ======

def _drop_chord_symbols(score):
    """Nimmt Akkordsymbole aus der Partitur. Für music21 sind sie Akkorde der
    Dauer 0: Im Raster zählten sie als Mehrklang, Vorschlag und Pause."""
    from music21 import harmony
    for symbol in list(score.recurse().getElementsByClass(harmony.Harmony)):
        symbol.activeSite.remove(symbol)


def _part_label(part, number):
    return f"{number} {part.partName}" if part.partName else str(number)


def _mean_pitch(part):
    """Mittlere Tonhöhe einer Stimme, nach Dauer gewichtet; None ohne Töne."""
    from music21 import chord, note
    total, weight = 0.0, 0.0
    for element in part.flatten().notes:
        pitches = [element.pitch] if isinstance(element, note.Note) else \
            list(element.pitches) if isinstance(element, chord.Chord) else []
        for pitch in pitches:
            total += pitch.midi * float(element.quarterLength)
            weight += float(element.quarterLength)
    return total / weight if weight else None


def choose_part(parts, wanted=None):
    """Die Stimme mit der Melodie: die verlangte (Nummer ab 1 oder Name), die
    einzige oder die oberste, wenn sie auch am höchsten liegt.
    Returns: (Stimme, Hinweis oder None)."""
    labels = ', '.join(_part_label(part, number) for number, part in enumerate(parts, 1))
    if wanted is not None:
        for number, part in enumerate(parts, 1):
            if str(wanted) == str(number) or str(wanted).lower() == (part.partName or '').lower():
                return part, None
        raise MelodyError(f"Die Stimme '{wanted}' gibt es in der Datei nicht. Vorhanden: {labels}.")
    if len(parts) == 1:
        return parts[0], None
    heights = [_mean_pitch(part) for part in parts]
    if heights[0] is None or any(height is not None and height > heights[0] for height in heights[1:]):
        raise MelodyError(f"Die Datei hat {len(parts)} Stimmen ({labels}), und die oberste liegt nicht am höchsten: "
                          f"Es ist nicht klar, welche die Melodie ist. --part N nennt sie.")
    return parts[0], (f"Die Datei hat {len(parts)} Stimmen ({labels}); als Melodie gilt die oberste. "
                      f"--part N wählt eine andere.")


def _grid_problems(part):
    """Was an einer Stimme nicht ins Raster passt, als Meldungen mit Takt."""
    from music21 import chord, stream
    problems = []

    def add(kind, element, advice):
        entry = next((p for p in problems if p[0] == kind), None)
        if entry is None:
            problems.append([kind, [], advice])
            entry = problems[-1]
        if element.measureNumber is not None and element.measureNumber not in entry[1]:
            entry[1].append(element.measureNumber)

    for measure in part.getElementsByClass(stream.Measure):
        if len(measure.getElementsByClass(stream.Voice)) > 1:
            add('Zwei Stimmen auf einem System', measure,
                "Die Melodie muss einstimmig sein: Lösch die zweite Stimme oder leg sie auf ein eigenes System.")
    for element in part.flatten().notesAndRests:
        length = float(element.quarterLength) * 4
        if isinstance(element, chord.Chord):
            add('Mehrere Töne zugleich', element, "Die Melodie muss einstimmig sein: Lass nur den Melodieton stehen.")
        if element.duration.isGrace or length == 0:
            add('Vorschlagsnote', element,
                "Das Raster kennt nur Notenwerte ab einem Sechzehntel: Lösch die Vorschlagsnote oder schreib sie aus.")
        elif element.duration.tuplets:
            add('Triole', element,
                "Triolen passen nicht ins Sechzehntelraster: Schreib die Stelle in Achteln oder Sechzehnteln.")
        elif length < 1 - 1e-6:
            add('Notenwert unter einem Sechzehntel', element,
                "Das Raster kennt nur Notenwerte ab einem Sechzehntel: Vereinfache die Verzierung.")
        elif abs(length - round(length)) > 1e-6:
            add('Notenwert außerhalb des Sechzehntelrasters', element,
                "Schreib die Stelle in Notenwerten, die aus Sechzehnteln bestehen.")
    return [f"{kind} in Takt {', '.join(str(number) for number in bars)}. {advice}" if bars else f"{kind}. {advice}"
            for kind, bars, advice in problems]


def _file_key(part):
    """Tonart, wenn die Datei sie mit Modus nennt: ((Tonklasse, Modus) oder
    None, Hinweis oder None)."""
    from music21 import key
    for signature in part.recurse().getElementsByClass(key.KeySignature):
        if isinstance(signature, key.Key):
            mode = MODE_ALIASES.get(signature.mode, signature.mode)
            if mode in MODES:
                return (signature.tonic.pitchClass, mode), None
            return None, f"Die Datei nennt den Modus '{signature.mode}'; den kennt das Modell nicht."
        return None, None
    return None, None


def _heading(score):
    """(Titel, Verfasser) aus den Kopffeldern der Datei; None, wo nichts steht."""
    metadata = score.metadata
    if metadata is None:
        return None, None

    def clean(*values):
        return next((str(value).strip() for value in values
                     if value and str(value).strip().lower() not in PLACEHOLDERS), None)
    return clean(metadata.title, metadata.movementName), clean(metadata.composer)


def read_musicxml(path, part=None):
    """Liest die Melodie einer MusicXML-Datei. part: Nummer ab 1 oder Name
    der Stimme, wenn es nicht die oberste ist. Returns: Melody."""
    from music21 import converter, meter

    from bach_chorales import bar_starts, chorale_text, grid_notes, repeat_spans, time_signature_of, voice_tokens
    try:
        score = converter.parse(str(path))
    except Exception as error:
        raise MelodyError(f"Die Datei lässt sich nicht als MusicXML lesen: {error}") from error
    parts = list(getattr(score, 'parts', []))
    if not parts:
        raise MelodyError("Die Datei enthält keine Stimme.")
    _drop_chord_symbols(score)
    voice_part, part_note = choose_part(parts, part)
    problems = _grid_problems(voice_part)
    if problems:
        raise MelodyError(' '.join(problems))

    voice = list(voice_part.flatten().notesAndRests)
    steps, bars = voice_tokens(voice, fermatas=True), bar_starts(voice)
    steps = [token if token in ('_', 'R', 'R^') else transposed(token, 0) for token in steps]
    melody = Melody(steps=steps, bars=bars, meter=time_signature_of(voice_part), notes=[part_note] if part_note else [])
    _fermatas_off_rests(melody)
    melody.key, key_note = _file_key(voice_part)
    melody.key_origin = 'Datei' if melody.key else None
    if key_note:
        melody.notes.append(key_note)
    melody.title, melody.author = _heading(score)

    signatures = []
    for signature in voice_part.recurse().getElementsByClass(meter.TimeSignature):
        if signature.ratioString not in signatures:
            signatures.append(signature.ratioString)
    if len(signatures) > 1:
        melody.notes.append(f"Die Taktart wechselt ({', '.join(signatures)}); es gilt die erste, die Taktstriche "
                            f"bleiben, wo sie stehen.")
    sounding = [index for index, element in enumerate(voice) if element.isNote]
    hidden = sum(1 for element in voice[sounding[0]:sounding[-1]] if element.isRest and element.style.hideObjectOnPrint) \
        if sounding else 0
    if hidden:
        melody.notes.append(f"Die Melodie enthält {hidden} unsichtbare Pause{'' if hidden == 1 else 'n'}; sie "
                            f"{'zählt' if hidden == 1 else 'zählen'} wie jede Pause. Füllt eine davon nur einen Takt "
                            f"auf, kürz ihn in MuseScore (Takteigenschaften, tatsächliche Taktlänge).")
    tied = sum(1 for element in voice if element.tie is not None and element.tie.type in ('stop', 'continue'))
    if tied:
        melody.notes.append(f"{tied} übergebundene{'r Ton wird' if tied == 1 else ' Töne werden'} neu angeschlagen "
                            f"(so stehen sie auch in den Daten des Modells).")

    notes = grid_notes(voice_part)
    source = ' '.join(steps)
    if len(notes) == len(melody.onsets()):
        if voice_part.recurse().getElementsByClass('RepeatBracket'):
            melody.notes.append("Die Datei hat Voltenklammern: Beide Schlüsse stehen hintereinander, und die "
                                "Wiederholung entfällt.")
        else:
            melody.repeats = repeat_spans(voice_part, notes)
        melody.text = first_stanza(chorale_text(notes, source), melody.repeats, melody.notes)
    return melody


def _fermatas_off_rests(melody):
    """Eine Fermate über einer Pause gilt dem Ton davor: Das Format kennt
    Fermaten nur auf Tönen, und die Zeile endet mit ihrem letzten Ton."""
    moved = 0
    for position, token in enumerate(melody.steps):
        if token == 'R^':
            melody.steps[position] = 'R'
            before = [p for p in melody.onsets() if p < position]
            if before and not melody.steps[before[-1]].endswith('^'):
                melody.steps[before[-1]] += '^'
                moved += 1
    if moved:
        melody.notes.append(f"{moved} Fermate{'' if moved == 1 else 'n'} über einer Pause "
                            f"{'gilt' if moved == 1 else 'gelten'} für den Ton davor.")


def first_stanza(rows, repeats, notes=None):
    """Die Textzeilen der ersten Strophe: die erste Zeile und jede weitere,
    die nur unter wiederholten Teilen steht (der zweite Durchgang). Was
    wegfällt, wird in notes vermerkt."""
    kept = []
    for index, row in enumerate(rows):
        sung = [position for position, word in enumerate(row.split()) if word != '_']
        if index == 0 or (sung and all(any(first <= position <= last for first, last in repeats)
                                       for position in sung)):
            kept.append(row)
    if notes is not None and len(kept) < len(rows):
        notes.append(f"Die Datei hat {len(rows)} Textzeilen; ins Notenbild "
                     f"{'kommt die erste' if len(kept) == 1 else f'kommen {len(kept)}'} (die erste Strophe).")
    return kept


# ====== TOKEN-TEXT ======

_HEADER = re.compile(r'^(Titel|Title|Verfasser|Author|Text|Schlussklänge|Closes)\s*:\s+(.*)$', re.IGNORECASE)


def read_token_text(path):
    """Liest eine Melodie im Token-Format (Modulkopf). Returns: Melody."""
    try:
        text = Path(path).read_text(encoding='utf-8')
    except (OSError, UnicodeDecodeError) as error:
        raise MelodyError(f"Die Datei lässt sich nicht als Text lesen: {error}") from error
    return parse_token_text(text)


def parse_token_text(text):
    """Wie read_token_text, aus dem Inhalt der Datei."""
    melody, tokens = Melody(steps=[], bars=set()), []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        header = _HEADER.match(line)
        if header and not tokens:
            field, value = header.group(1).lower(), header.group(2).strip()
            if field in ('titel', 'title'):
                melody.title = value
            elif field in ('verfasser', 'author'):
                melody.author = value
            elif field in ('schlussklänge', 'closes'):
                melody.closes = read_closes(value)
            else:
                melody.text.append(value)
        else:
            tokens += line.split()
    if not tokens:
        raise MelodyError("Die Datei enthält keine Tokens. Erwartet wird die Melodie im Format des Datensatzes, "
                          "etwa: 4/4 G:major G4 _ _ _ | A4 _ _ _ B4 _ _ _ C5^ _ _ _")

    open_repeat = 0
    for number, token in enumerate(tokens, 1):
        onsets = len(melody.onsets())
        if '/' in token:
            if melody.steps or melody.meter:
                raise MelodyError(f"Token {number} '{token}': Die Taktart steht einmal, ganz vorn.")
            melody.meter = token
        elif token == '[:':
            open_repeat = onsets
        elif token == ':]':
            if onsets <= open_repeat:
                raise MelodyError(f"Token {number} ':]': Davor steht kein Ton, der wiederholt würde.")
            melody.repeats.append([open_repeat, onsets - 1])
            open_repeat = onsets
        elif ':' in token:
            if melody.steps or melody.key:
                raise MelodyError(f"Token {number} '{token}': Die Tonart steht einmal, vor dem ersten Ton.")
            melody.key, melody.key_origin = read_key(token), 'Datei'
        elif token == '|':
            if melody.steps:
                melody.bars.add(len(melody.steps))
        elif token in ('_', 'R'):
            if token == '_' and not melody.steps:
                raise MelodyError("Die Melodie beginnt mit '_'; davor fehlt der Ton, der gehalten wird.")
            melody.steps.append(token)
        else:
            midi = name_to_midi(token.rstrip('^'))
            if midi is None or token.count('^') > 1 or not token[0].isupper():
                raise MelodyError(f"Token {number} '{token}' ist kein Ton. {NOTE_HINT}; '^' dahinter ist eine "
                                  f"Fermate, '_' hält den Ton, 'R' ist eine Pause, '|' ein Taktstrich.")
            melody.steps.append(midi_to_token(midi) + ('^' if token.endswith('^') else ''))
    melody.bars.discard(len(melody.steps))
    return melody


# ====== ZUSATZANGABEN ======

def bar_steps(meter):
    """Länge eines Takts in Sechzehnteln; MelodyError, wenn die Taktart keine
    ist oder ihr Takt nicht ins Raster passt."""
    match = re.fullmatch(r'(\d+)/(\d+)', meter or '')
    steps = int(match.group(1)) * 16 / int(match.group(2)) if match and int(match.group(2)) else 0
    if not match or steps < 1 or steps != int(steps):
        raise MelodyError(f"'{meter}' ist keine Taktart, die ins Sechzehntelraster passt (erwartet etwa 4/4 oder 3/4).")
    return int(steps)


def _numbers(text, what, count):
    """Liest '7,14,21' als Töne, gezählt ab 1 -> Stellen ab 0."""
    try:
        numbers = [int(part) for part in text.replace(';', ',').split(',') if part.strip()]
    except ValueError:
        numbers = None
    if not numbers or any(not 1 <= number <= count for number in numbers):
        raise MelodyError(f"{what} '{text}': erwartet werden Nummern von Tönen der Melodie, gezählt ab 1 und durch "
                          f"Kommas getrennt (die Melodie hat {count} Töne).")
    return [number - 1 for number in numbers]


def apply_options(melody, options):
    """Überschreibt, was die Datei sagt, mit den Angaben der Kommandozeile
    (MelodyOptions) und räumt Pausen am Rand weg. Returns: melody."""
    _trim_rests(melody)
    if not melody.onsets():
        raise MelodyError("Die Melodie enthält keinen Ton.")
    count = len(melody.onsets())

    if options.meter is not None or options.upbeat is not None or (melody.meter and not melody.bars):
        meter = options.meter or melody.meter
        if meter is None:
            raise MelodyError("Die Taktart fehlt. Stell sie als erstes Token in die Datei (4/4) oder nenne sie mit "
                              "--meter.")
        bar = bar_steps(meter)
        if options.upbeat is not None:
            upbeat = options.upbeat * 4
            if upbeat != int(upbeat) or not 0 <= upbeat < bar:
                raise MelodyError(f"--upbeat {options.upbeat:g}: Der Auftakt wird in Vierteln angegeben (0 für einen "
                                  f"Volltakt, 1 für ein Viertel, 0.5 für ein Achtel) und ist kürzer als ein Takt.")
        else:
            upbeat = min(melody.bars) % bar if melody.bars else 0
        given = options.meter is not None or options.upbeat is not None
        if not given and len(melody.steps) > bar:
            melody.notes.append(f"Die Datei hat keine Taktstriche: Die Takte sind nach {meter} ohne Auftakt gezählt "
                                f"(--upbeat nennt einen Auftakt in Vierteln).")
        melody.meter = meter
        melody.bars = {position for position in range(1, len(melody.steps)) if (position - int(upbeat)) % bar == 0}
    if melody.meter is None:
        raise MelodyError("Die Taktart fehlt. Stell sie als erstes Token in die Datei (4/4) oder nenne sie mit "
                          "--meter.")
    bar_steps(melody.meter)

    if options.fermatas is not None:
        chosen = set(_numbers(options.fermatas, '--fermatas', count))
        for index, position in enumerate(melody.onsets()):
            melody.steps[position] = melody.steps[position].rstrip('^') + ('^' if index in chosen else '')
    if options.repeats is not None:
        melody.repeats = []
        if options.repeats.strip().lower() not in NOTHING:
            for span in options.repeats.split(','):
                first, _, last = span.partition('-')
                ends = _numbers(f"{first},{last or first}", '--repeats', count)
                if ends[0] > ends[1]:
                    raise MelodyError(f"--repeats '{span}': Ein wiederholter Teil reicht vom ersten bis zum letzten "
                                      f"seiner Töne, etwa 1-14.")
                melody.repeats.append(ends)
    if options.closes is not None:
        melody.closes = [] if options.closes.strip().lower() in NOTHING else read_closes(options.closes)
    if options.text is not None:
        melody.text = [row for row in options.text if row.strip()]
    for row in melody.text:
        if len(row.split()) > count:
            raise MelodyError(f"Der Text hat {len(row.split())} Wörter, die Melodie nur {count} Töne. Erwartet wird "
                              f"ein Wort je Ton: '-' am Ende, wenn das Wort weitergeht, '_' für einen Ton ohne Silbe.")
    if options.title is not None:
        melody.title = options.title
    if options.author is not None:
        melody.author = options.author
    if options.key is not None:
        melody.key, melody.key_origin = read_key(options.key), 'Kommandozeile'
    if options.transpose:
        melody.steps = [transposed(token, options.transpose) for token in melody.steps]
        if melody.key:
            melody.key = ((melody.key[0] + options.transpose) % 12, melody.key[1])
        melody.closes = [[line, (root + options.transpose) % 12, third] for line, root, third in melody.closes]
        melody.notes.append(f"Die Melodie ist {interval_name(options.transpose)} gesetzt (--transpose "
                            f"{options.transpose:+d}).")

    onsets = melody.onsets()
    if not options.one_line and not any(melody.steps[position].endswith('^') for position in onsets):
        raise MelodyError(
            "Die Melodie hat keine Fermaten. An ihnen erkennen Modell und Suche die Zeilen des Chorals; ohne sie "
            "gibt es keine Zeilenschlüsse. Setz in MuseScore auf den letzten Ton jeder Zeile eine Fermate (Palette "
            "'Artikulationen') oder nenne diese Töne mit --fermatas, gezählt ab 1, etwa --fermatas 7,14,21,28. "
            f"Die Töne der Melodie: {numbered_notes(melody)}")
    if not melody.steps[onsets[-1]].endswith('^'):
        melody.steps[onsets[-1]] += '^'
        if not options.one_line:
            melody.notes.append("Der letzte Ton bekommt eine Fermate: Mit ihm endet die letzte Zeile (so steht es bei "
                                "365 von Bachs 366 Chorälen).")
    _check_closes(melody)
    return melody


def _check_closes(melody):
    """Passt jeder gewählte Schlussklang zu einer Zeile und ihrem Schlusston?"""
    tones = [token_to_midi(token) % 12 for token in melody.steps if token.endswith('^')]
    for line, root, third in melody.closes:
        if line >= len(tones):
            raise MelodyError(f"--closes nennt Zeile {line + 1}, die Melodie hat {len(tones)}.")
        if tones[line] not in triad(root, third):
            fitting = ', '.join(key_token(chord, THIRD_MODES[kind]) for chord, kind in triads_with(tones[line]))
            raise MelodyError(f"--closes: Zeile {line + 1} endet auf {PITCH_NAMES[tones[line]]}, und der Ton kommt in "
                              f"{triad_name(root, third)} nicht vor. Es passen {fitting}.")


def _trim_rests(melody):
    """Nimmt Pausen vor dem ersten und nach dem letzten Ton weg: Ein Choral
    beginnt mit seinem ersten Ton (davor steht höchstens ein Auftakt) und
    endet mit dem letzten."""
    onsets = melody.onsets()
    if not onsets:
        return
    first = onsets[0]
    end = next((position for position in range(onsets[-1] + 1, len(melody.steps)) if melody.steps[position] == 'R'),
               len(melody.steps))
    if first or end < len(melody.steps):
        melody.steps = melody.steps[first:end]
        melody.bars = {position - first for position in melody.bars if first < position < end}


def numbered_notes(melody):
    """'1 G4, 2 A4, ...': die Töne der Melodie mit ihren Nummern, für Meldungen."""
    return ', '.join(f"{number} {melody.steps[position].rstrip('^')}"
                     for number, position in enumerate(melody.onsets(), 1))


def melody_source(melody, key=None):
    """Die Quelle im Format des Datensatzes; key ersetzt die Tonart der Melodie."""
    final, mode = key or melody.key
    tokens = [melody.meter, key_token(final, mode)]
    for position, token in enumerate(melody.steps):
        if position in melody.bars:
            tokens.append('|')
        tokens.append(token)
    return ' '.join(tokens)


def melody_text(melody):
    """Melody -> Text im Token-Format, wie read_token_text ihn liest.
    Die Tonart steht nur darin, wenn sie genannt ist: Sonst schlägt das
    Einlesen sie vor."""
    lines = [f'{field}: {value}' for field, value in (('Titel', melody.title), ('Verfasser', melody.author)) if value]
    lines += [f'Text: {row}' for row in melody.text]
    if melody.closes:
        lines.append(f'Schlussklänge: {closes_text(melody.closes)}')
    if lines:
        lines.append('')
    lines.append(melody.meter + (f' {key_token(*melody.key)}' if melody.key else ''))
    opening = {first for first, _ in melody.repeats}
    closing = {last for _, last in melody.repeats}
    tokens, onset, inside = [], -1, False
    for position, token in enumerate(melody.steps):
        starts = token not in ('_', 'R')
        if inside and token != '_' and onset in closing:
            tokens.append(':]')
            inside = False
        if position in melody.bars:
            tokens.append('|')
        if starts:
            onset += 1
            if onset in opening:
                tokens.append('[:')
                inside = True
        tokens.append(token)
    if inside:
        tokens.append(':]')
    row = []
    for token in tokens:                 # eine Zeile je zwei Takte
        if token == '|' and row.count('|') == 2:
            lines.append(' '.join(row))
            row = []
        row.append(token)
    return '\n'.join(lines + [' '.join(row)]) + '\n'


# ====== GEGEN DAS MODELL PRÜFEN ======

def soprano_knowledge(sources):
    """Was ein Modell vom Sopran kennt, gezählt an den Quellen seines
    Trainings (alle Transpositionen): {'tokens': Sopran-Tokens, 'meters':
    Counter Taktart -> Quellen, 'longest': längste Melodie in Sechzehnteln}."""
    known = {'tokens': set(), 'meters': collections.Counter(), 'longest': 0}
    for source in sources:
        steps = source_steps(source)
        known['tokens'].update(steps)
        known['meters'][source.split()[0]] += 1
        known['longest'] = max(known['longest'], len(steps))
    return known


def fitting_transposition(steps, tokens):
    """Die kleinste Transposition in Halbtönen, mit der alle Tokens der
    Melodie zu den bekannten gehören; None, wenn keine bis zu einer Oktave
    passt."""
    for distance in range(1, 13):
        for interval in (-distance, distance):
            if all(transposed(token, interval) in tokens for token in steps):
                return interval
    return None


def check_for_model(melody, known, original_range=None):
    """Prüft die Melodie gegen das, was das Modell vom Sopran kennt
    (soprano_knowledge): MelodyError bei einer unbekannten Taktart und bei
    Tönen außerhalb; Hinweise in melody.notes bei einer seltenen Taktart,
    einer sehr langen Melodie und einer Lage außerhalb von Bachs Sopran
    (original_range: (tiefster, höchster Ton) seiner Choräle in Originaltonart)."""
    meters = known['meters']
    if melody.meter not in meters:
        advice = {'2/2': "Alla breve hat dieselben Takte wie 4/4: --meter 4/4.",
                  '2/4': "Zwei Takte ergeben einen Viervierteltakt: --meter 4/4 (mit --upbeat, wenn die Melodie mit "
                         "Auftakt beginnt).",
                  '6/4': "Halbe Takte ergeben einen Dreivierteltakt: --meter 3/4."}.get(
            melody.meter, "Das Raster zählt Schläge aus vier Sechzehnteln; ein Takt aus punktierten Schlägen "
                          "(6/8, 9/8, 12/8) passt nicht hinein. Schreib die Melodie in einer der bekannten Taktarten.")
        raise MelodyError(f"Die Taktart {melody.meter} kennt das Modell nicht (es kennt "
                          f"{', '.join(sorted(meters, key=lambda m: -meters[m]))}). {advice}")
    chorales = meters[melody.meter] // 12
    if chorales < RARE_METER:
        melody.notes.append(f"Die Taktart {melody.meter} kennt das Modell nur aus "
                            f"{'einem Choral' if chorales <= 1 else f'{chorales} Chorälen'}; der Satz kann darunter "
                            f"leiden.")

    unknown = [token for token in dict.fromkeys(melody.steps) if token not in known['tokens']]
    if unknown:
        pitches = sorted(token_to_midi(token) for token in known['tokens'] if token not in ('_', 'R'))
        interval = fitting_transposition(melody.steps, known['tokens'])
        names = ', '.join(token.rstrip('^') + (' mit Fermate' if token.endswith('^') else '') for token in unknown)
        advice = (f"{interval_name(interval, True)} passt die Melodie: --transpose {interval:+d}."
                  if interval is not None else "Auch transponiert passt sie nicht: Ihr Umfang ist zu groß.")
        raise MelodyError(f"Die Melodie enthält Töne, die das Modell vom Sopran nicht kennt: {names}. Es kennt "
                          f"{midi_to_token(pitches[0])} bis {midi_to_token(pitches[-1])}. {advice}")

    pitches = [token_to_midi(melody.steps[position]) for position in melody.onsets()]
    if original_range is not None and (min(pitches) < original_range[0] or max(pitches) > original_range[1]):
        low, high = original_range
        shifts = [interval for interval in range(-12, 13)
                  if low <= min(pitches) + interval and max(pitches) + interval <= high]
        advice = (f" {interval_name(min(shifts, key=abs), True)} liegt sie darin: --transpose "
                  f"{min(shifts, key=abs):+d}.") if shifts else ''
        melody.notes.append(f"Die Melodie reicht von {midi_to_token(min(pitches))} bis {midi_to_token(max(pitches))}; "
                            f"Bachs Soprane liegen zwischen {midi_to_token(low)} und {midi_to_token(high)}. Die "
                            f"Unterstimmen haben dann weniger Raum als bei ihm.{advice}")
    if len(melody.steps) > known['longest']:
        melody.notes.append(f"Die Melodie ist mit {len(melody.steps)} Sechzehnteln länger als jeder Choral, den das "
                            f"Modell kennt ({known['longest']}). Setz sie notfalls in zwei Teilen, getrennt an einer "
                            f"Fermate.")


def decide_key(melody, tables):
    """Legt die Tonart fest: die genannte, wenn der Satz in ihr schließen
    kann, sonst der Vorschlag aus der Melodie (key_suggestion.py; tables:
    count_tables über die Trainingschoräle). Die Hinweise sagen, woher sie
    kommt."""
    last = token_to_midi(melody.steps[melody.onsets()[-1]]) % 12
    suggestion = suggest_key(melody_source(melody, (0, 'major')), tables)
    named = melody.key
    if named is not None:
        closes = (last - named[0]) % 12 in (0, 3, 4, 7)
        if closes or melody.key_origin == 'Kommandozeile':
            text = f"Tonart: {key_token(*named)} ({key_name(*named)}), laut {melody.key_origin}."
            if not closes:
                text += (f" Achtung: Die Melodie endet auf {PITCH_NAMES[last]}, und dieser Ton gehört nicht zum "
                         f"Schlussklang auf {PITCH_NAMES[named[0]]}.")
            if suggestion[0] is not None and suggestion != named:
                text += f" Aus der Melodie allein wäre der Vorschlag {key_token(*suggestion)}."
            melody.notes.append(text)
            return
        melody.notes.append(f"Die Datei nennt {key_token(*named)}; darin kann der Satz nicht schließen, weil die "
                            f"Melodie auf {PITCH_NAMES[last]} endet.")
    if suggestion[0] is None:
        raise MelodyError("Die Tonart fehlt, und sie lässt sich hier nicht vorschlagen. Nenne sie mit --key, etwa "
                          "--key G:major oder --key F#:phrygian.")
    melody.key, melody.key_origin = suggestion, 'Vorschlag'
    # Als Beispiel für --key die Tonart, die der Vorschlag am ehesten verfehlt: die Kirchentonart nebenan
    neighbour = {'minor': 'dorian', 'major': 'mixolydian'}.get(suggestion[1], 'minor')
    melody.notes.append(f"Tonart: {key_token(*suggestion)} ({key_name(*suggestion)}), aus der Melodie "
                        f"vorgeschlagen. {hit_rate_text()}. --key nennt eine andere, etwa --key "
                        f"{key_token(suggestion[0], neighbour)}.")


# ====== EINE DATEI ======

def read_melody(path, options=None):
    """Liest eine Melodie-Datei (MusicXML oder Token-Text) und wendet die
    Zusatzangaben an. Returns: Melody, noch ohne Prüfung gegen das Modell."""
    options = options or MelodyOptions()
    path = Path(path)
    if not path.exists():
        raise MelodyError("Die Datei gibt es nicht.")
    if path.suffix.lower() in MUSICXML_SUFFIXES:
        melody = read_musicxml(path, options.part)
    else:
        if options.part is not None:
            raise MelodyError("--part gilt für MusicXML; eine Textdatei enthält nur die Melodie.")
        melody = read_token_text(path)
    melody = apply_options(melody, options)
    if melody.title is None:
        melody.title = path.stem
    return melody


def melody_entry(melody, name):
    """Der Eintrag für generation.write_test_outputs, gebaut wie ein Eintrag
    im Verzeichnis der Choräle: Quelle, Kopfzeile, Text und Wiederholungen.
    'seed_id' macht den Zufall einer Fassung von der Melodie abhängig und
    nicht davon, welche Dateien sonst genannt sind."""
    source = melody_source(melody)
    entry = {'name': name, 'source': source, 'title': melody.title, 'seed_id': zlib.crc32(source.encode('utf-8')) % 10 ** 6}
    if melody.author:
        entry['subtitle'] = f"Melodie: {melody.author}"
    if melody.text:
        entry['text'] = list(melody.text)
    if melody.repeats:
        entry['repeats'] = [list(span) for span in melody.repeats]
    if melody.closes:
        entry['closes'] = [list(close) for close in melody.closes]
    return entry


def model_knowledge(raw_dataset=None):
    """Was das Einlesen über Bachs Choräle wissen darf: nur, was aus den
    Trainingschorälen des geltenden Splits gezählt ist (nach
    data_prep.load_model_format der des Modells). Ein zurückgehaltener Choral
    geht nicht ein, damit eine Messung an ihm sauber bleibt.

    Returns: {'known': soprano_knowledge über alle Transpositionen,
              'tables': key_suggestion.count_tables über die Originaltonarten,
              'range': (tiefster, höchster Ton) von Bachs Sopran in Originaltonart}"""
    from data_prep import load_raw_dataset
    from phrase_endings import training_chorales
    raw_dataset = load_raw_dataset() if raw_dataset is None else raw_dataset
    chorales = training_chorales(raw_dataset)
    originals = [source for _, source, _, _ in chorales]
    pitches = [token_to_midi(token) for source in originals for token in source_steps(source)
               if token not in ('_', 'R')]
    return {'known': soprano_knowledge(raw_dataset[12 * index + shift][0] for index, *_ in chorales
                                       for shift in range(12)),
            'tables': count_tables(originals),
            'range': (min(pitches), max(pitches)) if pitches else None}


def prepare_melodies(paths, options, knowledge, tokenizer=None):
    """Liest und prüft die Dateien für ein Modell.

    knowledge: was das Modell kennt (model_knowledge); tokenizer: sein
    Vokabular, als letzte Probe. Returns: (Einträge wie melody_entry,
    Meldungen je Datei als [(Datei, [Hinweise])]). Eine Datei, die nicht
    passt, beendet das Einlesen mit MelodyError; die Meldung nennt die Datei."""
    if len(paths) > 1 and any(value is not None for value in (
            options.fermatas, options.closes, options.repeats, options.text, options.title, options.part)):
        raise MelodyError("--fermatas, --closes, --repeats, --text, --title und --part gehören zu einer einzelnen "
                          "Melodie: Ruf das Programm dafür je Datei einzeln auf.")
    entries, reports, names = [], [], set()
    for path in paths:
        try:
            melody = read_melody(path, options)
            check_for_model(melody, knowledge['known'], knowledge['range'])
            decide_key(melody, knowledge['tables'])
            entry = melody_entry(melody, _unique_name(Path(path).stem, names))
            if tokenizer is not None:
                strange = [token for token in model_source(entry['source']).split() if token not in tokenizer.dict]
                if strange:
                    raise MelodyError(f"Das Modell kennt diese Tokens nicht: {', '.join(dict.fromkeys(strange))}.")
        except MelodyError as error:
            raise MelodyError(f"{path}: {error}") from error
        entries.append(entry)
        reports.append((str(path), list(melody.notes)))
    return entries, reports


def _unique_name(stem, names):
    """Dateiname für die Ausgabe: der Name der Melodie-Datei, bei Gleichheit nummeriert."""
    name, number = stem, 2
    while name in names:
        name, number = f"{stem}-{number}", number + 1
    names.add(name)
    return name


# ====== CLI ======

def add_melody_arguments(parser):
    """Die Zusatzangaben als Optionen (für chorale_harmonizer.py und dieses Modul)."""
    group = parser.add_argument_group("Eigene Melodien (überschreiben, was die Datei sagt)")
    group.add_argument('--key', help="Tonart als Grundton:Modus, etwa G:major, B-:minor, F#:phrygian (Modi: "
                                     + ', '.join(MODES) + "); ohne Angabe: aus der Datei oder aus der Melodie "
                                     "vorgeschlagen")
    group.add_argument('--meter', help="Taktart, etwa 3/4; die Taktstriche werden danach neu gesetzt")
    group.add_argument('--upbeat', type=float, metavar='VIERTEL',
                       help="Länge des Auftakts in Vierteln (0: Volltakt); setzt die Taktstriche neu")
    group.add_argument('--fermatas', metavar='TÖNE',
                       help="Töne mit Fermate (Zeilenenden), gezählt ab 1 und durch Kommas getrennt: 7,14,21,28")
    group.add_argument('--closes', metavar='ZEILE=KLANG',
                       help="worauf Zeilen schließen sollen, gezählt ab 1 und durch Kommas getrennt: 2=G:major,4=E:minor "
                            "(ein Dur- oder Molldreiklang, in dem der Schlusston vorkommt); 'keine' streicht die der Datei")
    group.add_argument('--repeats', metavar='VON-BIS',
                       help="wiederholter Teil als Töne von-bis, gezählt ab 1 (mehrere durch Kommas getrennt); "
                            "'keine' streicht die Wiederholungen der Datei")
    group.add_argument('--text', action='append', metavar='ZEILE',
                       help="Liedtext: ein Wort je Ton, '-' am Ende, wenn das Wort weitergeht, '_' für einen Ton "
                            "ohne Silbe; ein zweites --text ist der zweite Durchgang einer Wiederholung")
    group.add_argument('--title', help="Titel für die Kopfzeile (Standard: aus der Datei, sonst ihr Name)")
    group.add_argument('--author', help="Verfasser der Melodie für die Kopfzeile")
    group.add_argument('--part', metavar='N', help="MusicXML mit mehreren Stimmen: Nummer (ab 1) oder Name der Melodie")
    group.add_argument('--transpose', type=int, metavar='HALBTÖNE', help="Melodie und Tonart versetzen (aufwärts positiv)")


def melody_options(args):
    """MelodyOptions aus den Optionen von add_melody_arguments."""
    return MelodyOptions(key=args.key, meter=args.meter, upbeat=args.upbeat, fermatas=args.fermatas,
                         closes=args.closes, repeats=args.repeats, text=args.text, title=args.title,
                         author=args.author, part=args.part, transpose=args.transpose)


def chosen_text(closes, signature=None):
    """Gewählte Schlussklänge zum Lesen: 'Zeile 2 G-Dur, Zeile 4 e-Moll'."""
    return ', '.join(f"Zeile {line + 1} {triad_name(root, third, signature)}" for line, root, third in closes)


def print_reports(entries, reports):
    """Schreibt zu jeder Melodie, was gelesen ist, und die Hinweise dazu."""
    for entry, (path, notes) in zip(entries, reports):
        steps = source_steps(entry['source'])
        lines = sum(1 for token in steps if token.endswith('^'))
        print(f"{path}: {entry['title']}, {sum(1 for token in steps if token not in ('_', 'R'))} Töne in {lines} "
              f"Zeilen" + (f", {len(entry['repeats'])} Wiederholung(en)" if entry.get('repeats') else '')
              + (", mit Text" if entry.get('text') else ''))
        if entry.get('closes'):
            print(f"  Gewählte Schlussklänge: {chosen_text(entry['closes'])}")
        for note in notes:
            print(f"  {note}")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Eigene Melodien einlesen und prüfen (ohne zu setzen)")
    parser.add_argument('files', nargs='+', metavar='DATEI', help="MusicXML (.musicxml, .mxl) oder Token-Text")
    parser.add_argument('--model-dir', default=None, help="Modellverzeichnis (Standard: config.MODEL_DIR)")
    add_melody_arguments(parser)
    args = parser.parse_args(argv)
    if args.model_dir:
        C.MODEL_DIR = args.model_dir
    from data_prep import load_model_format
    load_model_format(C.MODEL_DIR)
    try:
        entries, reports = prepare_melodies(args.files, melody_options(args), model_knowledge())
    except MelodyError as error:
        sys.exit(str(error))
    print_reports(entries, reports)
    for entry in entries:
        print(f"\n{entry['name']}: {entry['source']}")
        for row in entry.get('text', []):
            print(f"  Text: {row}")
        if entry.get('repeats'):
            print("  Wiederholung: " + ', '.join(f"Ton {first + 1} bis {last + 1}" for first, last in entry['repeats']))


if __name__ == "__main__":
    main()
