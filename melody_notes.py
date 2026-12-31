"""Choralmelodien als Töne: die gemeinsame Grundlage der Module, die Melodien messen und erfinden.

Eine Melodie (Tune) besteht aus ihrem Gerüst und den Tonhöhen. Das Gerüst ist alles, was vor
den Höhen feststeht: je Ton ein Platz (Slot) mit Zeile, Stelle im Takt und Dauer, dazu die
Höhe des Schlusstons seiner Zeile. So bekommt das Modell (melody_model.py) einen Choral und
einen erfundenen Bauplan (melody_plan.py) in derselben Form zu sehen.

Festlegungen:

  Ton        jeder Einsatz des Soprans in der Originaltonart; Pausen zählen nicht.
  Höhe       Halbtöne über dem Grundton, der unter dem Schlusston der Melodie liegt: 0 ist
             dieser Grundton, 7 die Quinte darüber, -5 die Quarte darunter. Den Grundton nennt das
             Verzeichnis der Choräle, das ihn an Bachs Satz misst, oder die Melodie (melody_keys.py).
  Zeile      reicht bis zum Ton unter der Fermate, dieser eingeschlossen.
  Familie    die Fassungen einer Melodie (data_prep.melody_families). Ein Choral wiegt
             1 / (Größe seiner Familie), damit eine oft gesetzte Melodie nicht mehrfach zählt.
  Teilung    fünf Teile nach Familien. Was an einer Familie gemessen wird, ist ohne sie
             gezählt und trainiert; aus den vier übrigen Teilen gehen TUNING_FAMILIES Familien
             in die Abstimmung (Epochen des Netzes, Exponenten der Mischung).

Dieses Modul lädt weder torch noch music21.
"""

import dataclasses
import functools
import itertools
import random

import config as C
from data_prep import ORIGINAL_KEY, load_raw_dataset, melody_families, melody_repeats
from harmony import parse_mode
from melody_keys import in_own_keys
from token_format import beat_weight, meter_of, metric_positions, source_steps, token_to_midi

FOLDS, TUNING_FAMILIES = 5, 16
OFF_BEAT = 'dazwischen'     # abseits der Viertelschläge; sonst 'schwer' oder 'leicht' (token_format.beat_weight)


@dataclasses.dataclass(frozen=True, slots=True)
class Slot:
    """Der Platz eines Tons im Gerüst."""
    line: int       # Nummer der Zeile ab 0
    index: int      # Nummer des Tons in der Zeile ab 0
    left: int       # Töne, die in der Zeile noch folgen (0: der Schlusston)
    end: int        # Höhe des Schlusstons der Zeile
    last: bool      # letzte Zeile der Melodie?
    pos: int        # Sechzehntel im Takt
    beat: str       # 'schwer', 'leicht' oder 'dazwischen'
    length: int     # Dauer in Sechzehnteln
    before: int     # Dauer des Tons davor (0: keiner)
    after: int      # Dauer des Tons danach (0: keiner)


@dataclasses.dataclass(frozen=True)
class Tune:
    """Eine Melodie: Gerüst, Höhen und was über das Ganze zu sagen ist."""
    slots: tuple            # ein Slot je Ton
    pitches: tuple          # die Höhe je Ton
    mode: str               # Modus der Tonart (harmony.MODES)
    meter: tuple            # (Zähler, Nenner)
    tonic: int              # MIDI-Nummer der Höhe 0
    repeats: tuple = ()     # wiederholte Teile: (erster Ton, letzter Ton)

    @functools.cached_property
    def lines(self):
        """Je Zeile ihre Höhen."""
        return tuple(self.pitches[first:last + 1] for first, last in line_bounds(self.slots))

    @functools.cached_property
    def steps(self):
        """Alle Schritte von Ton zu Ton: in den Zeilen, zwischen ihnen und vom Ende eines wiederholten Teils zurück
        an seinen Anfang."""
        return tuple(b - a for a, b in itertools.pairwise(self.pitches)) + tuple(
            self.pitches[first] - self.pitches[last] for first, last in self.repeats)

    @property
    def upbeat(self):
        """Länge des Auftakts in Sechzehnteln (0: volltaktig)."""
        return -self.slots[0].pos % bar_length(self.meter)


def bar_length(meter):
    """Sechzehntel je Takt."""
    count, unit = meter
    return 16 * count // unit


def line_bounds(slots):
    """[(erster Ton, letzter Ton)] je Zeile."""
    ends = [number for number, slot in enumerate(slots) if not slot.left]
    return [(end - slots[end].index, end) for end in ends]


def make_slots(rows, meter):
    """Plätze aus Zeilen von (Stelle im Takt, Dauer, Höhe des Schlusstons der Zeile) je Ton."""
    flat = [(line, index, len(row) - 1 - index, *entry)
            for line, row in enumerate(rows) for index, entry in enumerate(row)]
    lengths = [0] + [length for *_, length, _ in flat] + [0]
    return tuple(Slot(line=line, index=index, left=left, end=end, last=line == len(rows) - 1, pos=pos,
                      beat=beat_weight(pos, meter) or OFF_BEAT, length=length, before=lengths[number],
                      after=lengths[number + 2])
                 for number, (line, index, left, pos, length, end) in enumerate(flat))


def some_lines(tune, lines):
    """Nur diese Zeilen einer Melodie (Nummern ab 0), ohne Wiederholungen."""
    rows = [[(slot.pos, slot.length, slot.end) for slot in tune.slots[first:last + 1]]
            for first, last in line_bounds(tune.slots)]
    return dataclasses.replace(tune, slots=make_slots([rows[line] for line in lines], tune.meter), repeats=(),
                               pitches=tuple(pitch for line in lines for pitch in tune.lines[line]))


def first_lines(tune, count):
    """Nur die ersten `count` Zeilen einer Melodie. Ein wiederholter Teil, der erst danach endet, ist dann keiner."""
    first = some_lines(tune, range(min(count, len(tune.lines))))
    return dataclasses.replace(first, repeats=tuple(span for span in tune.repeats if span[1] < len(first.slots)))


def read_tune(source, repeats=()):
    """Quelle im Format des Datensatzes (token_format.py) -> Tune."""
    positions, _, _ = metric_positions(source)
    sounds = []                                  # (MIDI-Nummer oder 'R', Stelle im Takt, Fermate?, Dauer)
    for step, token in enumerate(source_steps(source)):
        if token == '_':
            sounds[-1][3] += 1
        else:
            sounds.append([token_to_midi(token), positions[step], token.endswith('^'), 1])
    notes = [sound for sound in sounds if sound[0] != 'R']
    final, mode = parse_mode(source)
    tonic = notes[-1][0] - (notes[-1][0] - final) % 12
    rows = [[]]
    for midi, pos, fermata, length in notes:
        rows[-1].append((midi - tonic, pos, length))
        if fermata:
            rows.append([])
    rows = [row for row in rows if row]
    meter = meter_of(source)
    return Tune(slots=make_slots([[(pos, length, row[-1][0]) for _, pos, length in row] for row in rows], meter),
                pitches=tuple(pitch for row in rows for pitch, _, _ in row), mode=mode, meter=meter, tonic=tonic,
                repeats=tuple(map(tuple, repeats)))


# ====== DIE CHORÄLE ======

@dataclasses.dataclass(frozen=True)
class Corpus:
    """Die Choräle einer Datendatei in der Originaltonart."""
    sources: tuple
    tunes: tuple
    families: tuple         # Melodiefamilien als Tupel von Choral-Indizes
    weights: tuple          # je Choral 1 / (Größe seiner Familie)

    @functools.cached_property
    def steps(self):
        """Die Schritte (Tune.steps), die in den Melodien vorkommen."""
        return frozenset(step for tune in self.tunes for step in tune.steps)

    @functools.cached_property
    def family_of(self):
        return {chorale: number for number, family in enumerate(self.families) for chorale in family}


def corpus(own_keys=False):
    """Die Choräle der geltenden Datendatei (config.RAW_DATA_FILE), in den Tonarten des Verzeichnisses oder in denen
    ihrer Melodien (own_keys)."""
    return (_own_corpus if own_keys else _corpus)(C.RAW_DATA_FILE, C.MELODY_SIMILARITY, C.MELODY_ALIGNMENT)


def foreign_steps(tune):
    """Die Schritte der Melodie, die in keinem Choral vorkommen: der größte zuletzt, bei gleicher Größe aufwärts."""
    return sorted(set(tune.steps) - corpus().steps, key=lambda step: (abs(step), step))


@functools.lru_cache(2)
def _corpus(data_file, similarity, alignment):
    raw = load_raw_dataset()
    sources = tuple(raw[12 * number + ORIGINAL_KEY][0] for number in range(len(raw) // 12))
    families = tuple(map(tuple, melody_families(raw)))
    size = {chorale: len(family) for family in families for chorale in family}
    return Corpus(sources=sources, tunes=tuple(read_tune(source, melody_repeats(source)) for source in sources),
                  families=families, weights=tuple(1 / size[number] for number in range(len(sources))))


@functools.lru_cache(2)
def _own_corpus(*source):
    chorales = _corpus(*source)
    return dataclasses.replace(chorales, tunes=in_own_keys(chorales.tunes, chorales.families))


def folds(families):
    """Je Teilung (Testfamilien, Abstimmungsfamilien, Trainingsfamilien), jede Familie genau einmal im Test."""
    families = [list(family) for family in families]
    random.Random(0).shuffle(families)
    out = []
    for fold in range(FOLDS):
        rest = [family for number, family in enumerate(families) if number % FOLDS != fold]
        out.append((families[fold::FOLDS], rest[:TUNING_FAMILIES], rest[TUNING_FAMILIES:]))
    return out


def members(families):
    """Die Choräle einer Liste von Familien."""
    return [chorale for family in families for chorale in family]
