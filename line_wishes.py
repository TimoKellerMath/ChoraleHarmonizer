"""Wünsche an einzelne Zeilen einer erfundenen Melodie, Schlusston, höchster und tiefster Ton, und an ihren Umfang.

Alles davon wird eingehalten, und der höchste und der tiefste Ton einer Zeile kommen in ihr auch vor. Dafür zieht der
Bauplan nur Anfangs- und Schlusstöne, die passen (melody_plan.PlanBook.draw_wished), und das Tonhöhenmodell nur Töne in
den Grenzen (melody_guard.Guard). Wie wahrscheinlich ein Verlauf sie auch ohne Zwang eingehalten hätte, zählt als sein
Gewicht. So ist das Ergebnis eine der Melodien, die es auch ohne den Wunsch gäbe, unter der Bedingung, dass sie ihn
erfüllt.

Zeilen zählen, wie sie geschrieben stehen, ein wiederholter Teil also einmal. Mit einem Text oder einem Strophenmaß
zählen stattdessen die Verse, denn wo Zeilen wiederholt werden, entscheidet dort erst das Gerüst. Kehrt eine Zeile
wieder, dann gilt ein Wunsch an eine der beiden für beide; widersprechen sie sich, wird die spätere eine eigene.
"""

import dataclasses
import re

import numpy as np

from melody_input import MelodyError, midi_to_token
from melody_plan import HIGHEST, LOWEST, sung_order
from token_format import token_to_midi

KINDS = {'end': "Schlusston", 'top': "höchster Ton", 'bottom': "tiefster Ton"}
NARROWEST = 5       # ein kleinerer Umfang als eine Quarte reicht für keine Melodie


@dataclasses.dataclass(frozen=True)
class LineWish:
    """Was eine Zeile erfüllen soll, Töne als MIDI-Nummern; None lässt die Wahl."""
    end: int = None         # ihr Schlusston
    top: int = None         # ihr höchster Ton: Er kommt vor, und nichts liegt darüber
    bottom: int = None      # ihr tiefster, ebenso

    def named(self):
        """Was davon verlangt ist: {Name aus KINDS: Ton}."""
        return {name: getattr(self, name) for name in KINDS if getattr(self, name) is not None}

    def possible(self):
        low, high = self.bottom or LOWEST, self.top or HIGHEST
        return low <= high and (self.end is None or low <= self.end <= high)

    def merged(self, other):
        """Beide Wünsche zusammen; None, wenn sie sich widersprechen."""
        mine, others = self.named(), other.named()
        if any(mine[name] != others[name] for name in mine.keys() & others.keys()):
            return None
        both = LineWish(**mine, **{name: tone for name, tone in others.items() if name not in mine})
        return both if both.possible() else None

    def met(self, tones):
        """Erfüllt eine Zeile aus diesen Tönen den Wunsch?"""
        return all(tone == {'end': tones[-1], 'top': max(tones), 'bottom': min(tones)}[name]
                   for name, tone in self.named().items())


@dataclasses.dataclass(frozen=True)
class Demand:
    """Was der Bauplan von einer Zeile verlangt, Töne als MIDI-Nummern."""
    low: int = LOWEST       # Ihre Töne liegen von hier
    high: int = HIGHEST     # bis hier,
    end: int = None         # sie schließt auf diesem (None: gleich auf welchem),
    reached: tuple = ()     # und jeder von diesen kommt in ihr vor

    def inside(self, tones):
        """Welche Töne in der Zeile vorkommen dürfen,"""
        return (np.asarray(tones) >= self.low) & (np.asarray(tones) <= self.high)

    def closing(self, tones):
        """und welche als ihr Schlusston."""
        return self.inside(tones) & (True if self.end is None else np.asarray(tones) == self.end)


@dataclasses.dataclass(frozen=True)
class Limits:
    """Die Wünsche an eine Melodie."""
    lines: tuple = ()               # (Nummer ab 1, LineWish) je Zeile mit einem Wunsch
    span: tuple = (LOWEST, HIGHEST)     # tiefster und höchster Ton, den sie haben darf

    def __bool__(self):
        return bool(self.lines) or self.span != (LOWEST, HIGHEST)

    @property
    def last(self):
        """Die späteste Zeile, um die es geht."""
        return max((line for line, _ in self.lines), default=0)

    @property
    def widest(self):
        """Der größte Abstand zwischen zwei Tönen, die in derselben Zeile verlangt sind."""
        return max((max(tones) - min(tones) for tones in (wish.named().values() for _, wish in self.lines)), default=0)

    def demand(self, wish=LineWish()):
        """Was eine Zeile mit diesem Wunsch einhalten muss (Demand)."""
        low, high = self.span
        return Demand(max(low, wish.bottom or low), min(high, wish.top or high), wish.end,
                      tuple(sorted({wish.bottom, wish.top} - {None})))

    def only(self, line, order):
        """Nur die Wünsche an eine geschriebene Zeile (ab 0), unter ihrer Nummer ab 1; der Umfang bleibt. order: welche
        geschriebene Zeile jede Nummer meint, der Reihe nach."""
        wish = LineWish()
        for number, other in self.lines:
            if number <= len(order) and order[number - 1] == line:
                wish = wish.merged(other)
                if wish is None:
                    raise MelodyError(f"Die Wünsche an Zeile {line + 1}, die wiederholt wird, gehen nicht zusammen.")
        return Limits(((line + 1, wish),) if wish.named() else (), self.span)

    def settled(self, form, opening=None, verses=False):
        """(Form, je Zeile ihr Demand); None, wenn die Form mit den Wünschen nicht geht. opening: die Zeilen, die schon
        feststehen (melody_plan.Opening); verses: Die Nummern zählen Verse, keine geschriebenen Zeilen."""
        order = sung_order(form) if verses else range(len(form.lines))
        wishes, given = [LineWish()] * len(form.lines), opening.pitches if opening else ()
        for number, wish in self.lines:
            if number > len(order):
                return None
            line = order[number - 1]
            wishes[line] = wishes[line].merged(wish)
            if wishes[line] is None:
                return None
        if not all(wish.met(tones) for wish, tones in zip(wishes, given)):
            return None
        melodies = list(form.melodies)
        for line, model in enumerate(form.melodies):
            if model == line:
                continue
            both = wishes[model].merged(wishes[line])
            if both is None or model < len(given) and not both.met(given[model]):
                melodies[line] = line
            else:
                wishes[model] = both
        wishes = [wishes[model] for model in melodies]
        return dataclasses.replace(form, melodies=tuple(melodies)), list(map(self.demand, wishes))


# ====== LESEN UND SCHREIBEN ======

def read_tone(text):
    """'D5', 'B-4' oder 'F#4' -> MIDI-Nummer."""
    tone = token_to_midi(text[0].upper() + text[1:]) if re.fullmatch(r'[A-Ga-g][#-]?\d', text) else None
    if tone is None:
        raise MelodyError(f"„{text}“ ist kein Ton; erwartet wird etwa D5, F#4 oder B-4.")
    return tone


def read_limits(ends=None, tops=None, bottoms=None, span=None):
    """Limits aus den Angaben der Kommandozeile: je Art '1=A4,3=G4', der Umfang als 'D4-D5'. MelodyError, wenn etwas
    davon nicht lesbar ist oder nicht zusammengeht."""
    entries = []
    for name, text in zip(KINDS, (ends, tops, bottoms)):
        for entry in filter(None, re.split(r'[,\s]+', text or '')):
            line, _, tone = entry.partition('=')
            if not line.isdecimal() or not tone:
                raise MelodyError(f"„{entry}“ ist kein Wunsch an eine Zeile; erwartet wird etwa 2=D5.")
            entries.append((int(line), name, read_tone(tone)))
    if not span:
        return limits_of(entries)
    match = re.fullmatch(r'\s*(\S+\d)\s*-\s*(\S+)\s*', span)
    if not match:
        raise MelodyError(f"„{span}“ ist kein Umfang; erwartet wird etwa D4-D5.")
    return limits_of(entries, tuple(map(read_tone, match.groups())))


def limits_of(entries, span=(LOWEST, HIGHEST)):
    """Limits aus einzelnen Wünschen (Nummer der Zeile ab 1, Name aus KINDS, MIDI-Nummer) und dem Umfang. MelodyError,
    wenn etwas davon für sich schon nicht geht."""
    lines = {}
    for line, name, tone in entries:
        other = lines.setdefault(line, {}).setdefault(name, tone)
        if other != tone:
            raise MelodyError(f"Zeile {line}: {KINDS[name]} {midi_to_token(other)} und {midi_to_token(tone)}, beides "
                              f"zugleich geht nicht.")
    found = Limits(tuple((line, LineWish(**wish)) for line, wish in sorted(lines.items())), tuple(span))
    low, high = found.span
    for tone in (low, high, *(tone for _, wish in found.lines for tone in wish.named().values())):
        if not LOWEST <= tone <= HIGHEST:
            raise MelodyError(f"{midi_to_token(tone)} liegt außerhalb der Lage: Erfundene Melodien reichen von "
                              f"{midi_to_token(LOWEST)} bis {midi_to_token(HIGHEST)}.")
    if high - low < NARROWEST:
        raise MelodyError(f"Ein Umfang von {midi_to_token(low)} bis {midi_to_token(high)} reicht für keine Melodie; es "
                          f"muss wenigstens eine Quarte aufwärts sein.")
    for line, wish in found.lines:
        if line < 1:
            raise MelodyError("Zeilen zählen ab 1.")
        outside = [tone for tone in wish.named().values() if not low <= tone <= high]
        if outside:
            raise MelodyError(f"Zeile {line}: {midi_to_token(outside[0])} liegt nicht im Umfang von "
                              f"{midi_to_token(low)} bis {midi_to_token(high)}.")
        if not wish.possible():
            raise MelodyError(f"Zeile {line}: {wish_text(wish)} geht nicht zusammen.")
    return found


def wish_text(wish):
    """'Schlusston A4, höchster Ton D5'"""
    return ', '.join(f"{KINDS[name]} {midi_to_token(tone)}" for name, tone in wish.named().items())


def limit_words(limits, name='Zeile'):
    """Die Wünsche in Worten, je Zeile einer. name: was ihre Nummern zählen."""
    out = [f"{name} {line}: {wish_text(wish)}" for line, wish in limits.lines]
    if limits.span != (LOWEST, HIGHEST):
        out.append(f"Umfang {' bis '.join(map(midi_to_token, limits.span))}")
    return out


def limit_options(limits):
    """Dieselben als Optionen der Kommandozeile (compose.py)."""
    options = []
    for name in KINDS:
        tones = [f"{line}={midi_to_token(wish.named()[name])}" for line, wish in limits.lines if name in wish.named()]
        options += [f'--{name}', ','.join(tones)] if tones else []
    if limits.span != (LOWEST, HIGHEST):
        options += ['--range', '-'.join(map(midi_to_token, limits.span))]
    return options
