"""Datensatz für ChoraleHarmonizer: Bachs Choräle aus dem music21-Korpus als Token-Text.

Jeder brauchbare Choral der Sammlung (371 Choräle, gezählt nach
Riemenschneider) wird auf ein Sechzehntelraster gelegt und in zwölf
Transpositionen, sechs Halbtöne abwärts bis fünf aufwärts, als Paar
(Quelle, Satz) geschrieben. Das Format beschreibt token_format.py.

Es entstehen zwei Dateien:

  <Datei>                 JSON-Liste der Paare. Die zwölf Transpositionen
                          eines Chorals stehen hintereinander, die
                          Originaltonart an Stelle 6 (data_prep.ORIGINAL_KEY).
  <Datei>.chorales.json   Verzeichnis der Choräle: zu jedem Choral der Datei
                          Titel, BWV- und Riemenschneider-Nummer, Liedtext und
                          Wiederholungen; dazu die Choräle, die nicht
                          aufgenommen sind, mit dem Grund und mit dem, was von
                          ihnen brauchbar ist.

Ohne Eingriff passt ein Choral, wenn er genau vier Stimmen hat, kein
Notenwert unter einem Sechzehntel liegt und er höchstens MAX_STEPS
Sechzehntel lang ist. Im Korpus von music21 10.5 sind das 343 von 371; sie
stehen in der Reihenfolge der Sammlung vorn in der Datei. Die übrigen 28:

  - 20 haben mehr als vier Stimmen: 19 neben den vier Singstimmen eigene
    Instrumentalstimmen, einer fünf Singstimmen,
  - 6 enthalten im Sopran Zweiunddreißigstel oder Vorschlagsnoten (darunter
    dreimal dieselbe Datei),
  - 2 sind länger ("Kyrie, Gott Vater in Ewigkeit", "Herr Gott, dich loben
    wir").

Von ihnen kommt in die Datei, wovon sich Bachs vierstimmiger Satz retten
lässt (rescue_chorale): die vier Singstimmen ohne die Instrumente und ihre
Zwischenspiele, ohne die Verzierungen unter dem Raster, die langen ganz. Das
sind 23 Choräle; sie stehen hinter den 343, und das Verzeichnis nennt bei
jedem, was nicht passte ('rescued_from') und was geändert ist ('changes').
Draußen bleiben der fünfstimmige Satz (nur seine Melodie ist brauchbar), ein
Satz im 12/8-Takt (das Raster zählt Schläge aus vier Sechzehnteln) und drei,
die Ton für Ton einem aufgenommenen gleichen. Ihre Melodien stehen im
Verzeichnis und lassen sich harmonisieren (chorale_harmonizer.py --extra).

Die Tonart vorn in jeder Quelle ist an Bachs Satz gemessen (measured_key):
Grundton ist der des Schlussklangs, den Modus entscheidet der Tonvorrat aller
vier Stimmen. Neben Dur und Moll gibt es dorisch, phrygisch und mixolydisch;
eine Kirchentonart steht nur da, wo ihr Tonvorrat deutlich besser passt als
Dur oder Moll auf demselben Grundton (CHURCH_MODE_MARGIN). Von den 366
Chorälen stehen so 184 in Dur, 142 in Moll, 29 phrygisch, 6 dorisch und 5
mixolydisch. Das Verzeichnis nennt die Tonart jedes Chorals ('key') und, wo
music21 eine andere schätzt, auch die ('key_music21'): Die Schätzung kennt
nur Dur und Moll und richtet sich allein nach dem Tonvorrat; bei 62 Chorälen
weicht sie ab. 35 davon stehen in einer Kirchentonart, deren tonale Lesart
(harmony.tonal_key) sie trifft. Bei den übrigen 27 schließt der Satz nicht in
der geschätzten Tonart: Sie nennt meist die Dur- oder Mollparallele oder die
Tonart eine Quinte daneben. Gegenprobe an den Harmonieanalysen der Sammlung
"When in Rome" (von Hand gemacht, für alle 371 Choräle): Mit der Tonart, in
der die Analyse den Schluss liest, stimmt die geschätzte bei 332 der 366
Choräle überein, die gemessene bei 358, und nirgends trifft die geschätzte,
wo die gemessene danebenliegt. Wo kein vierstimmiger Satz da ist, bleibt es
bei der Schätzung.

Liedtext und Wiederholungen stehen nur im Verzeichnis, nicht in den Daten des
Modells; der Notenexport setzt sie unter den Sopran (notation.py):

  'text'     je Textzeile ein String mit einem Wort je Einsatz des Soprans:
             die Silbe, '_' für einen Ton ohne Silbe; ein '-' am Ende heißt,
             dass das Wort weitergeht, ein '_' im Wort steht für ein
             Leerzeichen ('1._An'). Eine Zeile darf früher enden. 360 der 371
             Choräle haben im Korpus Text. Unter einem wiederholten Teil
             stehen dort zwei Zeilen (erster und zweiter Durchgang), bei 14
             Chorälen vier (zwei Strophen); danach geht es in einer Zeile
             weiter, die der Korpus uneinheitlich nummeriert. Hier rückt der
             Text deshalb in jeder Zeile des Chorals nach oben.
  'repeats'  die Wiederholungen als Paare [erster Ton, letzter Ton], gezählt
             über die Einsätze des Soprans ab 0. Der Datensatz enthält einen
             wiederholten Teil nur einmal, wie Bachs Notentext (181 Choräle).

--estimated-keys schreibt statt der gemessenen Tonart die Schätzung von
music21 (config.ESTIMATED_KEYS_DATA_FILE). Zusammen mit --without-rescued,
das nur die 343 Choräle aufnimmt, die ohne Eingriff passen, entsteht der
Inhalt der ursprünglichen Datei (config.LEGACY_DATA_FILE).

Eigenheiten der Daten (gemessen am Korpus):

  - 20 der 343 Choräle stehen doppelt darin, weil Riemenschneiders Sammlung
    denselben Satz unter zwei Nummern führt. Das Verzeichnis nennt beim
    zweiten die Nummer des ersten ('same_as').
  - Übergebundene Töne werden neu angeschlagen: music21 liefert eine
    Überbindung als zwei Noten, und jede bekommt ihr eigenes Einsatz-Token
    (787 Töne, die meisten im Alt und über den Taktstrich). --hold-ties
    schreibt sie in Alt, Tenor und Bass als Haltung ('_'), wie Bach sie
    notiert (config.TIES_DATA_FILE); der Sopran bleibt (chorale_grid).
  - Die Taktart ist die erste des Stücks; einzelne Choräle wechseln sie.
  - music21 schreibt beim Transponieren jeden Ton mit einem von zwölf festen
    Namen, auch in der Originaltonart.

Wer daran etwas ändert, erzeugt eine neue Datei unter neuem Namen (--out) und
trainiert damit ein neues Modell: Jedes Modell gehört zu der Datei, aus der
es entstanden ist (ihr Name steht in seinem run_info.json), und die
zurückgehaltenen Choräle sind über ihre Riemenschneider-Nummern festgelegt
(config.VAL_RIEMENSCHNEIDER, config.TEST_RIEMENSCHNEIDER).

Aufruf:
    python bach_chorales.py                   # schreibt config.RAW_DATA_FILE, wenn die Datei fehlt
    python bach_chorales.py --out DATEI       # anderes Ziel
    python bach_chorales.py --out DATEI --max-chorales 5    # nur die ersten Choräle, zum Ausprobieren
    python bach_chorales.py --overwrite       # eine vorhandene Datei ersetzen
    python bach_chorales.py --index-only      # nur das Verzeichnis neu schreiben; die Datendatei wird
                                              # gelesen und muss zum Korpus passen
    python bach_chorales.py --estimated-keys --out DATEI    # Tonarten nach music21 (nur Dur und Moll)
    python bach_chorales.py --estimated-keys --without-rescued --out DATEI
                                              # dazu nur die 343 Choräle, die ohne Eingriff passen
    python bach_chorales.py --hold-ties --out DATEI         # Überbindungen der Unterstimmen als Haltung

Der ganze Korpus braucht etwa drei Minuten.
"""

import argparse
import bisect
import collections
import json
import sys
import time
from pathlib import Path

from music21 import bar, corpus, expressions, meter, note, stream
from music21.exceptions21 import Music21Exception

import config as C
from harmony import MODES, classify_pcs, key_pitch_classes, key_token, tonal_key
from token_format import parse_grid, source_steps, token_to_midi

STEPS_PER_QUARTER = 4          # Raster: ein Token je Sechzehntel
TRANSPOSITIONS = range(-6, 6)  # in Halbtönen; die Originaltonart steht an Stelle 6
MAX_STEPS = 512                # so lang (in Sechzehnteln, 32 Viervierteltakte) darf ein Choral sein, der ohne
                               # Eingriff passt; die beiden längeren (640 und 772) stehen bei den geretteten
VOCAL_NAMES = ('soprano', 'alto', 'tenor', 'bass')  # so beginnen im Korpus die Namen der Singstimmen
CHURCH_MODE_MARGIN = 0.02      # um diesen Anteil der klingenden Dauer muss der Tonvorrat einer Kirchentonart
                               # besser passen als der von Dur oder Moll auf demselben Grundton (measured_key)


# ====== VOM NOTENTEXT ZUM RASTER ======

def _steps(element):
    """Dauer einer Note oder Pause in Sechzehnteln. ValueError, wenn der
    Notenwert nicht ins Raster passt (Zweiunddreißigstel, Vorschlagsnoten)."""
    steps = element.quarterLength * STEPS_PER_QUARTER
    if steps < 1 - 1e-6:
        raise ValueError('Notenwert unter einem Sechzehntel')
    if abs(steps - round(steps)) > 1e-6:
        raise ValueError('Notenwert außerhalb des Sechzehntelrasters')
    return int(round(steps))


def tied_from_previous(element, previous):
    """Setzt diese Note einen übergebundenen Ton fort? music21 liefert eine
    Überbindung als zwei Noten; die zweite trägt das Ende des Bogens. Ein
    Bogen zwischen zwei verschiedenen Tönen (im Korpus einer, im Tenor) ist
    keine Überbindung."""
    return (isinstance(element, note.Note) and element.tie is not None and element.tie.type in ('stop', 'continue')
            and isinstance(previous, note.Note) and previous.pitch.midi == element.pitch.midi)


def voice_tokens(voice, fermatas=False, hold_ties=False):
    """Eine Stimme (ihre Noten und Pausen der Reihe nach) -> ein Token je
    Sechzehntel: Tonname am Einsatz, 'R' am Beginn einer Pause, '_' solange
    der Klang anhält. Mit fermatas bekommt ein Einsatz unter einer Fermate
    ein '^' angehängt (das Format kennt Fermaten nur im Sopran). Mit
    hold_ties klingt ein übergebundener Ton weiter ('_'), statt neu
    einzusetzen."""
    tokens, previous = [], None
    for element in voice:
        if hold_ties and tied_from_previous(element, previous):
            tokens += ['_'] * _steps(element)
        else:
            token = element.nameWithOctave if isinstance(element, note.Note) else 'R'
            if fermatas and any(isinstance(e, expressions.Fermata) for e in element.expressions):
                token += '^'
            tokens += [token] + ['_'] * (_steps(element) - 1)
        previous = element
    return tokens


def bar_starts(voice):
    """Rasterstellen, an denen ein Takt beginnt: überall, wo eine Note oder
    Pause auf die Eins fällt. Der Anfang des Stücks zählt nicht mit, ein
    Auftakt ergibt also einfach einen kürzeren ersten Takt."""
    starts, position = set(), 0
    for element in voice:
        if position and float(element.beat) == 1.0:
            starts.add(position)
        position += _steps(element)
    return starts


def chorale_grid(voices, hold_ties=False):
    """Stimmen (Sopran zuerst) -> (Raster, Taktanfänge). Das Raster hat je
    Stimme ein Token je Sechzehntel. ValueError, wenn der Choral nicht ins
    Raster passt.

    hold_ties: Überbindungen in Alt, Tenor und Bass als Haltung schreiben.
    Der Sopran bleibt, wie er ist: Er ist die Eingabe und nicht das, was das
    Modell schreibt, seine Einsätze zählen Liedtext und Wiederholungen ab
    (Verzeichnis der Choräle), und eine Fermate steht im Format nur an einem
    Einsatz, im Korpus aber bei 12 der 38 Überbindungen des Soprans auf dem
    angebundenen Ton."""
    grids = [voice_tokens(voice, fermatas=index == 0, hold_ties=hold_ties and index > 0)
             for index, voice in enumerate(voices)]
    if len({len(grid) for grid in grids}) != 1:
        raise ValueError('Stimmen ungleich lang')
    return grids, bar_starts(voices[0])


def join_grid(grids, bars, time_signature, key, measured=False):
    """Raster -> (Quelle, Satz) im Format von token_format.py. Besteht das
    Raster nur aus dem Sopran, gibt es keinen Satz (None).

    key: das Tonart-Token oder die Tonart als (Tonklasse des Grundtons,
    Modus). measured: die Tonart am Satz selbst messen (measured_key); key
    gilt dann nur, wo das nicht geht (kein vierstimmiger Satz, kein
    Schlussklang)."""
    source, target = [], []
    for position, group in enumerate(zip(*grids)):
        if position in bars:
            source.append('|')
            target.append('|')
        source.append(group[0])
        target.append(' '.join(group) + ' ;')
    setting = ' '.join(target) if len(grids) == 4 else None
    if measured and setting is not None:
        key = measured_key(setting, key)
    if not isinstance(key, str):
        key = key_token(*key)
    return ' '.join([time_signature, key] + source), setting


def encode_chorale(voices, time_signature, key):
    """Vier Stimmen (Sopran zuerst) -> (Quelle, Satz) im Format von
    token_format.py. ValueError, wenn der Choral nicht ins Raster passt."""
    return join_grid(*chorale_grid(voices), time_signature, key)


def time_signature_of(part):
    """Taktart einer Stimme als Token ('4/4'). Sie steht vorn in der Quelle,
    weil sie aus den Taktstrichen allein nicht hervorgeht (4/4 und alla breve
    sehen gleich aus), aber Betonung und harmonischen Rhythmus prägt. Wechselt
    ein Choral die Taktart, gilt die erste."""
    signatures = part.recurse().getElementsByClass(meter.TimeSignature)
    return signatures[0].ratioString if signatures else '4/4'


def chorale_entries(chorale, measured=True, estimate=None, hold_ties=False):
    """Die zwölf Transpositionen eines Chorals (music21-Partitur mit vier
    Stimmen) als Paare (Quelle, Satz). ValueError, wenn er nicht ins Raster
    passt.

    Die Tonart steht vorn in jeder Quelle: Ohne das Token müsste das Modell
    Grundton und Modus aus den Tönen erraten, was gerade an den Kadenzen am
    schwersten ist. Gemessen wird sie am Satz (measured_key);
    measured=False nimmt die Schätzung von music21 (estimate bzw.
    estimated_key), wie in config.ESTIMATED_KEYS_DATA_FILE.
    hold_ties: Überbindungen der Unterstimmen als Haltung (chorale_grid)."""
    time_signature = time_signature_of(chorale.parts[0])
    estimate = estimate or estimated_key(chorale)
    entries = []
    for interval in TRANSPOSITIONS:
        voices = [list(part.flatten().notesAndRests) for part in chorale.transpose(interval).parts]
        grids, bars = chorale_grid(voices, hold_ties)
        entries.append(join_grid(grids, bars, time_signature, _shifted(estimate, interval), measured))
    return entries


# ====== TONART ======

def sounding_chords(setting):
    """Satz -> je Sechzehntel (was in den vier Stimmen klingt, als
    MIDI-Nummern mit None für eine Pause; setzt der Sopran hier mit einem Ton
    ein?)."""
    sounding, steps = [None] * 4, []
    for group, _, _ in parse_grid(setting.split()):
        for voice, token in enumerate(group):
            if token != '_':
                midi = token_to_midi(token)
                sounding[voice] = midi if isinstance(midi, int) else None
        steps.append((tuple(sounding), group[0] != '_' and sounding[0] is not None))
    return steps


def final_chord_root(steps):
    """Grundton des Schlussklangs als Tonklasse: der letzte terzgeschichtete
    Klang aller vier Stimmen unter dem letzten Sopranton; None, wenn es keinen
    gibt."""
    last = max((i for i, (_, onset) in enumerate(steps) if onset), default=None)
    if last is None:
        return None
    for pitches, _ in reversed(steps[last:]):
        if None not in pitches:
            root = classify_pcs({pitch % 12 for pitch in pitches})[1]
            if root is not None:
                return root
    return None


def mode_shares(steps, final):
    """Wie gut jeder Modus auf dem Grundton final zum Satz passt: der Anteil
    der klingenden Dauer aller vier Stimmen, der in seinen Tonvorrat fällt
    (harmony.key_pitch_classes)."""
    durations = collections.Counter(pitch % 12 for pitches, _ in steps for pitch in pitches if pitch is not None)
    total = sum(durations.values())
    return {mode: sum(durations[pc] for pc in key_pitch_classes(final, mode)) / total for mode in MODES}


def measured_key(setting, fallback=None):
    """Tonart eines vierstimmigen Satzes, an ihm selbst gemessen:
    (Tonklasse des Grundtons, Modus aus harmony.MODES).

    Grundton ist der des Schlussklangs (final_chord_root): Ein Choral steht
    in der Tonart, in der er schließt. Den Modus entscheidet der Tonvorrat
    (mode_shares): Es gewinnt der Modus, in dessen Tonvorrat der größte Teil
    der klingenden Dauer fällt. Eine Kirchentonart gilt aber nur, wenn sie um
    CHURCH_MODE_MARGIN besser passt als Dur (mixolydisch) oder Moll (dorisch,
    phrygisch) auf demselben Grundton: Die Modi unterscheiden sich dort in
    einem oder zwei Tönen, und ein Satz in Moll mit vielen großen Sexten ist
    noch nicht dorisch.

    Was dabei gegeneinander steht: dorisch gegen Moll die große gegen die
    kleine Sexte; mixolydisch gegen Dur die kleine gegen die große Septime;
    phrygisch gegen Moll die kleine Sekunde und der Leitton der Molltonart
    eine Quarte höher (die große Terz über dem Grundton) gegen die große
    Sekunde und den eigenen Leitton.

    fallback: die Antwort, wenn der Satz keinen Schlussklang hat."""
    steps = sounding_chords(setting)
    final = final_chord_root(steps)
    if final is None:
        return fallback
    share = mode_shares(steps, final)
    best = max(MODES, key=share.get)      # bei Gleichstand der Modus, der in MODES vorn steht: Dur, dann Moll
    plain = tonal_key(final, best)[1]     # Dur oder Moll auf demselben Grundton
    if share[best] - share[plain] < CHURCH_MODE_MARGIN:
        best = plain
    return final, best


def estimated_key(chorale):
    """Tonart eines Chorals, wie music21 sie schätzt (Krumhansl-Analyse des
    Tonvorrats), als (Tonklasse des Grundtons, 'major'|'minor'). Bestimmt an
    den Stimmen, die in den Datensatz kommen: Instrumente, die wegfallen,
    sollen sie nicht mitbestimmen.

    Die Schätzung kennt nur Dur und Moll und richtet sich nach dem Tonvorrat,
    nicht danach, wo der Satz schließt: Bei 62 der 366 Choräle weicht sie von
    der gemessenen Tonart ab (measured_key). Sie gilt für Melodien ohne
    vierstimmigen Satz und für die Datendateien mit geschätzter Tonart
    (--estimated-keys)."""
    parts = vocal_parts(chorale)
    if len(parts) == len(chorale.parts):
        key = chorale.analyze('key')
    else:
        voices = stream.Score()
        for part in parts:
            voices.insert(0, part)
        key = voices.analyze('key')
    return key.tonic.pitchClass, key.mode


def _shifted(key, interval):
    """Tonart (Tonklasse, Modus) um interval Halbtöne transponiert."""
    return (key[0] + interval) % 12, key[1]


# ====== WAS VON DEN ÜBRIGEN CHORÄLEN BRAUCHBAR IST ======

def _voice_kind(part):
    """'soprano', 'alto', 'tenor' oder 'bass' für eine Singstimme, None für
    eine Instrumentalstimme. Im Korpus beginnt der Name jeder Singstimme mit
    der Stimmlage, auch wenn Instrumente mitgehen ('Soprano Oboe 1 Violin1')."""
    words = (part.partName or '').lower().split()
    return words[0] if words and words[0] in VOCAL_NAMES else None


def vocal_parts(chorale):
    """Die Stimmen, die in den Datensatz kommen: bei genau vier Stimmen alle,
    wie sie stehen (im Korpus Sopran, Alt, Tenor, Bass); sonst die benannten
    Singstimmen in der Reihenfolge der Stimmlagen, bei mehreren Sopranen der
    erste vorn."""
    parts = list(chorale.parts)
    if len(parts) == 4:
        return parts
    return sorted((part for part in parts if _voice_kind(part)),
                  key=lambda part: VOCAL_NAMES.index(_voice_kind(part)))


def snap_to_grid(elements):
    """Legt eine Stimme auf das Sechzehntelraster: Vorschlagsnoten (ohne eigene
    Dauer) und Töne, die zwischen zwei Rasterstellen einsetzen, entfallen, und
    der Ton davor klingt so lange weiter. Im Korpus trifft das nur Verzierungen
    im Sopran: einzelne Vorschläge und die Figur punktierte Achtel mit zwei
    Zweiunddreißigsteln, von denen das erste als Sechzehntel stehen bleibt.

    Verändert die Dauern der Noten. Returns (Noten und Pausen, Zahl der
    entfallenen Töne)."""
    kept, position, dropped = [], 0.0, 0
    for element in elements:
        length = float(element.quarterLength) * STEPS_PER_QUARTER
        if length == 0 or abs(position - round(position)) > 1e-6:
            if kept:
                kept[-1].quarterLength += element.quarterLength
            dropped += 1
        else:
            kept.append(element)
        position += length
    return kept, dropped


def cut_interludes(grids, bars):
    """Nimmt die Zwischenspiele der Instrumente aus einem Raster heraus.

    Wo keine Singstimme klingt, wird die Pause um ganze Takte gekürzt: Der
    Einsatz danach behält seine Stelle im Takt, und von der Pause bleibt
    weniger als ein Takt. Ein Vorspiel entfällt ganz (das Stück beginnt wie
    jeder Choral mit dem ersten Ton, notfalls als Auftakt), ein Nachspiel bis
    zum Ende des Takts, in dem der Schlusston liegt.

    Hat der Sopran keine einzige Fermate, bekommt der letzte Ton vor jedem
    herausgenommenen Zwischenspiel eine: In solchen Sätzen zeigt allein das
    Zwischenspiel das Zeilenende an, und ohne Fermaten wüsste kein Modell, wo
    eine Zeile schließt.

    Returns (Raster, Taktanfänge, herausgenommene Sechzehntel, ergänzte Fermaten)."""
    total = len(grids[0])
    resting = []                      # je Stimme und Rasterstelle: pausiert sie?
    for grid in grids:
        state, row = True, []
        for token in grid:
            state = token == 'R' if token != '_' else state
            row.append(state)
        resting.append(row)
    silent = [all(row[i] for row in resting) for i in range(total)]
    starts = [0] + sorted(bars)

    def place(position):
        """(Stelle im Takt, Länge des Takts) einer Rasterstelle."""
        k = bisect.bisect_right(starts, position) - 1
        end = starts[k + 1] if k + 1 < len(starts) else total
        return position - starts[k], end - starts[k]

    keep = [True] * total
    line_ends = []                    # letzte klingende Rasterstelle vor jedem Schnitt
    a = 0
    while a < total:
        if not silent[a]:
            a += 1
            continue
        b = a
        while b < total and silent[b]:
            b += 1
        if a == 0:
            cut = 0
        elif b == total:
            cut = next((start for start in starts if start >= a), total)
        else:
            cut = next((c for c in range(a, b) if place(c) == place(b)), b)
        if cut < b:
            keep[cut:b] = [False] * (b - cut)
            if a:
                line_ends.append(a - 1)
        a = b
    removed = keep.count(False)
    if not removed:
        return grids, bars, 0, 0

    soprano, added = list(grids[0]), 0
    if not any(token.endswith('^') for token in soprano):
        for end in line_ends:
            onset = next((i for i in range(end, -1, -1) if soprano[i] not in ('_', 'R')), None)
            if onset is not None and not soprano[onset].endswith('^'):
                soprano[onset] += '^'
                added += 1

    new_grids = []
    for grid, row in zip([soprano] + list(grids[1:]), resting):
        tokens, state = [], None      # pausiert die Stimme nach dem, was schon geschrieben ist?
        for i in range(total):
            if not keep[i]:
                continue
            token = grid[i]
            if token == '_' and row[i] != state:
                token = 'R'           # der Anfang dieser Pause lag im herausgenommenen Stück
            state = token == 'R' if token != '_' else state
            tokens.append(token)
        new_grids.append(tokens)
    new_position = {old: new for new, old in enumerate(i for i in range(total) if keep[i])}
    new_bars = {new_position[start] for start in bars if keep[start]} - {0}
    return new_grids, new_bars, removed, added


def rescue_chorale(chorale, interval=0, key=None, measured=True, hold_ties=False):
    """Was von einem Choral brauchbar ist, der nicht ohne Eingriff passt: die
    Melodie und, wenn es genau die vier Singstimmen gibt, Bachs Satz.

    interval: Transposition in Halbtönen; key: Tonart des Originals, wie
    music21 sie schätzt (estimated_key), wird sonst hier bestimmt. Sie gilt
    für eine Melodie ohne Satz und mit measured=False; sonst wird die Tonart
    am geretteten Satz gemessen (measured_key). hold_ties: Überbindungen der
    Unterstimmen als Haltung (chorale_grid).
    Returns (Quelle, Satz, changes) oder None, wenn keine Sopranstimme zu
    finden ist. Satz ist None ohne vierstimmigen Satz; changes zählt auf, was
    gegenüber dem Notentext des Korpus geändert ist. ValueError, wenn auch
    das Übrige nicht ins Raster passt."""
    changes, four_part = [], True
    if len(chorale.parts) != 4:
        kinds = [_voice_kind(part) for part in vocal_parts(chorale)]
        if 'soprano' not in kinds:
            return None
        four_part = kinds == list(VOCAL_NAMES)
        changes.append('ohne die Instrumentalstimmen' if four_part
                       else f'nur der Sopran (der Satz hat {len(kinds)} Singstimmen)')
    key = _shifted(key or estimated_key(chorale), interval)
    parts = vocal_parts(chorale.transpose(interval))  # auch bei 0: schreibt die Töne wie in der Datendatei
    voices, dropped = [], 0
    for part in parts:
        elements, count = snap_to_grid(list(part.flatten().notesAndRests))
        voices.append(elements)
        dropped += count
    if dropped:
        changes.append(('1 Ton' if dropped == 1 else f'{dropped} Töne')
                       + ' unter dem Sechzehntelraster weggelassen (Vorschlag oder Zweiunddreißigstel)')
    # Zwischenspiele: wo keine der Singstimmen klingt, auch wenn am Ende nur der Sopran bleibt
    grids, bars, cut, fermatas = cut_interludes(*chorale_grid(voices, hold_ties))
    if cut:
        changes.append(f'Zwischenspiele herausgenommen ({cut} Sechzehntel)')
    if fermatas:
        changes.append(f'{fermatas} Fermaten an den Zeilenenden ergänzt')
    source, setting = join_grid(grids if four_part else grids[:1], bars, time_signature_of(parts[0]), key, measured)
    return source, setting, changes


def fits_the_beat(source):
    """Zählt die Taktart in Vierteln oder Halben? Das Raster und alle Regeln
    rechnen mit Schlägen aus vier Sechzehnteln; ein 12/8-Takt hat Schläge aus
    sechs."""
    return source.split()[0].split('/')[1] != '8'


# ====== LIEDTEXT UND WIEDERHOLUNGEN ======

def grid_notes(part):
    """Die Töne einer Stimme, die im Datensatz einen Einsatz bekommen, der
    Reihe nach: [(Beginn in Vierteln, Note)]. Das sind alle, die aufs
    Sechzehntelraster fallen; die übrigen lässt snap_to_grid weg."""
    flat = part.flatten()
    out, position = [], 0.0
    for element in flat.notesAndRests:
        length = float(element.quarterLength) * STEPS_PER_QUARTER
        if length and abs(position - round(position)) <= 1e-6 and isinstance(element, note.Note):
            out.append((float(flat.elementOffset(element)), element))
        position += length
    return out


def note_text(element):
    """Die Silben unter einem Ton: {Nummer der Textzeile im Korpus: Silbe},
    geschrieben wie im Verzeichnis (Modulkopf)."""
    out = {}
    for lyric in element.lyrics:
        syllable = '_'.join((lyric.text or '').split())
        if syllable:
            out[lyric.number] = syllable + ('-' if lyric.syllabic in ('begin', 'middle') else '')
    return out


def chorale_text(notes, source):
    """Liedtext eines Chorals als Textzeilen (Format im Modulkopf).

    notes:  die Töne des Soprans mit Einsatz im Raster (grid_notes)
    source: die Quelle des Chorals; ihre Fermaten begrenzen seine Zeilen

    Der Korpus nummeriert die Textzeilen uneinheitlich. Deshalb werden sie in
    jeder Zeile des Chorals neu verteilt: Die Textzeilen, die dort vorkommen,
    füllen in ihrer Reihenfolge die Zeilen von oben. Sind es nur halb so viele
    wie im wiederholten Teil (dort zwei Strophen mit je zwei Durchgängen,
    danach zwei Strophen), bekommt jede die erste Zeile ihrer Strophe.
    Returns: Liste von Strings; leer ohne Text und wenn Töne und Einsätze
    nicht zusammenpassen."""
    onsets = [token for token in source_steps(source) if token not in ('_', 'R')]
    if len(onsets) != len(notes):
        return []
    syllables = [note_text(element) for _, element in notes]
    phrases, begin = [], 0             # je Zeile des Chorals: (Beginn, Ende, Textzeilen des Korpus)
    for index, token in enumerate(onsets):
        if token.endswith('^') or index == len(onsets) - 1:
            numbers = sorted({number for entry in syllables[begin:index + 1] for number in entry})
            phrases.append((begin, index + 1, numbers))
            begin = index + 1
    count = max((len(numbers) for _, _, numbers in phrases), default=0)
    rows = [['_'] * len(onsets) for _ in range(count)]
    for begin, end, numbers in phrases:
        stride = count // len(numbers) if numbers and count % len(numbers) == 0 else 1
        for position, number in enumerate(numbers):
            rows[position * stride][begin:end] = [entry.get(number, '_') for entry in syllables[begin:end]]
    lines = []
    for row in rows:
        while row and row[-1] == '_':
            row.pop()
        lines.append(' '.join(row))
    return lines


def repeat_spans(part, notes):
    """Die Wiederholungen einer Stimme als Paare [erster Ton, letzter Ton]
    (Stellen in notes, gezählt ab 0): Ein Teil reicht vom vorigen
    Wiederholungszeichen oder vom Anfang bis zum Zeichen an seinem Ende."""
    offsets = [offset for offset, _ in notes]
    spans, first = [], 0
    for measure in part.getElementsByClass(stream.Measure):
        begin = float(measure.offset)
        left, right = measure.leftBarline, measure.rightBarline
        if isinstance(left, bar.Repeat) and left.direction == 'start':
            first = bisect.bisect_left(offsets, begin - 1e-6)
        if isinstance(right, bar.Repeat) and right.direction == 'end':
            last = bisect.bisect_left(offsets, begin + float(measure.highestTime) - 1e-6) - 1
            if last >= first:
                spans.append([first, last])
            first = last + 1
    return spans


def text_and_repeats(chorale, source):
    """Was das Verzeichnis über den Notentext hinaus von einem Choral festhält:
    {'text': ..., 'repeats': ...}, jedes nur, wenn der Korpus es hat.

    Der Text steht im Korpus beim Sopran. Hat ein Choral Voltenklammern,
    entfallen die Wiederholungen: Der Datensatz enthält dann beide Schlüsse
    hintereinander."""
    notes = grid_notes(vocal_parts(chorale)[0])
    out = {}
    text = chorale_text(notes, source)
    if text:
        out['text'] = text
    if len(notes) == len([token for token in source_steps(source) if token not in ('_', 'R')]) \
            and not chorale.recurse().getElementsByClass('RepeatBracket'):
        repeats = repeat_spans(vocal_parts(chorale)[0], notes)
        if repeats:
            out['repeats'] = repeats
    return out


# ====== DER GANZE KORPUS ======

def _key_entries(source, estimate, measured):
    """Was das Verzeichnis zur Tonart eines Chorals festhält, wenn sie
    gemessen ist: 'key', das Token der Originaltonart, und 'key_music21', wo
    music21 eine andere schätzt."""
    if not measured:
        return {}
    token, guess = source.split()[1], key_token(*estimate)
    return {'key': token, **({'key_music21': guess} if guess != token else {})}


def build_dataset(max_chorales=0, rescued=True, measured=True, hold_ties=False):
    """Geht die Choräle des Korpus in der Reihenfolge der Riemenschneider-Nummern
    durch. max_chorales > 0 hört nach so vielen aufgenommenen Chorälen auf;
    rescued=False nimmt nur auf, was ohne Eingriff passt; measured=False
    schreibt die Tonarten, die music21 schätzt (estimated_key); hold_ties
    schreibt Überbindungen der Unterstimmen als Haltung (chorale_grid).

    Returns (chorales, excluded):
      chorales: je aufgenommenem Choral ein dict mit 'riemenschneider', 'bwv',
                'title' und 'entries' (die zwölf Paare); 'key' und
                'key_music21' (_key_entries); 'text' und 'repeats',
                soweit der Korpus sie hat (text_and_repeats); 'same_as', falls
                ein früherer Choral Ton für Ton derselbe ist (dessen Nummer). Erst
                die Choräle, die ohne Eingriff passen, dann die geretteten:
                sie haben zusätzlich 'rescued_from' (was nicht passte) und
                'changes' (was geändert ist).
      excluded: je übergangenem Choral 'riemenschneider', 'bwv', 'title' und
                'reason'; soweit brauchbar 'source', 'bach' und 'changes' in
                der Originaltonart, dazu 'text' und 'repeats'; 'same_as',
                wenn derselbe Satz schon aufgenommen ist
    """
    catalog = corpus.chorales.ChoraleListRKBWV().byRiemenschneider
    original = list(TRANSPOSITIONS).index(0)
    plain, saved, excluded, first_seen, first_original = [], [], [], {}, {}
    start = time.time()
    for number, chorale in enumerate(corpus.chorales.Iterator(), 1):
        if max_chorales and len(plain) + len(saved) >= max_chorales:
            break
        if number % 50 == 0:
            print(f'  {number} Choräle gelesen ({time.time() - start:.0f} s)', flush=True)
        info = {'riemenschneider': number, 'bwv': catalog[number]['bwv'], 'title': catalog[number]['title']}
        problem = estimate = None
        if len(chorale.parts) != 4:
            problem = f'{len(chorale.parts)} Stimmen'
        else:
            try:
                estimate = estimated_key(chorale)
                entries = chorale_entries(chorale, measured, estimate, hold_ties)
            except (ValueError, Music21Exception) as error:
                problem = str(error)
            else:
                steps = len(source_steps(entries[0][0]))
                if steps > MAX_STEPS:
                    problem = f'{steps} Sechzehntel lang (Grenze {MAX_STEPS})'
        if problem is None:
            first_original.setdefault(tuple(entries[original]), number)
            twin = first_seen.setdefault(tuple(entries), number)
            if twin != number:
                info['same_as'] = twin
            source = entries[original][0]
            plain.append({**info, **_key_entries(source, estimate, measured), **text_and_repeats(chorale, source),
                          'entries': entries})
            continue

        # Was nicht ohne Eingriff passt: retten, was brauchbar ist
        entry = {**info, 'reason': problem}
        excluded.append(entry)
        try:
            estimate = estimate or estimated_key(chorale)
            usable = rescue_chorale(chorale, key=estimate, measured=measured, hold_ties=hold_ties)
        except (ValueError, Music21Exception):
            usable = None
        if usable is None:
            continue
        source, setting, changes = usable
        entry.update({'source': source, 'changes': changes})
        extras = {**_key_entries(source, estimate, measured), **text_and_repeats(chorale, source)}
        if setting is None:
            entry['reason'] = f'{problem}: kein vierstimmiger Satz, nur die Melodie ist brauchbar'
            entry.update(extras)
            continue
        entry['bach'] = setting
        entry.update(extras)
        twin = first_original.setdefault((source, setting), number)
        if twin != number:
            entry['same_as'] = twin
            entry['reason'] = f'{problem}; derselbe Satz wie R{twin}'
        elif not fits_the_beat(source):
            entry['reason'] = (f'{problem}; Taktart {source.split()[0]}: das Raster zählt Schläge aus vier '
                               f'Sechzehnteln')
        elif rescued:
            entries = [rescue_chorale(chorale, interval, estimate, measured, hold_ties)[:2]
                       for interval in TRANSPOSITIONS]
            excluded.pop()
            saved.append({**info, 'rescued_from': problem, 'changes': changes, **extras, 'entries': entries})
    return plain + saved, excluded


def dataset_pairs(chorales):
    """Inhalt der Datendatei: die Paare aller Choräle hintereinander."""
    return [list(pair) for chorale in chorales for pair in chorale['entries']]


def write_index(path, chorales, excluded):
    """Schreibt das Verzeichnis der Choräle neben die Datendatei `path`.
    Returns: Pfad des Verzeichnisses."""
    index = {'chorales': [{k: v for k, v in chorale.items() if k != 'entries'} for chorale in chorales],
             'excluded': excluded}
    index_path = C.chorale_index_file(str(path))
    with open(index_path, 'w', encoding='utf-8') as f:
        json.dump(index, f, ensure_ascii=False, indent=1)
    return index_path


def write_dataset(path, chorales, excluded):
    """Schreibt die Datendatei und daneben das Verzeichnis der Choräle.
    Returns: Pfad des Verzeichnisses."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(dataset_pairs(chorales), f, ensure_ascii=False, indent=2)
    return write_index(path, chorales, excluded)


# ====== CLI ======

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--out', default=C.RAW_DATA_FILE, help='Zieldatei (Standard: config.RAW_DATA_FILE)')
    parser.add_argument('--max-chorales', type=int, default=0, metavar='N',
                        help='nach N aufgenommenen Chorälen aufhören (0 = alle)')
    parser.add_argument('--overwrite', action='store_true', help='eine vorhandene Zieldatei ersetzen')
    parser.add_argument('--index-only', action='store_true',
                        help='nur das Verzeichnis der Choräle schreiben; die vorhandene Datendatei bleibt unberührt')
    parser.add_argument('--without-rescued', action='store_true',
                        help='nur die Choräle aufnehmen, die ohne Eingriff passen (mit --estimated-keys der Inhalt von '
                             'config.LEGACY_DATA_FILE)')
    parser.add_argument('--estimated-keys', action='store_true',
                        help='die Tonart nicht am Satz messen, sondern von music21 schätzen lassen (nur Dur und Moll): '
                             'der Inhalt von config.ESTIMATED_KEYS_DATA_FILE')
    parser.add_argument('--hold-ties', action='store_true',
                        help='Überbindungen in Alt, Tenor und Bass als Haltung schreiben statt als neuen Einsatz: der '
                             'Inhalt von config.TIES_DATA_FILE')
    args = parser.parse_args(argv)

    if args.index_only and not Path(args.out).exists():
        sys.exit(f'{args.out} fehlt: --index-only schreibt das Verzeichnis zu einer vorhandenen Datendatei.')
    if Path(args.out).exists() and not (args.overwrite or args.index_only):
        sys.exit(f'{args.out} gibt es schon, nichts geschrieben. --overwrite ersetzt die Datei, '
                 f'--out wählt ein anderes Ziel, --index-only schreibt nur das Verzeichnis neu.')

    print('Lese die Choräle aus dem music21-Korpus ...')
    chorales, excluded = build_dataset(args.max_chorales, rescued=not args.without_rescued,
                                       measured=not args.estimated_keys, hold_ties=args.hold_ties)
    if args.index_only:
        with open(args.out, encoding='utf-8') as f:
            stored = json.load(f)
        if stored != dataset_pairs(chorales):
            sys.exit(f'{args.out} passt nicht zu dem, was der Korpus jetzt ergibt ({len(stored)} gegen '
                     f'{len(chorales) * len(TRANSPOSITIONS)} Einträge oder anderer Inhalt): kein Verzeichnis '
                     f'geschrieben. Eine Datei mit geschätzten Tonarten braucht --estimated-keys, eine ohne die '
                     f'geretteten Choräle --without-rescued, eine mit Überbindungen als Haltung --hold-ties.')
        index_path = write_index(args.out, chorales, excluded)
    else:
        index_path = write_dataset(args.out, chorales, excluded)

    twins = sum('same_as' in chorale for chorale in chorales)
    saved = [chorale for chorale in chorales if 'rescued_from' in chorale]
    print(f'\n{len(chorales)} Choräle in {len(TRANSPOSITIONS)} Transpositionen = '
          f'{len(chorales) * len(TRANSPOSITIONS)} Einträge: {args.out}'
          + (' (unverändert)' if args.index_only else ''))
    print(f'Verzeichnis der Choräle: {index_path}')
    if twins:
        print(f"{twins} davon gibt es doppelt (im Verzeichnis: 'same_as').")
    if not args.estimated_keys:
        modes = collections.Counter(chorale['key'].split(':')[1] for chorale in chorales)
        print('Tonarten, am Satz gemessen: ' + ', '.join(f'{count} {mode}' for mode, count in modes.most_common()))
        differing = [chorale for chorale in chorales if 'key_music21' in chorale]
        if differing:
            print(f"Bei {len(differing)} davon schätzt music21 eine andere (im Verzeichnis: 'key_music21'):")
            for chorale in differing:
                print(f"  R{chorale['riemenschneider']:<3} {chorale['title']}: {chorale['key']} "
                      f"statt {chorale['key_music21']}")
    if saved:
        print(f'Darunter {len(saved)} gerettete (hinter den übrigen):')
        for chorale in saved:
            print(f"  R{chorale['riemenschneider']:<3} {chorale['title']} (BWV {chorale['bwv']}): "
                  f"{chorale['rescued_from']}; {', '.join(chorale['changes']) or 'unverändert'}")
    if excluded:
        print(f'Nicht aufgenommen: {len(excluded)}')
        for entry in excluded:
            usable = 'Melodie und Satz' if 'bach' in entry else 'Melodie' if 'source' in entry else 'nichts'
            print(f"  R{entry['riemenschneider']:<3} {entry['title']} (BWV {entry['bwv']}): {entry['reason']} "
                  f"(im Verzeichnis: {usable})")


if __name__ == '__main__':
    main()
