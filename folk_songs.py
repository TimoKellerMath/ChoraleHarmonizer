"""Volkslieder als Melodien für das Vortraining des Melodiemodells (train_melody_model.py).

Das Verzeichnis config.FOLK_SONG_DIR enthält die Essener Volksliedsammlung im ABC-Format, überwiegend
deutsche Lieder; eine Textzeile ist eine Liedzeile. Herkunft und Lizenz stehen dort in README.md und
license.txt: Die MIT-Lizenz des Repositorys gilt für sie nicht.

Damit die Lieder dem Modell wie Choräle erscheinen:

  Dauern     werden mit einer Zweierpotenz so gestreckt, dass der mittlere Ton ein Viertel dauert (ein
             Lied in Halben im 4/2-Takt wird eines in Vierteln im 4/4-Takt).
  Tonart     Den Grundton nennt die Datei; das Geschlecht zeigt die häufigere Terz, und phrygisch heißt
             ein Lied mit kleiner Terz und überwiegend kleiner Sekunde, das auf dem Grundton schließt.
  Weggelassen werden Lieder ohne feste Taktart, solche, deren Takt danach keine ganze Zahl von Vierteln
             hat, solche, deren Töne nicht ins Sechzehntelraster passen, und solche mit weniger als 16
             Tönen oder zwei Zeilen.

Verwandte (relatives): Für die Kreuzprobe scheiden Lieder aus, die einer zurückgehaltenen Choralmelodie
ähneln, nach denselben Maßen wie data_prep.melody_families, aber mit strengeren Schwellen.
"""

import functools
import math
import re
import statistics
from pathlib import Path

import config as C
from data_prep import melody_alignment
from melody_features import interval_grams
from melody_notes import Tune, corpus, make_slots

MIN_NOTES, MIN_LINES = 16, 2
TICKS = 960                                      # Zeiteinheiten je Sechzehntel; Triolen gehen darin auf
RELATED_ALIGNMENT, RELATED_GRAMS = 0.70, 0.2     # im Projekt gelten 0,76 und 0,3
STEPS = {'C': 0, 'D': 2, 'E': 4, 'F': 5, 'G': 7, 'A': 9, 'B': 11}
SHARPS = 'FCGDAEB'                               # Reihenfolge der Kreuze; rückwärts die der Bes
NOTE = re.compile(r"(\^\^|\^|__|_|=)?([A-Ga-gz])([,']*)(\d*)(/*)(\d*)(-?)")
ACCIDENTALS = {'^': 1, '^^': 2, '_': -1, '__': -2, '=': 0}


def signature(tonic):
    """{Stammton: Vorzeichen} der Durtonart auf einem Grundton wie 'E' oder 'Bb'."""
    fifths = 'FCGDAEB'.index(tonic[0]) - 1 + 7 * (tonic[1:] == '#') - 7 * (tonic[1:] == 'b')
    return {letter: 1 for letter in SHARPS[:max(0, fifths)]} | {letter: -1 for letter in SHARPS[::-1][:max(0, -fifths)]}


def read_abc(block):
    """Ein Lied -> (Tonklasse des Grundtons, Taktart, Zeilen von [MIDI, Dauer, Beginn, Taktanfang], Länge des
    ersten Takts), Zeiten in TICKS; None, wenn Tonart, Taktart oder Noten fehlen oder eine Dauer nicht aufgeht."""
    heads, body = {}, []
    for line in block.splitlines():
        head = re.match(r'([A-Z]):\s*(.*)', line)
        if head and not body:
            heads.setdefault(head.group(1), head.group(2).strip())
        elif line.strip() and not line.startswith('%'):
            body.append(line)
    tonic, meter = re.match(r'[A-G][#b]?', heads.get('K', '')), re.match(r'(\d+)/(\d+)$', heads.get('M', ''))
    if not tonic or not meter or not body:
        return None
    unit, parts = map(int, re.match(r'(\d+)/(\d+)', heads.get('L', '1/8')).groups())
    altered, here, time, bar, first_bar, lines, tied = signature(tonic.group()), {}, 0, 0, None, [], False
    for line in body:
        notes, position = [], 0
        while position < len(line):
            if line[position] == '|':
                here, bar = {}, time             # Versetzungszeichen gelten bis zum Taktstrich
                first_bar = time if first_bar is None else first_bar
                position += 1
                continue
            found = NOTE.match(line, position)
            if not found:
                position += 1
                continue
            position = found.end()
            sign, name, octave, number, slashes, divisor, tie = found.groups()
            length, rest = divmod(16 * TICKS * unit * int(number or 1),
                                  parts * (int(divisor) if divisor else 2 ** len(slashes)))
            if rest:
                return None
            if name != 'z':
                key = name, octave
                if sign:
                    here[key] = ACCIDENTALS[sign]
                midi = (60 + STEPS[name.upper()] + 12 * (name.islower() + octave.count("'") - octave.count(','))
                        + here.get(key, altered.get(name.upper(), 0)))
                if tied and notes and notes[-1][0] == midi:
                    notes[-1][1] += length
                else:
                    notes.append([midi, length, time, bar])
                tied = bool(tie)
            time += length
        if notes:
            lines.append(notes)
    pitch_class = (STEPS[tonic.group()[0]] + (tonic.group()[1:] == '#') - (tonic.group()[1:] == 'b')) % 12
    return pitch_class, tuple(map(int, meter.groups())), lines, first_bar or 0


def mode_of(pitches):
    """Modus eines Lieds nach seinen Höhen über dem Grundton (Modulkopf)."""
    count = [sum(pitch % 12 == degree for pitch in pitches) for degree in range(12)]
    if count[3] <= count[4]:
        return 'major'
    return 'phrygian' if count[1] > count[2] and pitches[-1] % 12 == 0 else 'minor'


def song_tune(block):
    """Ein Lied als Tune; None, wenn es nicht passt."""
    read = read_abc(block)
    if read is None:
        return None
    final, meter, lines, first_bar = read
    notes = [note for line in lines for note in line]
    if len(notes) < MIN_NOTES or len(lines) < MIN_LINES:
        return None
    bar = 16 * TICKS * meter[0] // meter[1]
    # Eine gestreckte Zeit ist ein Vielfaches von scale, wenn sie ins Sechzehntelraster passt
    stretch = round(math.log2(4 * TICKS / statistics.median(note[1] for note in notes)))
    scale = TICKS // 2 ** stretch if stretch >= 0 else TICKS * 2 ** -stretch
    if bar % (4 * scale):
        return None
    upbeat = bar - first_bar if 0 < first_bar < bar else 0
    rows = [[((start - begin + (upbeat if start < first_bar else 0)) % bar, length) for _, length, start, begin in line]
            for line in lines]
    if any(value % scale for row in rows for entry in row for value in entry):
        return None
    tonic, meter = notes[-1][0] - (notes[-1][0] - final) % 12, (bar // (4 * scale), 4)
    pitches = tuple(note[0] - tonic for note in notes)
    return Tune(slots=make_slots([[(pos // scale, length // scale, line[-1][0] - tonic) for pos, length in row]
                                  for row, line in zip(rows, lines)], meter),
                pitches=pitches, mode=mode_of(pitches), meter=meter, tonic=tonic)


@functools.lru_cache(1)
def songs():
    """Alle brauchbaren Lieder als Tunes."""
    out = []
    for path in sorted(Path(C.FOLK_SONG_DIR).glob('*.abc')):
        for block in re.split(r'(?m)^X:.*$', path.read_text(encoding='utf-8', errors='replace'))[1:]:
            tune = song_tune(block)
            if tune is not None:
                out.append(tune)
    return tuple(out)


@functools.lru_cache(1)
def _chorale_measures():
    tunes = corpus().tunes
    return [[pitch % 12 for pitch in tune.pitches] for tune in tunes], [interval_grams(tune.pitches) for tune in tunes]


def relatives(tune):
    """Die Choräle (Nummern in corpus()), denen ein Lied ähnelt."""
    classes, grams = _chorale_measures()
    own, own_grams = [pitch % 12 for pitch in tune.pitches], interval_grams(tune.pitches)
    return [number for number, (other, other_grams) in enumerate(zip(classes, grams))
            if len(own_grams & other_grams) >= RELATED_GRAMS * max(1, min(len(own_grams), len(other_grams)))
            or melody_alignment(own, other) >= RELATED_ALIGNMENT]


def unrelated_songs(related, held_out):
    """Die Lieder ohne Verwandte unter den Chorälen `held_out`. related: relatives je Lied."""
    held_out = set(held_out)
    return [tune for tune, numbers in zip(songs(), related) if held_out.isdisjoint(numbers)]
