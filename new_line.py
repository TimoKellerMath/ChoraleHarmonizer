"""Eine Zeile einer Melodie neu erfinden. Alles andere bleibt, Ton für Ton.

So entsteht eine neue Zeile (renewals):

  1. PLANS Baupläne, auf denen alles außerhalb der Zeile feststeht (melody_plan.Plan.standing). Ausgelost werden ihr
     Schlusston, aus derselben Tabelle wie sonst und mit Rücksicht auf die Schlüsse davor und danach, und ihr Rhythmus:
     der einer Choralzeile, die ebenso lang ist, an derselben Stelle im Takt beginnt und so viele Töne hat. In der ersten
     Zeile kommt der Anfangston dazu. Mit einem Text oder auf Wunsch bleibt der Rhythmus.
  2. Kandidaten darauf wie bei einer ganzen Melodie (melody_selection.pooled). Die Zeile muss auch zu dem passen, was
     nach ihr steht: Jeder Kandidat wiegt so viel, wie das Tonhöhenmodell den Tönen danach gibt, wenn es ihn gelesen hat.
  3. Auswahl und Probe (melody_check.py) wie immer. Was in den übrigen Zeilen auffällt, zählt nicht.

Eine neue Zeile gleicht weder der alten noch einer, die schon vorgeschlagen ist: Weniger als drei Viertel der Töne haben
sie gemeinsam (ALIKE). Kehrt die alte anderswo in der Melodie wieder, bleibt sie dort stehen; in einem wiederholten Teil
gilt die neue für beide Durchgänge.
"""

import dataclasses
import functools
import itertools

import numpy as np

import config as C
from harmony import triad
from line_wishes import Limits, LineWish
from melody_check import (Excuses, check_given, chorale_knowledge, chorale_name, demanded_extremes, objection, relatives,
                          remark, without_modal_tone)
from melody_features import likeness
from melody_input import MelodyError, melody_source, midi_to_token
from melody_model import Dice, load_model, pitch_range
from melody_notes import Tune, corpus, line_bounds, read_tune
from melody_plan import (UNHEARD, Unmet, line_shape, make_plan, no_close, plan_book, rhythm, tune_form, tune_melody)
from melody_selection import pooled, type_selection
from melody_types import rules
from sung_text import WrittenText

PLANS = 4           # Baupläne je Ziehung, mit verschiedenen Schlusstönen und Rhythmen
ALIKE = 0.75        # ab so viel Gemeinsamem (melody_features.likeness) ist eine Zeile keine neue
REJECTED = 6        # So viele Kandidaten einer Ziehung verwirft die Probe, dann wird neu gezogen,
MISSES = 3          # und so viele Ziehungen hintereinander dürfen nichts Neues bringen


@dataclasses.dataclass(frozen=True)
class Task:
    """Welche Zeile einer Melodie neu werden soll."""
    melody: object          # melody_input.Melody
    line: int               # ihre Nummer ab 0
    kind: str = C.MELODY_TYPE   # melody_types.TYPES
    keep_rhythm: bool = False
    limits: Limits = Limits()   # Wünsche an diese Zeile (line_wishes.py); auch der Umfang gilt nur für sie

    @functools.cached_property
    def tune(self):
        return read_tune(melody_source(self.melody), self.melody.repeats)

    @functools.cached_property
    def notes(self):
        """Die Nummern ihrer Töne."""
        first, last = line_bounds(self.tune.slots)[self.line]
        return range(first, last + 1)

    @functools.cached_property
    def form(self):
        """Die Form der Melodie, in der diese Zeile keiner anderen gleicht."""
        pitches = [1000 + note if note in self.notes else pitch for note, pitch in enumerate(self.tune.pitches)]
        return tune_form(dataclasses.replace(self.tune, pitches=tuple(pitches)))

    @functools.cached_property
    def sung(self):
        """Je Ton, ob er eine Silbe trägt, in Zeilen ohne Text jeder; None, wenn kein Text dasteht."""
        rows = [row.split() for row in self.melody.text]
        marks = [any(note < len(row) and row[note] != '_' for row in rows) for note in range(len(self.tune.pitches))]
        spans = [range(first, last + 1) for first, last in line_bounds(self.tune.slots)]
        return tuple(marks[note] or not any(marks[other] for other in span) for span in spans for note in span) \
            if any(marks) else None

    @functools.cached_property
    def demand(self):
        return self.limits.demand(dict(self.limits.lines).get(self.line + 1, LineWish()))

    def check(self):
        """MelodyError, wenn es diese Zeile nicht gibt oder das Modell die Melodie nicht mitlesen kann."""
        if self.melody.key is None:
            raise MelodyError("Es fehlt die Tonart: --key, etwa G:minor.")
        count = len(self.tune.lines)
        if not 0 <= self.line < count:
            raise MelodyError(f"Zeile {self.line + 1} gibt es nicht: Die Melodie hat {count} Zeile{'n' * (count != 1)}, "
                              f"und jede endet mit einer Fermate.")
        other = next((line for line, _ in self.limits.lines if line != self.line + 1), None)
        if other:
            raise MelodyError(f"Zeile {other} bleibt, wie sie ist; wünschen lässt sich etwas nur für Zeile "
                              f"{self.line + 1}.")
        check_given(self.melody, self.tune, "Die Melodie")
        heights = pitch_range(corpus())
        if min(self.tune.pitches) < heights[0] or max(self.tune.pitches) > heights[-1]:
            raise MelodyError(f"Die Melodie entfernt sich weiter von {midi_to_token(self.tune.tonic)}, dem Grundton, als "
                              f"jeder Choral. Stimmt die Tonart?")

    def excuses(self, knowledge):
        """Was die übrigen Zeilen mitbringen (melody_check.Excuses)."""
        tune, standing = self.tune, [note not in self.notes for note in range(len(self.tune.pitches))]
        steps = [(note, note + 1) for note in range(len(standing) - 1)] + [(last, first) for first, last in tune.repeats]
        melody = tune_melody(tune)
        return Excuses(tuple(line for line in range(len(tune.lines)) if line != self.line),
                       demanded_extremes(self.limits),
                       frozenset(tune.pitches[b] - tune.pitches[a] for a, b in steps if standing[a] and standing[b]),
                       frozenset(relatives(melody)), without_modal_tone(tune), remark(melody, knowledge))


@dataclasses.dataclass(frozen=True)
class NewLine:
    """Eine Melodie mit einer neuen Zeile."""
    task: Task
    tune: Tune
    rhythm_of: int          # der Choral, aus dem ihr Rhythmus stammt; None: Er ist geblieben
    rejected: tuple         # was seit der vorigen verworfen wurde

    def melody(self):
        """Die ganze Melodie; geändert sind nur die Schritte der Zeile."""
        slots, notes = self.task.tune.slots, self.task.notes
        begin = sum(slot.length for slot in slots[:notes[0]])
        end = begin + sum(slot.length for slot in slots[notes[0]:notes[-1] + 1])
        steps = self.task.melody.steps
        return dataclasses.replace(self.task.melody, notes=[],
                                   steps=steps[:begin] + tune_melody(self.tune).steps[begin:end] + steps[end:])

    def report(self):
        """Was neu ist, in Zeilen."""
        line, tonic, models = self.task.line, self.tune.tonic, tune_form(self.task.tune).melodies
        ends = [midi_to_token(tonic + tune.lines[line][-1]) for tune in (self.task.tune, self.tune)]
        same = [str(number + 1) for number, model in enumerate(models) if model == models[line] and number != line]
        return [f"Zeile {line + 1} ist neu, alles andere ist geblieben",
                *([f"die alte glich Zeile {' und '.join(same)}; dort steht sie weiter"] if same else []),
                f"sie schließt auf {ends[1]}" + (f" statt auf {ends[0]}" if ends[0] != ends[1] else " wie vorher"),
                "Rhythmus wie vorher" if self.rhythm_of is None else
                f"Rhythmus nach {chorale_name(self.rhythm_of)}",
                *(f"verworfen: {reason}" for reason in self.rejected)]


def closing_shares(book, task, balanced):
    """(Höhen, Gewichte): worauf die Zeile schließen kann, mit Rücksicht auf die Schlüsse davor und danach, auf die
    Wünsche und auf den Klang, der für ihren Schluss gewählt ist. Unmet, wenn nichts passt."""
    tune, form, line, places = task.tune, task.form, task.line, task.form.places()
    ends, mode, tonic = [row[-1] for row in tune.lines], tune.mode, tune.tonic
    heights, p = book.closing_shares(places[line], mode, tonic, ends[line - 1] if line else None, balanced)
    if task.demand.end is not None and places[line] != 'letzte':
        p = np.maximum(p, UNHEARD)
    p = p * task.demand.closing(heights + tonic)
    for _, *chord in (close for close in task.melody.closes if close[0] == line):
        p = p * np.isin((heights + tonic) % 12, list(triad(*chord)))
    after = line + 1
    if after < len(ends) and form.melodies[after] == after and places[after] != 'letzte':
        low = int(book.ends.heights[0])
        p = p * [max(book.end_shares(mode, places[after], tonic, int(height), balanced)[ends[after] - low], UNHEARD)
                 for height in heights]
    if not p.sum() > 0:
        raise Unmet(no_close(line, task.demand, places[line], heights + tonic))
    return heights, p


def rhythms(book, task):
    """[(Choral oder None, Rhythmus)]: was als Rhythmus der Zeile in Frage kommt."""
    own = rhythm([task.tune.slots[note] for note in task.notes])
    found = [] if task.keep_rhythm or task.sung else book.lines.get((task.tune.meter, *line_shape(own)), [])
    return found or [(None, own)]


def line_plans(book, task, dice, balanced):
    """[(Plan, Herkunft des Rhythmus)]: PLANS Baupläne, auf denen nur diese Zeile offen ist."""
    tune, line, bounds = task.tune, task.line, line_bounds(task.tune.slots)
    heights, closing = closing_shares(book, task, balanced)
    options, out = rhythms(book, task), []
    weights = [1.0 if number is None else book.chorales.weights[number] for number, _ in options]
    rows, ends = [rhythm(tune.slots[first:last + 1]) for first, last in bounds], [row[-1] for row in tune.lines]
    standing = {note: pitch for note, pitch in enumerate(tune.pitches) if note not in task.notes}
    demands = [task.demand if number == line else Limits().demand() for number in range(len(rows))]
    for _ in range(PLANS):
        origin, rows[line] = dice.choice(options, weights)
        ends[line], start = int(heights[dice.pick(closing / closing.sum())]), tune.pitches[0]
        if not line:
            p = book.start_shares(tune.mode, tune.tonic) * task.demand.inside(book.starts.heights + tune.tonic)
            if not p.sum() > 0:
                raise Unmet("Zeile 1 kann in diesen Grenzen nicht beginnen.")
            start = int(book.starts.heights[dice.pick(p / p.sum())])
        out.append((make_plan(rows, ends, start, range(len(rows)), tune.mode, tune.meter, tune.tonic, task.form.repeats,
                              (None,) * (len(rows) + 1), task.sung, standing=standing,
                              demands=demands if task.limits else ()), origin))
    return out


def renewals(task, seed=0, knowledge=None, directory=None):
    """Nacheinander Fassungen der Melodie mit einer neuen Zeile (NewLine); MelodyError, wenn das Modell keine andere mehr
    findet. Dieselbe Melodie, derselbe Seed: dieselbe Folge. knowledge, directory: wie bei compose.invent."""
    task.check()
    wanted, tune, notes = rules(task.kind), task.tune, task.notes
    (model, info), book = load_model(directory, wanted.own_keys, wanted.modal_tones), plan_book(wanted.own_keys)
    selection, knowledge = type_selection(task.kind, info, directory), knowledge or chorale_knowledge()
    excused, balanced = task.excuses(knowledge), wanted.balanced_ends
    text = WrittenText(task.melody.text, len(tune.pitches), notes) if task.sung and wanted.end_syllables else None
    if excused.modal:       # Der Ton des Modus fehlte schon
        wanted = dataclasses.replace(wanted, modal_tones=False)
    dice, known, rejected, misses = Dice(seed, task.line, *(tune.tonic + pitch for pitch in tune.pitches)), \
        [tune.lines[task.line]], [], 0
    while misses < MISSES:
        misses += 1
        plans, origins = zip(*line_plans(book, task, dice, balanced))
        try:
            melodies, _, p = pooled(model, selection, plans, dice, wanted, [text] * len(plans))
        except Unmet as error:
            rejected.append(str(error).rstrip('.'))
            continue
        rows, refused = [pitches[notes[0]:notes[-1] + 1] for _, pitches in melodies], 0
        p = np.where([alike(row, known) for row in rows], 0.0, p)
        while p.sum() > 0 and refused < REJECTED:
            pick = dice.pick(p / p.sum())
            number, pitches = melodies[pick]
            found = plans[number].tune(pitches)
            reason = objection(found, knowledge, wanted, excused)
            if reason:
                rejected.append(reason)
                refused, p = refused + 1, np.where([melody == melodies[pick] for melody in melodies], 0.0, p)
                continue
            yield NewLine(task, found, origins[number], tuple(rejected))
            known.append(rows[pick])
            rejected, misses, p = [], 0, np.where([alike(row, known[-1:]) for row in rows], 0.0, p)
    raise MelodyError(f"Zu Zeile {task.line + 1} findet sich keine {'weitere ' if len(known) > 1 else ''}neue Fassung."
                      + (f" Zuletzt verworfen: {rejected[-1]}." if rejected else ''))


def alike(row, known):
    """Gleicht eine Zeile einer von diesen zu sehr, um neu zu sein?"""
    return any(likeness(row, other) >= ALIKE for other in known)


def new_lines(task, seed=0, number=1, count=1, knowledge=None, directory=None):
    """`count` neue Fassungen ab der so vielten, nacheinander wie renewals."""
    return itertools.islice(renewals(task, seed, knowledge, directory), number - 1, number - 1 + count)
