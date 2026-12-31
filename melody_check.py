"""Die Probe: was an einer erfundenen Melodie auszusetzen ist, und ob das Modell an einer gegebenen weiterschreiben kann.

Verworfen wird, was mit einem Choral verwandt ist, was einen Sprung macht, den kein Choral macht (etwa über die Oktave),
was ein Extrem hat, wo der Typ es meidet, und was melody_input nicht ohne Einwand annimmt (objection). Stand ein Teil der
Melodie schon vorher fest, zählt nur, was die neuen Zeilen verschulden (Excuses).
"""

import dataclasses
import functools
import itertools

from data_prep import load_chorale_index, load_raw_dataset, related_chorales
from melody_features import EXTREMES, WIDE_LINE, Shape
from melody_input import MelodyError, check_for_model, melody_source, midi_to_token, model_knowledge
from melody_model import MODAL_TONES
from melody_notes import bar_length, foreign_steps, line_bounds, some_lines
from melody_plan import HIGHEST, LONGEST_LINE, LOWEST, check_meter, meter_name, plan_book, tune_melody
from melody_types import Rules


@functools.lru_cache(1)
def chorale_knowledge():
    return model_knowledge()


def chorale_name(number):
    """'BWV 253 „Ach bleib bei uns, Herr Jesu Christ“', soweit das Verzeichnis den Choral kennt."""
    index = load_chorale_index()
    if index is None:
        return f"Choral {number + 1}"
    entry = index['chorales'][number]
    return f"BWV {entry['bwv']} „{entry['title']}“"


# ====== EINE ERFUNDENE MELODIE ======

@dataclasses.dataclass(frozen=True)
class Excuses:
    """Was einer Melodie nicht vorzuwerfen ist, weil es schon feststand oder verlangt ist."""
    lines: tuple = ()       # Nummern der Zeilen, die feststanden
    extremes: tuple = ()    # verlangte Extreme
    steps: frozenset = frozenset()      # Schritte zwischen Tönen, die feststanden
    related: frozenset = frozenset()    # Choräle, mit denen sie schon vorher verwandt war
    modal: bool = False     # Fehlte ihr der Ton ihres Modus schon vorher?
    remark: str = None      # und das hatte melody_input schon vorher einzuwenden


def demanded_extremes(limits):
    """Welche Extreme Wünsche an einzelne Zeilen (line_wishes.Limits) schon verlangen."""
    return tuple(name for name in EXTREMES if str(WIDE_LINE) in name) if limits.widest >= WIDE_LINE else ()


def extremes(tune):
    """Welche Extreme (melody_features.EXTREMES) die Melodie hat."""
    shape = Shape(tune)
    return [name for name, count in EXTREMES.items() if count(shape)]


def without_modal_tone(tune):
    """Fehlt einer dorischen oder mixolydischen Melodie der Ton, der sie von Moll und Dur unterscheidet?"""
    return tune.mode in MODAL_TONES and all(pitch % 12 != MODAL_TONES[tune.mode] for pitch in tune.pitches)


def foreign_leap(tune, known=()):
    """Der größte Sprung, den kein Choral macht, in Worten; None, wenn es keinen gibt. known: Schritte, die nicht
    zählen."""
    foreign = [step for step in foreign_steps(tune) if step not in known]
    return (f"ein Sprung um {abs(foreign[-1])} Halbtöne {'aufwärts' if foreign[-1] > 0 else 'abwärts'}, "
            f"den kein Choral macht") if foreign else None


def relatives(melody):
    """Die Choräle, mit denen eine Melodie (melody_input.Melody) verwandt ist."""
    return related_chorales(melody_source(melody), load_raw_dataset(), repeats=melody.repeats)


def remark(melody, knowledge):
    """Was melody_input beim Einlesen zu ihr sagen würde; None, wenn nichts."""
    try:
        check_for_model(melody, knowledge['known'], knowledge['range'])
    except MelodyError as error:
        return str(error)
    return melody.notes[0] if melody.notes else None


def objection(tune, knowledge, wanted=Rules(), excused=Excuses()):
    """Warum die Melodie nicht ausgegeben wird; None, wenn nichts dagegen spricht. knowledge: was das setzende Modell
    kennt (melody_input.model_knowledge); wanted: was für ihren Typ gilt."""
    new = [line for line in range(len(tune.lines)) if line not in excused.lines]
    if wanted.extremes:
        extreme = next((name for name in extremes(some_lines(tune, new)) if name not in excused.extremes), None)
        if extreme:
            return extreme
    if wanted.modal_tones and not excused.modal and without_modal_tone(tune):
        return {'dorian': "ohne die große Sexte, die dorisch von Moll unterscheidet",
                'mixolydian': "ohne die kleine Septime, die mixolydisch von Dur unterscheidet"}[tune.mode]
    foreign = foreign_leap(tune, excused.steps)
    if foreign:
        return foreign
    melody = tune_melody(tune)
    related = next((number for number in relatives(melody) if number not in excused.related), None)
    if related is not None:
        return f"verwandt mit {chorale_name(related)}"
    said = remark(melody, knowledge)
    return said if said != excused.remark else None


# ====== EINE GEGEBENE MELODIE ======

def check_given(melody, tune, name):
    """MelodyError, wenn das Modell eine gegebene Melodie nicht mitlesen kann. melody: melody_input.Melody; tune: sie
    oder ihre ersten Zeilen als Tune; name: 'Der Anfang' oder 'Die Melodie', für die Meldung."""
    bar, count, low, high = bar_length(tune.meter), len(tune.pitches), min(tune.pitches), max(tune.pitches)
    check_meter(plan_book(), tune.meter)
    for line, (first, last) in enumerate(line_bounds(tune.slots), 1):
        beats = sum(slot.length for slot in tune.slots[first:last + 1]) / 4
        if beats > LONGEST_LINE / 4:
            raise MelodyError(f"Zeile {line} ist {beats:g} Schläge lang; Choralzeilen haben höchstens "
                              f"{LONGEST_LINE // 4}. Jede Zeile endet mit einer Fermate.")
    if 'R' in melody.steps[:melody.onsets()[count - 1]]:
        raise MelodyError(f"{name} enthält eine Pause; erfundene Melodien haben keine. Verlängere den Ton davor.")
    uneven = next((number for number, (a, b) in enumerate(itertools.pairwise(tune.slots), 1)
                   if (a.pos + a.length) % bar != b.pos), None)
    if uneven:
        raise MelodyError(f"Nach dem {uneven}. Ton steht ein Taktstrich, ehe der {meter_name(tune.meter)}-Takt voll "
                          f"ist, oder es fehlt einer.")
    if tune.tonic + low < LOWEST or tune.tonic + high > HIGHEST:
        raise MelodyError(f"{name} reicht von {midi_to_token(tune.tonic + low)} bis {midi_to_token(tune.tonic + high)}; "
                          f"erfundene Melodien liegen zwischen {midi_to_token(LOWEST)} und {midi_to_token(HIGHEST)}.")
