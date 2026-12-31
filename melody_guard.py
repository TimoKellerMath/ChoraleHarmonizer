"""Was eine Melodie nicht enthalten soll, schon beim Ziehen gemieden.

Die Auswahl (melody_selection.py) kann Kandidaten mit einem Extrem oder einer Seltenheit (melody_features.EXTREMES,
RARITIES) auch hinterher streichen. Das Tonhöhenmodell zieht solche Kandidaten aber so oft, dass dann von 256 im Median
nur 13 wirksam bleiben. Deshalb sperrt der Wächter bei jedem Ton die Höhen, mit denen eines davon entstünde.

Das allein ergäbe eine andere Verteilung: Ein Verlauf, der in eine Enge gerät, aus der nur ein unwahrscheinlicher Ton
führt, würde trotzdem bis zu Ende gezogen und zählte voll. Der Wächter führt deshalb zu jedem Verlauf ein Gewicht, das
Produkt der erlaubten Anteile an jedem Ton. Mit diesen Gewichten sind die Kandidaten eine Stichprobe aus der
Verteilung des Modells, bedingt darauf, dass nichts Gesperrtes vorkommt (Importance Sampling). Zählen nur noch wenige,
setzen alle Verläufe die guten fort, jeden so oft, wie er wiegt (renewed; Sequential Monte Carlo).

Gesperrt werden darf nur, was sicher zu etwas Gestrichenem führt; was der Wächter nicht sieht (Zeilen, die eine frühere
wiederholen), streicht die Auswahl. Der Schlusston einer Zeile steht fest. Ob er passt, muss deshalb schon der Ton davor
wissen.

Ebenso kommt ein Text zu seinem Recht (sung_text.py): Kein Sprung führt aufwärts auf eine unbetonte Endsilbe, und wo ein
Wort den höchsten Ton tragen soll, bleibt alles andere darunter (Summit).

Eine Forderung nach der anderen gilt an einem Ton nur, wenn mit ihr noch Verläufe weitergehen (choose): erst die
Extreme, dann die Endsilben, die Seltenheiten und zuletzt die Gipfel. Ein Gipfel, für den weniger als LEAST wirksame
Verläufe übrig blieben, ist aufgegeben: Ein Wort am höchsten Ton ist keine Melodie wert, die es nur noch so gibt.

Wünsche an einzelne Zeilen (line_wishes.py, Plan.bounds und Plan.reached) gelten dagegen immer. Ein Verlauf, der sie
nicht mehr erfüllen kann, zählt nicht, auch wenn dann keiner übrig bleibt. Und wo nur eine Zeile neu ist, folgt auf sie
etwas, das schon feststeht: Wie wahrscheinlich das Modell es danach findet, zählt als Gewicht des Verlaufs (weigh).
"""

import dataclasses
import functools
import itertools

import numpy as np

from melody_features import RARE_PAIR, WIDE_LINE, home_tones, pair_contexts, step_class
from melody_model import READINGS, REPEATS, chromatic_steps

KINDS = (None, *range(-3, 4))       # Arten des Schritts davor (melody_features.step_class); None: Zeilenanfang
EXTREME, LEAP, RARE = range(3)      # die Forderungen in Guard.barred, die wichtigste zuerst
SURVIVING = 0.5     # Ist weniger als dieser Teil der Verläufe wirksam, setzen alle die guten fort (Guard.renewed)
LEAST = 12          # so viele sollen wirksam bleiben, sonst ist ein Gipfel aufgegeben (Guard.choose)


def shares(logs):
    """Logarithmen von Gewichten -> Anteile an ihrer Summe."""
    p = np.exp(logs - logs.max())
    return p / p.sum()


def effective_size(p):
    """So viele gleich wahrscheinliche Kandidaten wären so gut wie diese."""
    return 1 / (p ** 2).sum()


@dataclasses.dataclass(frozen=True)
class Shunned:
    """Was gemieden wird. leaps: je Ton, ob er nicht mit einer Terz oder mehr aufwärts erreicht werden soll (eine
    unbetonte Endsilbe). peaks: je Wort, das den höchsten Ton tragen soll, die Stellen dafür, von denen eine genügt:
    (seine Töne, die Töne, die darunter bleiben)."""
    extremes: bool = False
    rarities: bool = False
    leaps: tuple = ()
    peaks: tuple = ()


@functools.lru_cache(None)
def odd_steps(pitches, mode):
    """(Höhe davor, Höhe): Schritte, die gleich an welcher Stelle selten sind: Tritonus, Septime, über die Oktave,
    chromatischer Halbton, fremder Ton ohne Halbtonschritt danach."""
    before, after = np.array(pitches)[:, None], np.array(pitches)[None]
    size, chromatic = abs(after - before), chromatic_steps(mode)
    return (np.isin(size, (6, 10, 11)) | (size > 12) | ~np.isin(before % 12, list(home_tones(mode))) & (size != 1)
            | np.array([[(a % 12, b - a) in chromatic for b in pitches] for a in pitches]))


@functools.lru_cache(None)
def rare_steps(usage, slot):
    """Zu einem Ton: (Schrittfolge selten?, je Art davor und Art des Schritts), (Rückkehr selten?, je Art davor),
    Wiederholung selten?"""
    context = (not slot.left, slot.beat, slot.before, slot.length)
    follow, back = np.zeros((len(KINDS), len(KINDS)), bool), np.zeros(len(KINDS), bool)
    for row, before in enumerate(KINDS):
        step, returned = pair_contexts(before, context)
        follow[row, 1:] = [usage.rare(step, kind, RARE_PAIR) for kind in KINDS[1:]]
        back[row] = bool(before) and usage.rare(returned, True, RARE_PAIR)
    return follow, back, usage.rare(tuple(view(slot) for view in REPEATS), True)


@functools.lru_cache(None)
def rare_closes(usage, reading, end, pitches):
    """Je Höhe vor dem Schlusston `end`: Ist der Schritt in ihn selten?"""
    contexts = ('Schluss', reading), ('Schluss', reading, end % 12)
    return np.array([usage.rare(contexts, end - pitch) for pitch in pitches])


class Summit:
    """Eine Stelle, an der ein Wort höher liegen soll als die Töne um es herum. Je Verlauf merkt sie sich den höchsten
    Ton des Worts und den der anderen, soweit sie bekannt sind: Anfang und Schlusstöne sind es von vornherein."""

    def __init__(self, plan, own, rest, count):
        """own: die Töne des Worts; rest: die übrigen."""
        known = plan.fixed
        self.open, self.rest = set(own) - set(known), set(rest) - set(known)
        self.top = max(map(plan.highest, self.open), default=plan.high)
        self.own, self.others = (np.full(count, max((known[note] for note in notes if note in known), default=-np.inf))
                                 for notes in (own, rest))

    def __contains__(self, number):
        return number in self.open or number in self.rest

    def lost(self, number, pitches):
        """(Verläufe, Höhen): Mit welcher Höhe dieses Tons kann das Wort nicht mehr am höchsten liegen?"""
        own, others = self.own[:, None], self.others[:, None]
        if number in self.rest:
            others = np.maximum(others, pitches)
        else:
            own = np.maximum(own, pitches)
        return np.broadcast_to(others >= (self.top if self.open - {number} else own), (len(own), len(pitches)))

    def add(self, number, chosen):
        if number in self.rest:
            self.others = np.maximum(self.others, chosen)
        elif number in self.open:
            self.own = np.maximum(self.own, chosen)
            self.open.remove(number)

    def take(self, order):
        self.own, self.others = self.own[order], self.others[order]


class Target:
    """Eine Höhe, die einer von mehreren Tönen haben muss (Plan.reached). Je Verlauf merkt sie sich, ob es schon einer
    tut."""

    def __init__(self, notes, height, known, count):
        self.height, self.open = height, sorted(set(notes) - set(known))
        self.met = np.full(count, any(known.get(note) == height for note in notes))

    def missed(self, number, pitches):
        """(Verläufe, Höhen): Mit welcher Höhe dieses Tons hätte sie keiner mehr?"""
        return ~self.met[:, None] & (pitches != self.height) & (self.open[-1:] == [number])

    def add(self, number, chosen):
        if number in self.open:
            self.met |= chosen == self.height

    def take(self, order):
        self.met = self.met[order]


class Guard:
    """Begleitet die Verläufe eines Bauplans beim Ziehen."""

    STATE = 'log_weights', 'last', 'previous', 'kind', 'direction', 'same', 'rising', 'run', 'low', 'high'

    def __init__(self, plan, shunned, pitches, usage, least=LEAST):
        """least: So viele Verläufe sollen wirksam bleiben, sonst ist ein Gipfel aufgegeben."""
        self.plan, self.shunned, self.usage, self.least = plan, shunned, usage, least
        self.pitches = np.array(pitches)
        self.steps = self.pitches[None] - self.pitches[:, None]         # (Höhe davor, Höhe)
        self.kinds = np.vectorize(step_class)(self.steps) + KINDS.index(0)
        self.seconds = np.where(abs(self.steps) <= 2, np.sign(self.steps), 0)
        self.odd = odd_steps(tuple(pitches), plan.mode)

    def start(self, count):
        self.every, self.log_weights = np.arange(count), np.zeros(count)
        self.peaks = [[Summit(self.plan, own, rest, count) for own, rest in places] for places in self.shunned.peaks]
        self.targets = [Target(notes, height, self.plan.fixed, count) for notes, height in self.plan.reached]
        self.new_line(count)

    def new_line(self, count):
        """Zustand am Anfang einer Zeile: die Höhen davor, die Art des letzten Schritts, wie lange es schon auf einem Ton
        bleibt und in Sekunden steigt, und die Töne des laufenden Laufs mit seiner Richtung."""
        self.last = self.previous = None
        self.kind, self.direction = np.zeros(count, int), np.zeros(count, int)
        self.same, self.rising = np.zeros(count, int), np.zeros(count, int)
        self.run = np.zeros((count, len(self.pitches)), bool)
        self.low, self.high = np.full(count, np.inf), np.full(count, -np.inf)

    def barred(self, number):
        """(EXTREME, LEAP und RARE, Verläufe, Höhen): was an diesem Ton gesperrt ist."""
        slots, slot = self.plan.slots, self.plan.slots[number]
        out = np.zeros((3, len(self.every), len(self.pitches)), bool)
        if self.shunned.extremes:
            end = next(later.end for later in slots[number:] if not later.left)
            out[EXTREME] = np.maximum(np.maximum(self.high, end)[:, None], self.pitches) \
                - np.minimum(np.minimum(self.low, end)[:, None], self.pitches) >= WIDE_LINE
        if self.last is not None:
            out |= self.into(number)
        if slot.left == 1 and number + 1 < len(slots):
            out |= self.before_close(number + 1)
        return out

    def into(self, number):
        """Wie barred: Welche Höhe passte nach den Tönen davor nicht?"""
        steps, seconds = self.steps[self.last], self.seconds[self.last]
        out = np.zeros((3, *steps.shape), bool)
        if self.shunned.extremes:
            out[EXTREME] = (self.same >= 3)[:, None] & (steps == 0) | (self.rising >= 6)[:, None] & (seconds == 1)
        if self.shunned.leaps:
            out[LEAP] = self.shunned.leaps[number] & (steps >= 3)
        if self.shunned.rarities:
            follow, back, repeat = rare_steps(self.usage, self.plan.slots[number])
            out[RARE] = self.odd[self.last] | follow[self.kind[:, None], self.kinds[self.last]] \
                | (repeat & (steps == 0)) | self.reaches_tritone(seconds)
            if self.previous is not None:
                out[RARE, self.every, self.previous] |= back[self.kind]
        return out

    def reaches_tritone(self, seconds):
        """Geht der Lauf in Sekunden weiter und kommt dabei einen Tritonus von einem seiner Töne an?"""
        rising, falling = np.zeros_like(self.run), np.zeros_like(self.run)
        rising[:, 6:], falling[:, :-6] = self.run[:, :-6], self.run[:, 6:]
        way = self.direction[:, None]
        return (way != 0) & (seconds == way) & np.where(way > 0, rising, falling)

    def before_close(self, number):
        """Wie barred: Mit welcher Höhe des Tons davor passte der Schlusston `number` nicht?"""
        slot, size = self.plan.slots[number], len(self.pitches)
        end = slot.end - int(self.pitches[0])
        steps, seconds = self.steps[:, end], self.seconds[:, end]       # je Höhe davor der Schritt in den Schlusston
        first, out = self.last is None, np.zeros((3, len(self.every), size), bool)
        if self.shunned.extremes and not first:
            again = self.steps[self.last] == 0
            out[EXTREME] = again & (self.same >= 2)[:, None] & (steps == 0) \
                | (self.seconds[self.last] == 1) & (self.rising >= 5)[:, None] & (seconds == 1)
        if self.shunned.leaps:
            out[LEAP] = self.shunned.leaps[number] & (steps >= 3)
        if self.shunned.rarities:
            follow, back, repeat = rare_steps(self.usage, slot)
            kinds = np.zeros((len(self.every), size), int) if first else self.kinds[self.last]
            out[RARE] = self.odd[:, end] | (repeat & (steps == 0)) | follow[kinds, self.kinds[:, end]] \
                | rare_closes(self.usage, READINGS[self.plan.mode], slot.end, tuple(self.pitches.tolist()))
            if not first:
                out[RARE] |= back[kinds] & (self.last == end)[:, None]
                going = self.seconds[self.last]
                other = end - 6 * self.direction
                inside = (other >= 0) & (other < size)
                reached = inside & self.run[self.every, np.where(inside, other, 0)] & (self.direction != 0)
                out[RARE] |= reached[:, None] & (going == self.direction[:, None]) & (seconds == self.direction[:, None])
        return out

    def outside(self, number):
        """(Verläufe, Höhen): was an diesem Ton gegen einen Wunsch an seine Zeile ginge."""
        out = np.zeros((len(self.every), len(self.pitches)), bool)
        if self.plan.bounds:
            low, high = self.plan.bounds[number]
            out |= (self.pitches < low) | (self.pitches > high)
        for target in self.targets:
            out |= target.missed(number, self.pitches)
        return out

    def choose(self, number, p):
        """p, eine Verteilung je Verlauf, ohne die gesperrten Höhen: eine Forderung nach der anderen, und jede nur, wenn
        mit ihr noch Verläufe weitergehen; nur die Wünsche an Zeilen gelten immer. Ein Verlauf, dem nichts übrig bleibt,
        zählt nicht mehr; für ihn gilt p."""
        allowed = np.where(self.outside(number), 0.0, p) if self.plan.asks else p
        for barred in self.barred(number):
            allowed = self.allowing(np.where(barred, 0.0, allowed), 0, allowed)
        for places in [places for places in self.peaks if any(number in place for place in places)]:
            lost = np.all([place.lost(number, self.pitches) for place in places], axis=0)
            rest = self.allowing(np.where(lost, 0.0, allowed), self.least)
            if rest is None:
                self.peaks.remove(places)
            else:
                allowed = rest
        left = allowed.sum(1)
        stuck = left <= 0
        self.log_weights += np.log(np.where(stuck, 1.0, left)) + np.where(stuck, -np.inf, 0.0)
        return np.where(stuck[:, None], p, allowed / np.where(stuck, 1.0, left)[:, None])

    def allowing(self, rest, least, otherwise=None):
        """rest, was eine Forderung je Verlauf übrig lässt, wenn damit noch einer weitergeht und wenigstens `least`
        wirksam sind; sonst otherwise."""
        going = np.isfinite(self.log_weights) & (rest.sum(1) > 0)
        if not going.any():
            return otherwise
        size = effective_size(shares(self.log_weights[going] + np.log(rest[going].sum(1))))
        return rest if size >= least else otherwise

    def weigh(self, logs):
        """logs: je Verlauf, wie wahrscheinlich ein feststehender Ton nach ihm ist, als Logarithmus."""
        self.log_weights = self.log_weights + logs

    def renewed(self, dice):
        """Sind nur noch wenige Verläufe wirksam (SURVIVING), setzen alle die guten fort, jeden so oft, wie er wiegt.
        Returns: je Verlauf die Nummer dessen, den er fortsetzt, oder None."""
        if not np.isfinite(self.log_weights).any():     # Keiner erfüllt die Wünsche
            return None
        count, p = len(self.every), shares(self.log_weights)
        if effective_size(p) >= SURVIVING * count:
            return None
        order = np.searchsorted(p.cumsum(), (np.arange(count) + dice.random(1)) / count, side='right')
        order = np.minimum(order, np.flatnonzero(p)[-1])        # Rundung kann die Summe knapp unter 1 lassen
        self.log_weights = np.full(count, np.logaddexp.reduce(self.log_weights) - np.log(count))
        for name in self.STATE:
            if getattr(self, name) is not None:
                setattr(self, name, getattr(self, name)[order])
        for place in itertools.chain(self.targets, *self.peaks):
            place.take(order)
        return order

    def add(self, number, chosen):
        """Der gewählte Ton jedes Verlaufs, auch der feste."""
        for place in itertools.chain(self.targets, *self.peaks):
            place.add(number, chosen)
        now = chosen - self.pitches[0]
        if self.last is not None:
            step, second = self.steps[self.last, now], self.seconds[self.last, now]
            self.kind = self.kinds[self.last, now]
            self.same = np.where(step == 0, self.same + 1, 0)
            self.rising = np.where(second == 1, self.rising + 1, 0)
            self.run &= ((second == self.direction) & (second != 0))[:, None]
            self.run[self.every, self.last] |= second != 0
            self.direction = second
        self.run[self.every, now] = True
        self.previous, self.last = self.last, now
        self.low, self.high = np.minimum(self.low, chosen), np.maximum(self.high, chosen)
        if not self.plan.slots[number].left:
            self.new_line(len(self.every))
