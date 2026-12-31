"""Harmonische Analyse einer Melodie ohne Satz: welche Klänge Bach wohl darunter setzte.

Eine einstimmige Melodie hat keine Harmonien, aber sie legt welche nahe. Was sie nahelegt, ist hier an Bachs Sätzen
gezählt (Harmonies): je Schlag der Klang, also Stufe des Grundtons und Terz,

  - nach dem Ton der Melodie auf dem Schlag, dem davor und dem danach, je nach der Stelle in der Zeile (Beat.place);
    seltene Umgebungen erben von gröberen (LEVELS);
  - nach dem Klang des vorigen Schlags, ebenfalls je nach der Stelle (Beat.move).

Aus beidem folgt je Schlag, wie wahrscheinlich jeder Klang ist (vorwärts und rückwärts über die ganze Melodie), und die
Analyse (analysed) nennt den wahrscheinlichsten und seinen Anteil. Sie steht im selben Notenbild wie die eines Satzes,
also mit Akkordbezeichnungen, Stufen und Schlussformeln (analysis.py). Umkehrungen, Septimen und Vorhalte sagt sie
nicht: Eine Schlussformel heißt so, als stünden beide Klänge in Grundstellung.

Es ist ein Vorschlag. Wie oft er Bachs Satz trifft, sagt eine Kreuzprobe über die Melodiefamilien (cross_validate: kein
Satz derselben Melodie hilft). Mehr als zwei Sätze Bachs zu derselben Melodie kann man nicht verlangen (agreement):

                                                       Analyse     zwei Sätze Bachs
  je Schlag derselbe Grundton                          62,3 %          68,6 %
  am Zeilenschluss derselbe Klang                      74,7 %          82,8 %
  am Zeilenschluss dieselbe Schlussformel              68,1 %          76,9 %

Kein Gewinn waren in derselben Kreuzprobe eine eigene Ebene für die zweite Achtel des Schlags oder für schwere und
leichte Schläge (Grundton 62,0 bis 62,6 %) und statt des wahrscheinlichsten Klangs je Schlag die wahrscheinlichste Folge
(62,3 %).

Weil sie immer den wahrscheinlichsten Klang nennt, ist die Analyse schlichter als Bach: In Dur steht die Tonika auf 39 %
der Schläge (Bach 31 %) und die Dominante auf 28 % (23 %), in Moll die Tonika auf 30 % (22 %). Die Klänge wechseln fast
so oft (76 %, Bach 78 %).

Steht die Melodie selbst bei Bach, zählen ihre Sätze und die verwandter Melodien nicht mit (analyse): Die Analyse bleibt
ein Vorschlag aus den anderen und lässt sich mit Bachs Satz vergleichen.

Aufruf:
    python implied_harmony.py MELODIE [MELODIE ...]     Analyse von Dateien, die melody_input.py lesen kann
    python implied_harmony.py --measure                 rechnet die Tabelle oben nach
"""

import argparse
import collections
import dataclasses
import functools
import itertools
import random
import sys

import numpy as np

import config as C
from analysis import (beats, ending_text, key_text, line_degrees, line_endings, line_spans, line_texts,
                      numeral_text)
from data_prep import ORIGINAL_KEY, load_raw_dataset, melody_families, related_chorales, split_chorales
from harmony import triads_with
from notation import changes_only, nominal_bar, read_chorale
from token_format import lower_voices

# Was von einem Klang zählt: seine Terz. Ein Septakkord gehört zu seinem Dreiklang.
KINDS = {'Dur': 'Dur', 'Dom7': 'Dur', 'Dom7o5': 'Dur', 'Maj7': 'Dur', 'Maj7o5': 'Dur', 'uebermaessig': 'Dur',
         'Moll': 'Moll', 'Moll7': 'Moll', 'Moll7o5': 'Moll', 'MollMaj7': 'Moll',
         'vermindert': 'vermindert', 'Halbverm7': 'vermindert', 'Verm7': 'vermindert'}
CHORDS = tuple((root, kind) for root in range(12) for kind in ('Dur', 'Moll', 'vermindert'))
NUMBER = {chord: number for number, chord in enumerate(CHORDS)}
CLOSING = ('eins', 'schluss', 'danach')     # die Stellen am Zeilenschluss
ALPHA, MOVE_ALPHA = 16.0, 20.0              # so viele eigene Beobachtungen wiegt die nächstgröbere Zählung
MOVE_WEIGHT = 0.4                           # Gewicht der Übergänge gegenüber den Tönen
CALM = 0.75                                 # Potenz, mit der die Anteile halten, was sie sagen: Ohne sie (1) tut Bach am
                                            # Zeilenschluss, was sie zu 76 % erwarten, in der Kreuzprobe nur in 61 %
SURE = 0.5                                  # ab diesem Anteil gilt ein Klang als sicher
# Die Zahlen aus der Tabelle oben, in Prozent, an chorales-366-modes (compared nennt, was die Namen heißen)
HIT_RATE = {'beats': 62.3, 'endings': 74.7, 'cadences': 68.1}
AGREEMENT = {'beats': 68.6, 'endings': 82.8, 'cadences': 76.9}
# Terz und Quinte je Klang in Halbtönen und der Ton, den Bach dort in den Bass legt: in Dur und Moll zu 74 und 75 % den
# Grundton, im verminderten Dreiklang zu 84 % die Terz
TRIADS = {'Dur': (4, 7, 0), 'Moll': (3, 7, 0), 'vermindert': (3, 6, 3)}
BASS, FIRST_BASS = range(40, 56), 48        # accompaniment: E bis g, der erste Ton möglichst nahe bei c


# ====== DIE SCHLÄGE EINER MELODIE ======

@dataclasses.dataclass(frozen=True)
class Beat:
    """Was die Melodie von einem Schlag sagt."""
    step: int               # Rasterstelle
    tones: tuple            # die Töne einen Schlag davor, hier und einen danach: Halbtöne über der Tonika oder None
    place: str              # Stelle in der Zeile: 'schluss' (hier beginnt der Fermatenton), 'danach' (er klingt noch),
                            # 'eins' und 'zwei' (so viele Schläge vor ihm) oder 'innen'
    final: int = None       # am Schluss der letzten Zeile: der Schlusston der Tonart, Halbtöne über der Tonika
    move: str = ''          # wovon der Übergang vom vorigen Klang abhängt: 'beginn' einer Zeile, eine Stelle aus CLOSING,
                            # sonst 'schwer' oder 'leicht'


def melody_beats(layout):
    """Die Schläge eines Notenbilds (notation.read_chorale) als Beat."""
    total, tonic = sum(layout['bars']), layout['tonic']
    sounding, step = [None] * total, 0
    for midi, length, _, _ in itertools.chain.from_iterable(layout['voices'][0]):
        sounding[step:step + length] = [None if midi is None else (midi - tonic) % 12] * length
        step += length
    full, starts = nominal_bar(layout['meter']), [0, *itertools.accumulate(layout['bars'])]
    heavy = 8 if full == 16 else full
    lines, fermatas, out, bar = line_spans(layout), dict(layout['fermatas']), [], 0
    line, ends = 0, [next((start for start in fermatas if begin <= start < end), None) for begin, end in lines]

    def tone(step):
        return sounding[step] if 0 <= step < total else None
    for step, _, _ in beats(layout):
        bar += step >= starts[bar + 1]
        line += step >= lines[line][1]
        left = None if ends[line] is None else (ends[line] - step) / 4
        place = 'innen' if left is None or left > 2 else 'zwei' if left > 1 else 'eins' if left > 0 else \
            'schluss' if left > -1 else 'danach'
        inside = step - starts[bar] + (full - layout['bars'][0] if bar == 0 and layout['bars'][0] < full else 0)
        final = (layout['final'] - tonic) % 12 if line == len(lines) - 1 and place in CLOSING else None
        move = 'beginn' if step - lines[line][0] < 4 else place if place in CLOSING else \
            'schwer' if inside % heavy == 0 else 'leicht'
        out.append(Beat(step, (tone(step - 4), tone(step), tone(step + 4)), place, final, move))
    return out


# ====== ZÄHLEN UND LESEN ======

LEVELS = (lambda beat: (beat.place, beat.final, beat.tones),        # fein vor grob
          lambda beat: (beat.place, beat.final, beat.tones[1:]),
          lambda beat: (beat.place, beat.final, beat.tones[1]),
          lambda beat: beat.tones[1],
          lambda beat: None)


def mixed(counts, coarse, alpha):
    """Eine Zählung, geglättet mit der nächstgröberen Verteilung."""
    return (counts + alpha * coarse) / (counts.sum(-1, keepdims=True) + alpha)


def chord_number(chord, tonic):
    """Ein Klang des Notenbilds als Stelle in CHORDS; -1 für einen Schlag ohne Terzklang."""
    return -1 if chord is None else NUMBER[(chord[0] - tonic) % 12, KINDS[chord[1]]]


def named(number, tonic):
    """Eine Stelle in CHORDS als Klang des Notenbilds, in Grundstellung."""
    root, kind = CHORDS[number]
    return (root + tonic) % 12, kind, (root + tonic) % 12


class Harmonies:
    """Wie Bach harmonisiert, gezählt an Sätzen (Notenbilder aus notation.read_chorale), getrennt nach Dur und Moll."""

    def __init__(self, layouts):
        size = len(CHORDS)
        self.tones = collections.defaultdict(lambda: np.zeros(size))            # (Lesart, Ebene, Umgebung)
        self.moves = collections.defaultdict(lambda: np.zeros((size, size)))    # (Lesart, Beat.move oder None)
        for layout in layouts:
            mode, last = layout['mode'], -1
            for beat, (_, _, chord) in zip(melody_beats(layout), beats(layout)):
                number = chord_number(chord, layout['tonic'])
                if number >= 0:
                    for level, context in enumerate(LEVELS):
                        self.tones[mode, level, context(beat)][number] += 1
                    if last >= 0:
                        self.moves[mode, None][last, number] += 1
                        self.moves[mode, (beat.move, beat.final)][last, number] += 1
                last = number

    def shares(self, beat, mode):
        """Die Anteile der Klänge (CHORDS) auf einem Schlag nach seinen Tönen."""
        out = np.full(len(CHORDS), 1 / len(CHORDS))
        for level in reversed(range(len(LEVELS))):
            counts = self.tones.get((mode, level, LEVELS[level](beat)))
            out = out if counts is None else mixed(counts, out, ALPHA)
        return out

    def transitions(self, beat, mode):
        """Um wie viel öfter als sonst Bach hier von einem Klang (Zeile) in einen anderen (Spalte) geht, Logarithmus."""
        usual = mixed(self.tones[mode, len(LEVELS) - 1, None], np.full(len(CHORDS), 1 / len(CHORDS)), 1)
        moves = mixed(self.moves[mode, None], usual, MOVE_ALPHA)
        own = self.moves.get((mode, (beat.move, beat.final)))
        return np.log((moves if own is None else mixed(own, moves, MOVE_ALPHA)) / usual)

    def read(self, layout, fixed=()):
        """Je Schlag einer Melodie die Anteile aller Klänge (CHORDS), nach allen ihren Tönen. fixed: {Nummer eines
        Schlags: der Klang (Nummer in CHORDS), der dort feststeht}."""
        row, mode = melody_beats(layout), layout['mode']
        local = np.log([self.shares(beat, mode) for beat in row])
        for index in fixed:
            local[index, np.arange(len(CHORDS)) != fixed[index]] = -np.inf
        steps = [MOVE_WEIGHT * self.transitions(beat, mode) for beat in row[1:]]
        ahead, behind = [local[0]], [np.zeros(len(CHORDS))]
        for own, step in zip(local[1:], steps):
            ahead.append(own + np.logaddexp.reduce(ahead[-1][:, None] + step, axis=0))
        for own, step in zip(local[:0:-1], steps[::-1]):
            behind.append(np.logaddexp.reduce(step + own + behind[-1], axis=1))
        weights = CALM * (np.array(ahead) + np.array(behind[::-1]))
        return np.exp(weights - np.logaddexp.reduce(weights, axis=1, keepdims=True))


# ====== ANALYSE ======

@functools.lru_cache(1)
def bach_layouts(data_file):
    """Bachs Sätze einer Datendatei als Notenbilder, in der Originaltonart."""
    raw = load_raw_dataset()
    return [read_chorale(source, lower_voices(setting)) for source, setting in raw[ORIGINAL_KEY::12]]


@functools.lru_cache(4)
def harmonies(data_file, without=frozenset()):
    """Harmonies aus den Sätzen einer Datendatei, ohne die mit den Nummern in `without`."""
    return Harmonies(layout for number, layout in enumerate(bach_layouts(data_file)) if number not in without)


# Welche Klänge aus CHORDS zu einer Terz in particle_search.chord_label gehören
THIRDS = {'M': ('Dur',), 'm': ('Moll', 'vermindert'), '-': ('Dur', 'Moll', 'vermindert')}


def closing_beats(layout):
    """Der letzte Schlag jeder Zeile, auf dem ein Ton klingt: {Nummer der Zeile ab 0: Nummer des Schlags}."""
    lines, out = line_spans(layout), {}
    for index, beat in enumerate(melody_beats(layout)):
        if beat.tones[1] is not None:
            out[next(line for line, (_, end) in enumerate(lines) if beat.step < end)] = index
    return out


def fixed_beats(layout, closes):
    """Die gewählten Schlussklänge [(Zeile ab 0, Tonklasse des Grundtons, Terz)] für Harmonies: {Schlag: Klang}."""
    beat_of = closing_beats(layout)
    return {beat_of[line]: NUMBER[(root - layout['tonic']) % 12, THIRDS[third][0]] for line, root, third in closes or ()
            if line in beat_of}


def expected_labels(source, repeats=None, closes=None):
    """Was die Analyse der Suche sagt (config.ANALYSIS_DECIDES): {Rasterstelle eines Schlags: {(Grundton, Terz) wie in
    particle_search.chord_label: log Anteil}}, leer ohne Tonart-Token. closes: gewählte Schlussklänge (fixed_beats). Die
    Melodie läuft dann auf sie zu, und die Schläge, auf denen sie stehen, fehlen: Dort entscheidet die Wahl.

    Gezählt sind nur die Trainingschoräle des geltenden Splits: Von Bachs Satz einer zurückgehaltenen Melodie erfährt die
    Suche auf diesem Weg nichts."""
    raw = load_raw_dataset()
    trained = frozenset(split_chorales(raw)['train'])
    layout = read_chorale(source, [], repeats=repeats)
    if layout['tonic'] is None:
        return {}
    counted, fixed = harmonies(C.RAW_DATA_FILE, frozenset(range(len(raw) // 12)) - trained), fixed_beats(layout, closes)
    columns = {((root + layout['tonic']) % 12, third): [NUMBER[root, kind] for kind in kinds]
               for root in range(12) for third, kinds in THIRDS.items()}
    return {beat.step: {label: float(np.log(own[column].sum())) for label, column in columns.items()}
            for number, (beat, own) in enumerate(zip(melody_beats(layout), counted.read(layout, fixed)))
            if beat.tones[1] is not None and number not in fixed}


def analysed(layout, counted, closes=None):
    """Das Notenbild einer Melodie mit den Klängen, die sie nahelegt: 'harmony' und 'chords' wie in dem eines Satzes, dazu
    'shares', je Schlag die Anteile aller Klänge (CHORDS). layout: aus notation.read_chorale, mit Tonart; counted:
    Harmonies; closes: gewählte Schlussklänge (fixed_beats), auf die sie dann zuläuft."""
    shares = counted.read(layout, fixed_beats(layout, closes))
    chords = iter([None if beat.tones[1] is None else named(own.argmax(), layout['tonic'])
                   for beat, own in zip(melody_beats(layout), shares)])
    harmony = [[(length, next(chords)) for length, _ in segments] for segments in layout['harmony']]
    return {**layout, 'harmony': harmony, 'chords': changes_only(harmony), 'shares': shares}


def analyse(source, text=None, repeats=None, closes=None):
    """Die Analyse einer Melodie (Quelle mit Tonart-Token): ihr Notenbild aus analysed. Bachs Sätze zu derselben oder einer
    verwandten Melodie zählen nicht mit; 'related' sagt, wie viele das sind."""
    related = frozenset(related_chorales(source, load_raw_dataset(), repeats=repeats))
    layout = analysed(read_chorale(source, [], text, repeats), harmonies(C.RAW_DATA_FILE, related), closes)
    return {**layout, 'related': len(related)}


def unsure(layout):
    """Die Rasterstellen der Schläge, deren Klang unsicher ist (SURE)."""
    return [step for (step, _, chord), own in zip(beats(layout), layout['shares']) if chord and own.max() < SURE]


def accompaniment(layout):
    """Die Klänge der Analyse zum Mitspielen: [(Rasterstelle, Länge, [Tonhöhen vom Bass aufwärts])].

    Es ist kein Satz, nur der Dreiklang: ein Ton im Bass (TRIADS), die übrigen eng unter der Melodie, sodass zusammen mit
    ihr keiner fehlt. Bleibt der Klang, bleibt er liegen, solange er unter der Melodie Platz hat und vollständig ist, aber
    nicht über ein Zeilenende hinweg."""
    melody = [midi for bar in layout['voices'][0] for midi, length, *_ in bar for _ in range(length)]
    ends, out, last = {end for _, end in line_spans(layout)}, [], None
    for step, length, chord in beats(layout):
        sung = [midi for midi in melody[step:step + length] if midi is not None]
        if chord is None or not sung:
            continue
        third, fifth, low = TRIADS[chord[1]]
        needed = {(chord[0] + interval) % 12 for interval in (0, third, fifth)}
        if last == chord and step == sum(out[-1][:2]) and step not in ends and out[-1][2][-1] < min(sung) \
                and needed <= {midi % 12 for midi in (sung[0], *out[-1][2])}:
            out[-1] = (out[-1][0], out[-1][1] + length, out[-1][2])
            continue
        bass = (chord[0] + low) % 12
        inner = needed - {bass, sung[0] % 12}
        upper = sorted(min(sung) - 1 - (min(sung) - 1 - tone) % 12 for tone in (inner if len(inner) == 2 else inner | {bass}))
        near = out[-1][2][0] if out else FIRST_BASS
        lows = [midi for midi in BASS if midi % 12 == bass and midi < upper[0]] or [upper[0] - 1 - (upper[0] - 1 - bass) % 12]
        out.append((step, length, [min(lows, key=lambda midi: (abs(midi - near), midi)), *upper]))
        last = chord
    return out


def closes(layout, others=2, least=0.1):
    """Die Schlüsse der Zeilen, in denen ein Ton steht: je Zeile 'line' (ihre Nummer ab 0), 'tone' (Tonklasse des
    Schlusstons), 'chord', 'share' (sein Anteil), 'others' ([(Klang, Anteil)]: was sonst naheliegt, höchstens so viele und
    mit mindestens `least`), 'choices' (alle Dreiklänge, in denen der Schlusston vorkommt, der naheliegende zuerst:
    [(Tonklasse des Grundtons, Terz, Anteil)]) und was analysis.line_endings nennt."""
    tonic, out = layout['tonic'], []
    row = [(beat, own) for beat, own in zip(melody_beats(layout), layout['shares']) if beat.tones[1] is not None]
    for line, ((begin, end), ending) in enumerate(zip(line_spans(layout), line_endings(layout))):
        *_, (beat, shares) = [(None, None), *(entry for entry in row if begin <= entry[0].step < end)]
        if beat is not None:
            chosen, *near = np.argsort(-shares, kind='stable')
            tone = (beat.tones[1] + tonic) % 12
            choices = [(root, third, float(shares[NUMBER[(root - tonic) % 12, THIRDS[third][0]]]))
                       for root, third in triads_with(tone)]
            out.append({**ending, 'line': line, 'tone': tone, 'chord': named(chosen, tonic),
                        'share': float(shares[chosen]), 'choices': sorted(choices, key=lambda choice: -choice[2]),
                        'others': [(named(i, tonic), float(shares[i])) for i in near[:others] if shares[i] >= least]})
    return out


def percent(value):
    return f"{100 * value:.0f} %"


def hit_rate_text():
    """Was von der Analyse zu halten ist, in einem Satz."""
    return (f"Auf einer Melodie, die sie nicht kennt, trifft die Analyse {HIT_RATE['beats']:.0f} % von Bachs Grundtönen und "
            f"{HIT_RATE['endings']:.0f} % seiner Schlussklänge; zwei Sätze Bachs zu derselben Melodie stimmen zu "
            f"{AGREEMENT['beats']:.0f} und {AGREEMENT['endings']:.0f} % überein.")


def others_text(close, layout):
    """Was an einem Zeilenschluss aus closes sonst naheliegt: 'vi 15 %, III 12 %'."""
    return ', '.join(f"{numeral_text(chord, layout)} {percent(own)}" for chord, own in close['others'])


def close_text(close, layout):
    """Ein Zeilenschluss aus closes: 'V–I  GS (78 %), sonst ii 15 %'."""
    others = others_text(close, layout)
    return f"{ending_text(close, layout)} ({percent(close['share'])})" + (f", sonst {others}" if others else '')


def report(layout):
    """Eine Analyse in Zeilen für die Kommandozeile: je Zeile der Melodie ihr Text, die Stufen der Schläge und der
    Schluss."""
    texts, degrees = line_texts(layout), line_degrees(layout, unsure(layout))
    width = max(map(len, degrees), default=0)
    out = [f"Harmonische Analyse in {key_text(layout)}, ein Vorschlag nach Bachs Sätzen (? unsicher):"]
    for close in closes(layout):
        line = close['line']
        out.append(f"  {line + 1:>2}  {degrees[line]:<{width}}  {close_text(close, layout)}"
                   + (f"   {texts[line]}" if texts else ''))
    return out


def closing_report(layout):
    """Dasselbe in einer Zeile: 'Bach schlösse die Zeilen wohl auf I, V, I'."""
    return "Bach schlösse die Zeilen wohl auf " + ', '.join(numeral_text(close['chord'], layout)
                                                            for close in closes(layout))


# ====== NACHMESSEN ======

def same_chord(one, other):
    """Steht derselbe Klang da: Grundton und Terz?"""
    return one is not None and other is not None and (one[0], KINDS[one[1]]) == (other[0], KINDS[other[1]])


def compared(ours, bachs):
    """Wie weit zwei Notenbilder mit denselben Schlägen übereinstimmen: {'beats': je Schlag mit Klängen in beiden, ob der
    Grundton derselbe ist, 'endings': je Zeile, ob der Schlussklang es ist, 'cadences': ob die Schlussformel es ist}"""
    pairs = [(a, b) for (_, _, a), (_, _, b) in zip(beats(ours), beats(bachs)) if a and b]
    ends = [(a, b) for a, b in zip(line_endings(ours), line_endings(bachs)) if a['final'] and b['final']]
    return {'beats': [a[0] == b[0] for a, b in pairs],
            'endings': [same_chord(a['final'], b['final']) for a, b in ends],
            'cadences': [a['cadence'] == b['cadence'] for a, b in ends]}


def cross_validate(folds=10, seed=0):
    """Kreuzprobe über Melodiefamilien: Jeder Satz Bachs wird mit der Analyse seiner Oberstimme verglichen, die aus den
    Sätzen aller anderen Teile gezählt ist. Returns: Prozentsätze wie HIT_RATE."""
    layouts, families = bach_layouts(C.RAW_DATA_FILE), list(melody_families(load_raw_dataset()))
    random.Random(seed).shuffle(families)
    found = collections.defaultdict(list)
    for fold in range(folds):
        held = sorted(itertools.chain.from_iterable(families[fold::folds]))
        counted = Harmonies(layout for number, layout in enumerate(layouts) if number not in held)
        for number in held:
            for name, hits in compared(analysed(layouts[number], counted), layouts[number]).items():
                found[name] += hits
    return {name: round(100 * float(np.mean(hits)), 1) for name, hits in found.items()}


def moved(layout, interval):
    """Das Notenbild mit Klängen und Tonika um so viele Halbtöne versetzt."""
    return {**layout, 'tonic': (layout['tonic'] + interval) % 12, 'harmony': [
        [(length, chord and ((chord[0] + interval) % 12, chord[1], (chord[2] + interval) % 12)) for length, chord in row]
        for row in layout['harmony']]}


def agreement(alike=0.9):
    """Wie weit zwei Sätze Bachs zu derselben Melodie übereinstimmen, in Prozent wie HIT_RATE: je Satz gegen die
    anderen zu ihr, gemittelt über die Sätze. Dieselbe Melodie heißt: gleiche Zeilen und auf mindestens so vielen
    Schlägen derselbe Ton, auch transponiert; verglichen wird auf diesen Schlägen."""
    layouts, found = bach_layouts(C.RAW_DATA_FILE), collections.defaultdict(list)

    def tones(layout):
        return [None if beat.tones[1] is None else (beat.tones[1] + layout['tonic']) % 12 for beat in melody_beats(layout)]
    for family in melody_families(load_raw_dataset()):
        for number in family:
            own, shares = layouts[number], collections.defaultdict(list)
            for other in (layouts[n] for n in family if n != number):
                if line_spans(own) != line_spans(other) or len(beats(own)) != len(beats(other)):
                    continue
                steps = [None if a is None or b is None else (a - b) % 12 for a, b in zip(tones(own), tones(other))]
                (interval, count), = collections.Counter(steps).most_common(1)
                shifted = moved(other, interval or 0)
                if interval is None or count < alike * len(steps) or shifted['harmony'] == own['harmony']:
                    continue                        # eine andere Melodie oder derselbe Satz
                hits = compared(own, shifted)
                for name in hits:
                    shares[name].append(np.mean(hits[name]))
            for name, values in shares.items():
                found[name].append(np.mean(values))
    return {name: round(100 * float(np.mean(values)), 1) for name, values in found.items()}, len(found['beats'])


# ====== CLI ======

def main(argv=None):
    from melody_input import MelodyError, melody_source, read_melody
    parser = argparse.ArgumentParser(description="Harmonische Analyse einer Melodie ohne Satz")
    parser.add_argument('melodies', nargs='*', metavar='MELODIE', help="MusicXML oder Token-Text (melody_input.py)")
    parser.add_argument('--measure', action='store_true', help="die Trefferquoten nachrechnen")
    args = parser.parse_args(argv)
    if args.measure:
        print(f"Kreuzprobe: {cross_validate()}")
        rates, count = agreement()
        print(f"Sätze Bachs zu derselben Melodie ({count}): {rates}")
    elif not args.melodies:
        parser.error("Es fehlt eine Melodie.")
    for path in args.melodies:
        try:
            melody = read_melody(path)
            if melody.key is None:
                raise MelodyError(f"{path}: Es fehlt die Tonart.")
        except MelodyError as error:
            sys.exit(str(error))
        print(melody.title or path)
        print('\n'.join(report(analyse(melody_source(melody), melody.text, melody.repeats))))


if __name__ == '__main__':
    main()
