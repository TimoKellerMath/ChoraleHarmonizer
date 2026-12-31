"""Was ein Text auf seinem Gerüst von den Tonhöhen verlangt.

  Endsilben          Auf die unbetonte Silbe nach einer betonten im selben Wort („mei-nen“, „Lie-be“) springt die Melodie
                     nicht mit einer Terz oder mehr aufwärts. Das gilt für jede Strophe, die auf die Melodie gesungen
                     wird. Bei den Chorälen kommt es bei 2,8 % solcher Silben vor.
  Schlüsselwörter    aus einer Lesart (poem_readings.py): Ein solches Wort trägt den höchsten oder den längsten Ton
                     seiner Zeile oder steht auf der Eins. Die beiden letzten entscheidet das Gerüst (on_frame,
                     text_plan.fittings), den höchsten Ton das Ziehen (summits, melody_guard.Summit). Damit es ihn
                     bekommen kann, dürfen ihm Anfangston und Schlusstöne nicht im Weg liegen (ruled_out).

Die Betonung meint hier die betonte Silbe des Worts, der höchste und der längste Ton gehören ihr allein.
"""

import dataclasses
import itertools
import math

import numpy as np

from melody_notes import line_bounds
from melody_plan import sung_order
from syllables import read_row

LEAP = 3        # ab so vielen Halbtönen aufwärts auf eine Endsilbe


def on_frame(line, syllable):
    """Trägt eine Silbe schon durch den Rhythmus, die Eins oder den längsten Ton ihrer Zeile? line:
    text_plan.SungLine; syllable: ihre Nummer darin."""
    notes = syllable_notes(line.sung)
    own = notes[syllable]
    others = [length for note, (_, length) in enumerate(line.row) if note not in own]
    return line.row[own[0]][0] == 0 or max(line.row[note][1] for note in own) > max(others, default=0)


def syllable_notes(sung):
    """Je Silbe einer Zeile die Nummern ihrer Töne. sung: je Ton, ob er eine Silbe trägt."""
    out = []
    for note, begins in enumerate(sung):
        if begins:
            out.append([])
        out[-1].append(note)
    return out


def end_syllables(words):
    """Die Nummern der unbetonten Silben eines Verses, die im selben Wort auf eine betonte folgen."""
    out, number = [], 0
    for word in words:
        out += [number + place for place in range(1, len(word.marks)) if word.marks[place - 1:place + 1] == (2, 0)]
        number += len(word.marks)
    return out


def word_at(words, syllable):
    """Das Wort eines Verses, zu dem die so vielte Silbe gehört."""
    return next(word for word, first in zip(words, itertools.accumulate((len(word.syllables) for word in words),
                                                                        initial=0))
                if first <= syllable < first + len(word.syllables))


def leaping(drawn, leaps):
    """(Melodien, Töne) -> je Ton, ob eine Melodie dort eine Terz oder mehr aufwärts geht, wo sie es nicht soll. leaps:
    je Ton, ob er eine unbetonte Endsilbe trägt."""
    out = np.zeros(drawn.shape, bool)
    out[:, 1:] = (np.diff(drawn, axis=1) >= LEAP) & np.array(leaps[1:])
    return out


class WrittenText:
    """Der Text, wie er unter den Noten steht, wenn Strophen und Lesart nicht mehr bekannt sind: SungText, soweit er sich
    daraus ergibt."""

    def __init__(self, rows, count, notes):
        """rows: Textzeilen, ein Wort je Ton wie in melody_input.Melody; count: Zahl der Töne; notes: Nur an diesen gilt,
        was er verlangt."""
        ends = {onset for row in rows for onset, word, index in read_row(row)
                if index and word.marks[index - 1:index + 1] == (2, 0)}
        self.leaps = tuple(note in ends and note in notes for note in range(count))

    def summits(self):
        return ()

    def leaping(self, drawn):
        return leaping(drawn, self.leaps)


@dataclasses.dataclass(frozen=True)
class Peak:
    """Ein Wort, das den höchsten Ton tragen soll."""
    wish: object            # poem_readings.Wish
    spans: tuple            # je Fundstelle (Töne der betonten Silbe, alle Töne, unter denen sie der höchste sein soll)


class SungText:
    """Ein Text auf dem Gerüst einer Melodie."""

    def __init__(self, plan, fitting, stanzas, wishes=()):
        """plan, fitting: von text_plan.text_plan; stanzas: {Nummer: Verse als Wörter (syllables.read_verse)} der
        Strophen, die auf die Melodie gesungen werden; wishes: was die Lesart zur ersten sagt (poem_readings.Wish)."""
        self.plan, self.fitting, self.stanzas, self.wishes = plan, fitting, stanzas, wishes
        self.order, self.bounds = sung_order(fitting.form), line_bounds(plan.slots)
        self.ends = {}              # Ton, auf den kein Sprung aufwärts gehen soll -> [(Strophe, Vers, Silbe)]
        for number, verses in stanzas.items():
            for verse, words in enumerate(verses):
                for syllable in end_syllables(words):
                    note = self.notes(verse, syllable)[0]
                    self.ends.setdefault(plan.copied.get(note, note), []).append((number, verse, syllable))
        self.leaps = tuple(note in self.ends for note in range(len(plan.slots)))
        self.framed = [wish for wish in wishes if not wish.arc and any(
            on_frame(self.line(verse), syllable) for verse, syllable in wish.places)]
        self.peaks = [Peak(wish, tuple((self.notes(verse, syllable), self.span(wish)) for verse, syllable in
                                       wish.places)) for wish in wishes if wish not in self.framed]

    def line(self, verse):
        return self.fitting.lines[self.order[verse]]

    def notes(self, verse, syllable):
        """Die Töne einer Silbe in der geschriebenen Melodie."""
        first = self.bounds[self.order[verse]][0]
        return [first + note for note in syllable_notes(self.line(verse).sung)[syllable]]

    def span(self, wish):
        """Alle Töne der Verse, um die es bei einem Wunsch geht."""
        lines = sorted({self.order[verse] for verse in range(wish.first, wish.last + 1)})
        return [note for line in lines for note in range(self.bounds[line][0], self.bounds[line][1] + 1)]

    def summits(self):
        """Die Gipfel für den Wächter (melody_guard.Shunned): je Wort seine Stellen als (eigene Töne, übrige Töne). Eine
        Zeile, die eine frühere wiederholt, steht für diese."""
        def written(notes):
            return tuple(sorted({self.plan.copied.get(note, note) for note in notes}))
        return tuple(tuple((written(own), written(set(span) - set(own))) for own, span in peak.spans)
                     for peak in self.peaks)

    def ruled_out(self):
        """Wie viele dieser Wörter den höchsten Ton nicht bekommen können, weil ein fester Ton im Weg liegt."""
        fixed = self.plan.fixed

        def free(own, span):
            top = self.plan.high if set(own) - set(fixed) else max(fixed[note] for note in own)
            return top > max((fixed[note] for note in set(span) - set(own) if note in fixed), default=-math.inf)
        return sum(not any(free(own, span) for own, span in peak.spans) for peak in self.peaks)

    def leaping(self, drawn):
        """(Melodien, Töne) -> je Ton, ob eine Melodie dort mit einem Sprung aufwärts auf eine Endsilbe geht."""
        return leaping(drawn, self.leaps)

    def peaking(self, drawn):
        """(Melodien, Töne) -> (Melodien, self.peaks): Trägt das Wort den höchsten Ton?"""
        out = np.zeros((len(drawn), len(self.peaks)), bool)
        for number, peak in enumerate(self.peaks):
            for own, span in peak.spans:
                heights = drawn[:, span]
                highest = heights == heights.max(1, keepdims=True)
                out[:, number] |= ~(highest & ~np.isin(span, own)).any(1)
        return out

    def missed(self, pitches):
        """Was eine Melodie davon nicht erfüllt: ([(Strophe, Vers, Wort)] mit einem Sprung aufwärts auf die Endsilbe,
        die Wünsche)."""
        drawn = np.array([pitches])
        leaps = [(number, verse, word_at(self.stanzas[number][verse], syllable))
                 for note in np.flatnonzero(self.leaping(drawn)[0]) for number, verse, syllable in self.ends[int(note)]]
        return leaps, [peak.wish for peak, met in zip(self.peaks, self.peaking(drawn)[0]) if not met]
