"""Kennwerte einer Choralmelodie, und wie eine Menge von Melodien neben den vorhandenen steht.

Aufruf:
    python melody_features.py DATEI [DATEI ...]

liest Melodien im Token-Format oder als MusicXML (melody_input.py) und stellt ihre Kennwerte
neben die der vorhandenen Choräle: Mittel mit Standardfehler und die Quantile 5, 50 und 95 %.
Der Abstand der Mittel steht in Standardfehlern der Choräle; ab zwei ist er markiert.

Sechs Gruppen, und die Trennung ist der Zweck der Sache:

  Auswahl    Nach diesen Kennwerten zieht compose.py unter den Kandidaten (CHOSEN). Dass sie
             stimmen, ist damit erreicht und belegt nichts.
  Kontrolle  Kein Schritt des Programms benutzt sie. Nur sie sagen, ob die erfundenen Melodien
             den vorhandenen gleichen. Wechselt einer von hier in die Auswahl, sagt er das nicht mehr.
  Extreme    Was beim Singen und Hören stört (EXTREMES). Melodien damit scheiden aus, wo
             config.MELODY_DROP_EXTREMES gilt.
  Typen      Woraus die Indizes der Typen bestehen (melody_types.py), soweit es nicht schon zur Auswahl gehört. Zeilen
             und Motive zählen, wie sie gesungen werden: Ein wiederholter Teil kommt zweimal.
  Bauplan    Rhythmus, Form, Schlusstöne und Lage, also was melody_plan.py festlegt.
  Text       nur bei Melodien mit Text: Wie liegen die Betonungen (syllables.py) in der Melodie?

Festlegungen (melody_notes.py nennt die übrigen): Intervalle zählen innerhalb der Zeilen; Anteile
stehen in Prozent; ein Kennwert, zu dem eine Melodie nichts beiträgt (kein Sprung, keine zweite
Zeile), fehlt bei ihr und zählt nicht als null. Die vorhandenen Melodien sind je Familie die
erste. „Bekannte Wendungen" sind Folgen von acht Intervallen, die auch in einem Choral einer
anderen Familie stehen. „Selten" ist, was die Choräle an vergleichbarer Stelle in weniger als
RARE Prozent der Fälle tun (Usage): ein Schritt in den Schlusston unter den Zeilen, die im selben
Tongeschlecht auf derselben Stufe schließen, eine Tonwiederholung unter den Tönen auf demselben
Schlag mit denselben Dauern (ihrer und der des Tons davor). Für zwei Schritte hintereinander und
für die Rückkehr zum vorletzten Ton (c d c) gilt die Grenze RARE_PAIR, und verglichen wird unter
den Tönen auf demselben Schlag mit denselben Dauern, vor denen ein Schritt gleicher Richtung und
Art steht. Auch dabei zählt die eigene Familie nicht mit.
"""

import argparse
import bisect
import collections
import functools
import itertools
import math
import statistics
import sys

from data_prep import load_chorale_index
from harmony import key_pitch_classes, tonal_key
from melody_model import READINGS, REPEATS, chromatic_steps
from melody_notes import OFF_BEAT, corpus, members, read_tune
from syllables import read_row

QUANTILES = (0.05, 0.5, 0.95)
SAME_LINE = 0.9         # ab dieser Ähnlichkeit (likeness) gilt eine Zeile als Wiederkehr einer früheren
WIDE_LINE = 14          # Halbtöne, ab denen der Umfang einer Zeile ein Extrem ist
GRAM = 8                # Intervalle einer bekannten Wendung
RARE = 3.0              # Prozent, unter denen etwas in den Chorälen selten ist (Usage)
RARE_PAIR = 1.0         # dasselbe für zwei Schritte hintereinander: Was Choräle dort in 1 bis 3 % der Fälle tun, kommt
                        # in den Kandidaten schon so oft vor wie bei ihnen
RARE_PRIOR = 2.0        # und so viele Beobachtungen wiegt dabei die gröbere Zählung
SIGNIFICANT = 2.0       # Standardfehler, ab denen ein Abstand markiert wird


# ====== HILFSGRÖSSEN ======

def share(flags):
    """Anteil in Prozent; None, wenn es nichts zu zählen gibt."""
    flags = list(flags)
    return 100 * sum(flags) / len(flags) if flags else None


def mean(values):
    values = list(values)
    return statistics.mean(values) if values else None


def differences(values):
    return tuple(b - a for a, b in itertools.pairwise(values))


def interval_grams(pitches, size=GRAM):
    steps = differences(pitches)
    return {steps[start:start + size] for start in range(len(steps) - size + 1)}


def common_length(a, b):
    """Länge der längsten gemeinsamen Teilfolge."""
    row = [0] * (len(b) + 1)
    for x in a:
        diagonal = 0
        for column, y in enumerate(b, 1):
            diagonal, row[column] = row[column], diagonal + 1 if x == y else max(row[column], row[column - 1])
    return row[-1]


def likeness(a, b):
    """Gemeinsame Töne zweier Zeilen in gleicher Reihenfolge, gemessen an ihrer mittleren Länge."""
    return 2 * common_length(a, b) / (len(a) + len(b))


def raised_sixth(mode):
    """Die große Sexte der Molltonart (fis in a-Moll, auch phrygisch), wo die Leiter sie nicht hat; sonst None."""
    tonic, quality = tonal_key(0, mode)
    sixth = (tonic + 9) % 12
    return sixth if quality == 'minor' and sixth not in key_pitch_classes(0, mode) else None


@functools.lru_cache(None)
def home_tones(mode):
    """Die Leiter und die große Sexte der Molltonart, die zu ihrer melodischen Form gehört. Alles andere ist fremd."""
    return frozenset(key_pitch_classes(0, mode)) | {raised_sixth(mode)} - {None}


class Shape:
    """Was mehrere Kennwerte einer Melodie brauchen, einmal gerechnet."""

    def __init__(self, tune, known=None, rows=(), usage=None, bits=None):
        """rows: die Textzeilen (syllables.read_row), die erste und die des zweiten Durchgangs."""
        self.tune, self.known, self.rows, self.usage, self.bits = tune, known, rows, usage, bits
        self.pitches, self.lines = tune.pitches, tune.lines
        self.line_steps = [differences(line) for line in self.lines]
        self.steps = [step for row in self.line_steps for step in row]

    @functools.cached_property
    def scale(self):
        """Tonvorrat der Tonart, in Halbtönen über dem Grundton."""
        return key_pitch_classes(0, self.tune.mode)

    @functools.cached_property
    def moves(self):
        """(Stufe, Schritt von dort) für jeden Schritt innerhalb einer Zeile."""
        return [(line[index] % 12, step) for line, row in zip(self.lines, self.line_steps)
                for index, step in enumerate(row)]

    @functools.cached_property
    def unresolved(self):
        """Je Schritt innerhalb einer Zeile: Verlässt er einen fremden Ton anders als im Halbton?"""
        home = home_tones(self.tune.mode)
        return [degree not in home and abs(step) != 1 for degree, step in self.moves]

    @functools.cached_property
    def chromatic(self):
        """Je Schritt innerhalb einer Zeile: Wechselt er nur das Vorzeichen einer Stufe (f fis in C-Dur)?"""
        steps = chromatic_steps(self.tune.mode)
        return [move in steps for move in self.moves]

    @functools.cached_property
    def quick_steps(self):
        """Die Schritte, an denen ein Ton zwischen den Schlägen beteiligt ist."""
        slots = self.tune.slots
        return [b - a for a, b, left, right in zip(self.pitches, self.pitches[1:], slots, slots[1:])
                if left.left and OFF_BEAT in (left.beat, right.beat)]

    @functools.cached_property
    def turns(self):
        """(Schritt, kehrt der nächste die Richtung um?) für je zwei Schritte einer Zeile."""
        return [(a, a * b < 0) for row in self.line_steps for a, b in itertools.pairwise(row)]

    @functools.cached_property
    def pairs(self):
        return step_pairs(self.tune)

    @functools.cached_property
    def motifs(self):
        """Alle Folgen von drei Schritten innerhalb der Zeilen."""
        return [row[start:start + 3] for row in self.line_steps for start in range(len(row) - 2)]

    @functools.cached_property
    def recurring(self):
        """Je Zeile nach der ersten: Gleicht sie einer früheren?"""
        return [max(likeness(line, other) for other in self.lines[:number]) >= SAME_LINE
                for number, line in enumerate(self.lines) if number]

    @functools.cached_property
    def heard(self):
        """Die Zeilen, wie sie gesungen werden: Ein wiederholter Teil kommt zweimal."""
        slots, out = self.tune.slots, []
        spans = {slots[last].line: slots[first].line for first, last in self.tune.repeats}
        for number, line in enumerate(self.lines):
            out.append(line)
            if number in spans:
                out += self.lines[spans[number]:number + 1]
        return out

    @functools.cached_property
    def rhythms(self):
        """Je Zeile Stelle im Takt und Dauer der Töne, ohne die Dauer des Schlusstons."""
        rows = [[] for _ in self.lines]
        for slot in self.tune.slots:
            rows[slot.line].append((slot.pos, slot.length if slot.left else 0))
        return [tuple(row) for row in rows]

    @functools.cached_property
    def ends(self):
        return [line[-1] for line in self.lines]

    @functools.cached_property
    def peaks(self):
        return [max(line) for line in self.lines]

    @functools.cached_property
    def lows(self):
        return [min(line) for line in self.lines]

    @functools.cached_property
    def sung(self):
        """Je Textzeile und Melodiezeile ihre Silben: (betont?, Word, Schlag, Höhe, höchste Höhe, reicht sie bis zum
        Schlusston?)."""
        out = []
        for row in self.rows:
            found = [entry for entry in row if entry[0] < len(self.pitches)]
            lines = {}
            for number, (onset, word, index) in enumerate(found):
                slot = self.tune.slots[onset]
                end = min(found[number + 1][0] if number + 1 < len(found) else len(self.pitches), onset + slot.left + 1)
                lines.setdefault(slot.line, []).append((word.marks[index] == 2, word, slot.beat, self.pitches[onset],
                                                        max(self.pitches[onset:end]), end == onset + slot.left + 1))
            out += lines.values()
        return out


def closing_steps(tune):
    """Je Zeile der Schritt in den Schlusston und seine Kontexte (Usage): Tongeschlecht, dazu die Stufe des
    Schlusstons."""
    reading = READINGS[tune.mode]
    return [((('Schluss', reading), ('Schluss', reading, line[-1] % 12)), line[-1] - line[-2])
            for line in tune.lines if len(line) > 1]


def repetitions(tune):
    """Je Schritt innerhalb einer Zeile, ob er den Ton wiederholt, und die Kontexte dafür (melody_model.REPEATS)."""
    return [(tuple(context(slot) for context in REPEATS), a == b)
            for slot, a, b in zip(tune.slots[1:], tune.pitches, tune.pitches[1:]) if slot.index]


def step_class(step):
    """Richtung und Art eines Schritts: 0 Wiederholung, sonst mit Vorzeichen 1 Sekunde, 2 Terz, 3 Sprung."""
    size = bisect.bisect((1, 3, 5), abs(step))
    return size if step > 0 else -size


@functools.lru_cache(None)
def pair_contexts(before, slot_context):
    """Kontexte (Usage) eines Schritts und einer Rückkehr nach einem Schritt der Art before (None am Zeilenanfang):
    dazu Schlusston und Schlag, dazu die Dauern."""
    return tuple(((kind, before), (kind, before, *slot_context[:2]), (kind, before, *slot_context))
                 for kind in ('Schritt', 'Rückkehr'))


def step_pairs(tune):
    """(Schritte, Rückkehren), je mit Kontexten: für jeden Schritt innerhalb einer Zeile seine Richtung und Art
    (step_class) und für jeden, vor dem keine Wiederholung steht, ob er zum vorletzten Ton zurückführt."""
    steps, returns, before = [], [], None
    for slot, a, b, c in zip(tune.slots[1:], (None, *tune.pitches), tune.pitches, tune.pitches[1:]):
        if not slot.index:
            before = None
            continue
        step, back = pair_contexts(before, (not slot.left, slot.beat, slot.before, slot.length))
        steps.append((step, step_class(c - b)))
        if before:
            returns.append((back, a == c))
        before = step_class(c - b)
    return steps, returns


def runs_stepwise(row, count=3):
    """Gehen `count` Schritte hintereinander in Sekunden in dieselbe Richtung?"""
    return any(all(0 < sign * step <= 2 for step in row[start:start + count])
               for start in range(len(row) - count + 1) for sign in (1, -1))


def longest(row, matches):
    """Länge der längsten Folge von Schritten, für die matches gilt."""
    return max((len(list(group)) for found, group in itertools.groupby(row, matches) if found), default=0)


def crosses_tritone(row):
    """Liegen zwei Töne eines Laufs in Sekunden, der seine Richtung behält, einen Tritonus auseinander (f g a h)?"""
    runs = [list(run) for rising, run in itertools.groupby(row, lambda step: step > 0 if 0 < abs(step) <= 2 else None)
            if rising is not None]
    return any(abs(sum(run[start:stop])) == 6
               for run in runs for start, stop in itertools.combinations(range(len(run) + 1), 2))


def same_edges(shape):
    """Je Zeile, die keiner früheren gleicht: Hat sie den höchsten oder den tiefsten Ton der Zeile davor?"""
    return [shape.peaks[line] == shape.peaks[line - 1] or shape.lows[line] == shape.lows[line - 1]
            for line, again in enumerate(shape.recurring, 1) if not again]


def lines_in_pairs(shape):
    """Je gesungener Zeile: Gleicht sie einer anderen?"""
    lines = shape.heard
    return [any(likeness(line, other) >= SAME_LINE for place, other in enumerate(lines) if place != number)
            for number, line in enumerate(lines)]


def motifs_in_pairs(shape):
    """Je Folge von drei Schritten in den gesungenen Zeilen: Kommt sie noch einmal vor?"""
    motifs = [steps[start:start + 3] for steps in map(differences, shape.heard) for start in range(len(steps) - 2)]
    count = collections.Counter(motifs)
    return [count[motif] > 1 for motif in motifs]


def closes_on(shape, degrees):
    """Anteil der inneren Zeilen, die auf einer der Stufen schließen."""
    return share(end % 12 in degrees for end in shape.ends[:-1])


def falling_accents(shape):
    """Je mehrsilbigem Wort, dessen betonte Silbe auf dem schweren Schlag vor einer unbetonten auf dem leichten steht,
    beide verschieden hoch und vor dem Schlusston: Liegt die betonte höher?"""
    return [a[3] > b[3] for line in shape.sung for a, b in itertools.pairwise(line)
            if a[1] is b[1] and a[0] and not b[0] and (a[2], b[2]) == ('schwer', 'leicht') and a[3] != b[3]
            and not b[5]]


def stressed_peak(shape):
    """Anteil der Zeilen, deren höchster Ton vor dem Schlusston auf einer betonten Silbe steht; steht er auf
    mehreren Silben, zählt jede ihren Teil."""
    out = []
    for line in shape.sung:
        inner = [syllable for syllable in line if not syllable[5]]
        top = [syllable[0] for syllable in inner if syllable[4] == max(s[4] for s in inner)]
        out += [sum(top) / len(top)] if top else []
    return share(out)


# ====== DIE KENNWERTE ======

CHOSEN = {
    'Umfang in Halbtönen': lambda m: max(m.pitches) - min(m.pitches),
    'Umfang einer Zeile': lambda m: mean(max(line) - min(line) for line in m.lines),
    'Terzen': lambda m: share(3 <= abs(step) <= 4 for step in m.steps),
    'Sprünge ab einer Quarte': lambda m: share(abs(step) >= 5 for step in m.steps),
    'Sprünge ab einer Quarte an Achteln': lambda m: share(abs(step) >= 5 for step in m.quick_steps),
    'Tritonus, Septime, über die Oktave': lambda m: share(
        abs(step) in (6, 10, 11) or abs(step) > 12 for step in m.steps),
    'Zeilen mit vier Tönen in Tonleiterschritten': lambda m: share(
        runs_stepwise(row) for row in m.line_steps if len(row) > 2),
    'Zeilen mit einem Lauf über einen Tritonus': lambda m: share(crosses_tritone(row) for row in m.line_steps),
    'Terz oder Sprung in den Schlusston': lambda m: share(abs(row[-1]) >= 3 for row in m.line_steps if row),
    'seltener Schritt in den Schlusston': lambda m: None if m.usage is None else share(
        m.usage.rare(*step) for step in closing_steps(m.tune)),
    'seltene Tonwiederholung': lambda m: None if m.usage is None else share(
        again and m.usage.rare(contexts, again) for contexts, again in repetitions(m.tune)),
    'seltene Schrittfolge': lambda m: None if m.usage is None else share(
        m.usage.rare(*step, RARE_PAIR) for step in m.pairs[0]),
    'seltene Rückkehr zum vorletzten Ton': lambda m: None if m.usage is None else share(
        back and m.usage.rare(contexts, back, RARE_PAIR) for contexts, back in m.pairs[1]),
    'Töne außerhalb der Leiter': lambda m: share(pitch % 12 not in m.scale for pitch in m.pitches),
    'fremder Ton ohne Halbtonschritt danach': lambda m: share(m.unresolved),
    'große Sexte in Moll fällt um einen Ganzton': lambda m: None if raised_sixth(m.tune.mode) is None else share(
        move == (raised_sixth(m.tune.mode), -2) for move in m.moves),
    'chromatischer Halbton': lambda m: share(m.chromatic),
    'Zeilen ab sieben Tönen mit höchstens drei Höhen': lambda m: share(
        len(set(line)) <= 3 for line in m.lines if len(line) >= 7),
    'höchster Ton nur in einer Zeile': lambda m: 100 * (m.peaks.count(max(m.peaks)) == 1),
    'höchster Ton schon in der ersten Zeile': lambda m: 100 * (m.peaks[0] == max(m.peaks)),
    'tiefster Ton in der letzten Zeile': lambda m: 100 * (m.lows[-1] == min(m.lows)),
    'Gipfel oder Tiefpunkt wie in der Zeile davor': lambda m: share(same_edges(m)),
    'Motiv aus vier Tönen kehrt wieder': lambda m: share(m.motifs.count(motif) > 1 for motif in m.motifs),
}

CONTROL = {
    'Tonwiederholungen': lambda m: share(step == 0 for step in m.steps),
    'Sekundschritte': lambda m: share(1 <= abs(step) <= 2 for step in m.steps),
    'nach einem Sprung in Gegenrichtung': lambda m: share(turn for step, turn in m.turns if abs(step) >= 5),
    'Richtungswechsel': lambda m: share(turn for _, turn in m.turns),
    'Tonwiederholung in den Schlusston': lambda m: share(row[-1] == 0 for row in m.line_steps if row),
    'Terz oder Sprung zwischen zwei Zeilen': lambda m: share(
        abs(after[0] - before[-1]) >= 3 for before, after in itertools.pairwise(m.lines)),
    'Anfang auf Grundton, Terz oder Quinte': lambda m: 100 * (m.pitches[0] % 12 in (0, 3, 4, 7)),
    'Zeile gleicht einer früheren': lambda m: share(m.recurring),
    'Melodien mit einer solchen Zeile': lambda m: 100 * any(m.recurring),
    'Halbtöne zwischen den Mitten der Zeilen': lambda m: mean(
        abs(b - a) for a, b in itertools.pairwise(map(mean, m.lines))),
    'Umfang der letzten Zeile gegen die mittlere': lambda m: m.peaks[-1] - m.lows[-1] - mean(
        high - low for high, low in zip(m.peaks, m.lows)),
    'bekannte Wendungen aus acht Intervallen': lambda m: None if m.known is None else share(
        gram in m.known for gram in interval_grams(m.pitches)),
}

# Die Grenzen stammen von vier gehörten Melodien, an denen etwas gestört hat, und sind an ihnen nicht belegt. Bei den
# Chorälen hat das erste 3 % der Melodien, das zweite eine von 201, das dritte 3,5 %.
EXTREMES = {
    'fünf gleiche Töne in einer Zeile': lambda m: 100 * any(
        longest(row, lambda step: step == 0) >= 4 for row in m.line_steps),
    'Lauf aufwärts über sieben Sekunden': lambda m: 100 * any(
        longest(row, lambda step: 1 <= step <= 2) >= 7 for row in m.line_steps),
    f'Zeile ab {WIDE_LINE} Halbtönen': lambda m: 100 * any(
        high - low >= WIDE_LINE for high, low in zip(m.peaks, m.lows)),
}

KINDS = {
    'Bits je Ton': lambda m: m.bits,
    'gesungene Zeile mit einer gleichen': lambda m: share(lines_in_pairs(m)),
    'gesungenes Motiv kehrt wieder': lambda m: share(motifs_in_pairs(m)),
    'mittlere Schrittgröße': lambda m: mean(map(abs, m.steps)),
    'Halbtöne unter den Sekunden': lambda m: share(abs(step) == 1 for step in m.steps if 1 <= abs(step) <= 2),
}

# Kennwerte der Auswahl, die in 42 % der Choräle null sind. Dass gute Melodien frei davon sind, bestätigen weder das
# Gesangbuch noch die Zahl der Sätze Bachs: Sie wegzulassen ist eine Entscheidung nach dem Ohr
# (config.MELODY_DROP_RARITIES).
RARITIES = ('seltene Schrittfolge', 'seltene Tonwiederholung', 'seltener Schritt in den Schlusston',
            'seltene Rückkehr zum vorletzten Ton', 'Zeilen mit einem Lauf über einen Tritonus',
            'Tritonus, Septime, über die Oktave', 'chromatischer Halbton', 'fremder Ton ohne Halbtonschritt danach')

PLAN = {
    'Zeilen': lambda m: len(m.lines),
    'Töne je Zeile': lambda m: mean(map(len, m.lines)),
    'Schläge je Zeile': lambda m: sum(slot.length for slot in m.tune.slots) / 4 / len(m.lines),
    'Töne zwischen den Schlägen': lambda m: share(slot.beat == OFF_BEAT for slot in m.tune.slots),
    'Halbe und länger': lambda m: share(slot.length >= 8 for slot in m.tune.slots),
    'Zeilen ohne Ton zwischen den Schlägen': lambda m: share(
        all(pos % 4 == 0 for pos, _ in row) for row in m.rhythms),
    'Rhythmus gleicht einer früheren Zeile': lambda m: share(
        row in m.rhythms[:number] for number, row in enumerate(m.rhythms) if number),
    'innere Zeilen auf dem Grundton': lambda m: closes_on(m, (0,)),
    'innere Zeilen auf der Sekunde': lambda m: closes_on(m, (1, 2)),
    'innere Zeilen auf der Terz': lambda m: closes_on(m, (3, 4)),
    'innere Zeilen auf der Quinte': lambda m: closes_on(m, (7,)),
    'letzte Zeile auf dem Grundton': lambda m: 100 * (m.ends[-1] % 12 == 0),
    'Schlusston wie in der Zeile davor': lambda m: share(a == b for a, b in itertools.pairwise(m.ends)),
    'Halbtöne zwischen den Schlusstönen': lambda m: mean(abs(step) for step in differences(m.ends)),
    'tiefster Ton (MIDI)': lambda m: m.tune.tonic + min(m.pitches),
    'höchster Ton (MIDI)': lambda m: m.tune.tonic + max(m.pitches),
}

TEXT = {
    'fallender Wortakzent': lambda m: share(falling_accents(m)),
    'Gipfel der Zeile auf betonter Silbe': stressed_peak,
    'Töne ohne eigene Silbe': lambda m: 100 * (1 - len(m.rows[0]) / len(m.pitches)) if m.rows else None,
}

GROUPS = {'Auswahl': CHOSEN, 'Kontrolle': CONTROL, 'Extreme': EXTREMES, 'Typen': KINDS, 'Bauplan': PLAN, 'Text': TEXT}


def features(tune, known=None, groups=tuple(GROUPS), rows=(), usage=None, bits=None):
    """{Kennwert: Zahl oder None}. known: die Wendungen (interval_grams), die als bekannt gelten; rows: die
    gelesenen Textzeilen (syllables.read_row); usage: was in den Chorälen selten ist (chorale_usage); bits: wie
    überraschend die Melodie für das Tonhöhenmodell ist, im Mittel je gefragtem Ton (PitchModel.bits)."""
    shape = Shape(tune, known, rows, usage, bits)
    return {name: count(shape) for group in groups for name, count in GROUPS[group].items()}


# ====== VERGLEICH MIT DEN CHORÄLEN ======

def known_grams(tunes):
    return set().union(*(interval_grams(tune.pitches) for tune in tunes))


class Usage:
    """Was gewichtete Melodien selten tun, nach ihren Schritten in die Schlusstöne, ihren Tonwiederholungen und ihren
    Schrittfolgen."""

    def __init__(self, tunes, weights):
        self.counts, self.known = collections.Counter(), {}
        for tune, weight in zip(tunes, weights):
            for contexts, event in itertools.chain(closing_steps(tune), repetitions(tune), *step_pairs(tune)):
                for context in contexts:
                    self.counts[context, event] += weight
                    self.counts[context, None] += weight

    def without(self, other):
        """Dieselbe Zählung ohne die Melodien von `other`."""
        out = Usage((), ())
        out.counts = self.counts.copy()
        out.counts.subtract(other.counts)
        return out

    def rare(self, contexts, event, limit=RARE):
        """Tun sie `event` im feinsten der Kontexte (von grob nach fein) in weniger als limit Prozent der Fälle?"""
        found = self.known.get((contexts, event))
        if found is None:
            found = self.counts[contexts[0], event] / self.counts[contexts[0], None]
            for context in contexts[1:]:
                found = (self.counts[context, event] + RARE_PRIOR * found) / (self.counts[context, None] + RARE_PRIOR)
            self.known[contexts, event] = found
        return 100 * found < limit


@functools.lru_cache(None)
def chorale_usage(without=frozenset(), own_keys=False):
    """Usage der Choräle ohne die Familien in `without`. own_keys: in den Tonarten ihrer Melodien (melody_keys.py)."""
    chorales = corpus(own_keys)
    if not without:
        return Usage(chorales.tunes, chorales.weights)
    own = members(chorales.families[family] for family in without)
    return chorale_usage(own_keys=own_keys).without(Usage([chorales.tunes[number] for number in own],
                                                          [chorales.weights[number] for number in own]))


@functools.lru_cache(2)
def chorale_features(own_keys=False):
    """Kennwerte der vorhandenen Melodien, je Familie der ersten."""
    chorales, index = corpus(own_keys), load_chorale_index()
    grams = [interval_grams(tune.pitches) for tune in chorales.tunes]
    rows = []
    for number, family in enumerate(chorales.families):
        known = set().union(*(grams[other] for other in range(len(grams)) if other not in family))
        text = index['chorales'][family[0]].get('text', ()) if index else ()
        rows.append(features(chorales.tunes[family[0]], known, rows=[read_row(row) for row in text[:1]],
                             usage=chorale_usage(frozenset([number]), own_keys)))
    return rows


def summary(rows, name):
    """(Mittel, Standardfehler, Quantile) eines Kennwerts über die Melodien, bei denen es ihn gibt."""
    values = sorted(row[name] for row in rows if row[name] is not None)
    if not values:
        return None
    error = statistics.stdev(values) / math.sqrt(len(values)) if len(values) > 1 else math.nan
    return statistics.mean(values), error, [values[min(len(values) - 1, int(q * len(values)))] for q in QUANTILES]


def distance(rows, reference, name):
    """Abstand der Mittel in Standardfehlern der vorhandenen Melodien; None, wo er nicht zu bilden ist."""
    ours, theirs = summary(rows, name), summary(reference, name)
    if ours is None or theirs is None:
        return None
    gap = ours[0] - theirs[0]
    return gap / theirs[1] if theirs[1] else math.copysign(math.inf, gap) if gap else 0.0


def comparison(rows, reference=None):
    """Der Vergleich als Text: je Gruppe eine Tabelle."""
    reference = chorale_features() if reference is None else reference
    out = [f"{len(rows)} Melodien neben {len(reference)} vorhandenen (je Familie eine); Anteile in Prozent",
           f"{'':49}{'Choräle':>8}{'± s.e.':>7}{'5 %':>7}{'50 %':>7}{'95 %':>7}   "
           f"{'diese':>7}{'± s.e.':>7}{'5 %':>7}{'50 %':>7}{'95 %':>7}   Abstand"]
    for group, names in GROUPS.items():
        if all(summary(rows, name) is None for name in names):
            continue
        out.append(f"{group}:")
        for name in names:
            cells = []
            for found in (summary(reference, name), summary(rows, name)):
                cells.append(f"{'':>35}" if found is None else
                             f"{found[0]:7.2f}{found[1]:7.2f}" + ''.join(f"{value:7.1f}" for value in found[2]))
            gap = distance(rows, reference, name)
            mark = '' if gap is None else f"{gap:+8.1f}" + (' !' if abs(gap) > SIGNIFICANT else '')
            out.append(f"  {name:48}{cells[0]}   {cells[1]}  {mark}".rstrip())
    return '\n'.join(out)


def main(argv=None):
    from melody_input import MelodyError, melody_source, read_melody
    parser = argparse.ArgumentParser(description="Kennwerte von Melodien neben denen der vorhandenen Choräle")
    parser.add_argument('files', nargs='+', metavar='DATEI', help="Melodien im Token-Format oder als MusicXML")
    args = parser.parse_args(argv)
    known, rows = known_grams(corpus().tunes), []
    for path in args.files:
        try:
            melody = read_melody(path)
            if melody.key is None:
                raise MelodyError("Die Tonart fehlt; ohne Grundton gibt es keine Kennwerte.")
        except MelodyError as error:
            sys.exit(f"{path}: {error}")
        rows.append(features(read_tune(melody_source(melody), melody.repeats), known,
                             rows=[read_row(row) for row in melody.text], usage=chorale_usage()))
    print(comparison(rows))


if __name__ == '__main__':
    main()
