"""Der Bauplan zu einem Text: Rhythmus und Silbenverteilung stammen aus Choralzeilen, auf denen die Betonungen
der Verse richtig liegen.

Zwei Wege, in dieser Reihenfolge (fittings):

  ganzer Choral    Ein Choral mit demselben Strophenmaß gibt sein ganzes Gerüst, wenn die Betonungen dort so gut
                   liegen, wie es auf Zeilen verschiedener Choräle überhaupt geht.
  Vers für Vers    Die Form (Taktart, Wiederholung, wiederkehrende Zeilen) stammt von einem Choral mit gleich
                   vielen gesungenen Zeilen, jeder Vers bekommt eine Choralzeile mit gleich vielen Silben. Die
                   Zeilen gehen im Takt auf: Jede beginnt dort, wo die vorige aufhört, ein wiederholter Teil und
                   die letzte Zeile enden, wo er und die Melodie begonnen haben (so bei 95 % der Vorlagen).
                   Passen die Verse auf keinen wiederholten Teil, wird die Wiederholung ausgeschrieben.

Fehler (misplaced). Ein Paar benachbarter Silben, von denen genau eine betont ist, liegt richtig, wenn die betonte
echt schwerer steht, sonst verkehrt. Schwer heißt: die Eins vor den übrigen schweren Schlägen (der Drei im
4/4-Takt) vor den leichten vor den Achteln dazwischen. Dass die Eins mehr wiegt als die Drei, sagen die Texte der
Choräle: Teilen sich zwei solche Silben diese Schläge, steht die betonte zu 73 % auf der Eins. Einsilbige
Inhaltswörter zählen als betont. Was im Text von Hand festgelegt ist, zählt zusätzlich: Ein einsilbiges Wort mit '*'
gehört auf einen schweren Schlag, eines mit '~' nicht. Unter allen Ketten von Zeilen kommen nur die mit den
wenigsten Fehlern in Frage.

Unter ihnen wird gezogen, mit einem Gewicht aus zwei Zählungen: wie oft die Zeile in den Chorälen vorkommt, und
wie wahrscheinlich die Silben des Verses auf ihren Schlägen sind (TextBook.shares). Für die zweite zählt jedes
einsilbige Wort einzeln (und steht zu 23 % auf dem schweren Schlag, Gott zu 82 %), geglättet mit seiner Klasse.
Nennt eine Lesart Schlüsselwörter (poem_readings.py), wiegen Zeilen mehr, die sie auf der Eins oder mit dem längsten
Ton tragen (KEYWORD_PULL). Vorschläge mit verschiedenen Nummern bekommen verschiedene Gerüste (turn).

Stehen die ersten Zeilen der Melodie schon fest (melody_plan.Opening), beginnt jede Kette mit ihnen. Welche Töne darin
eine Silbe tragen, sagt der Anfang selbst oder eine Choralzeile mit demselben Rhythmus (given_lines). Ein ganzer Choral
kommt dann nur in Frage, wenn er ebenso beginnt.

Welche Texte sich eignen (unsuitable), ist an den Chorälen gemessen: 4 bis 10 Verse, je 4 bis 10 Silben, und
höchstens ein verkehrtes Paar in der Strophe, wenn jeder Vers auf seiner besten Choralzeile steht. Für diese Frage
sind Eins und Drei gleich schwer. Weitere Strophen passen auf die Melodie der ersten (other_stanzas), wenn sie
dieselben Silbenzahlen haben und nicht mehr verkehrte Paare je Vers als drei Viertel der Choräle in ihrer ersten.

Texte liest read_poems: ein Vers je Zeile, Leerzeilen zwischen den Strophen, '#' am Anfang eines Kommentars und
vor jedem Gedicht eine Zeile 'Titel:', die bei nur einem Gedicht fehlen darf. Trennung und Betonung lassen sich
in den Versen von Hand festlegen (syllables.py).
"""

import collections
import dataclasses
import functools
import math
import re

import numpy as np

from data_prep import load_chorale_index
from melody_input import MelodyError
from melody_notes import bar_length, corpus, line_bounds, make_slots
from melody_plan import fits_wishes, make_plan, meter_name, plan_book, returning, rhythm, same_rhythms, sung_order
from sung_text import SungText, on_frame
from syllables import letters, read_row, read_verse

VERSES, SYLLABLES = (4, 10), (4, 10)
MOST_MISPLACED = 1      # in einer geeigneten Strophe, jeder Vers auf seiner besten Zeile
MOST_PER_VERSE = 0.7    # in einer weiteren Strophe auf der Melodie der ersten
PLACES = {'schwer': 2, 'leicht': 1, 'dazwischen': 0}        # die Eins: DOWNBEAT
DOWNBEAT = 3
WORD_ALPHA = 8.0        # so viele Beobachtungen wiegt die Klasse eines einsilbigen Worts
KEYWORD_PULL = 2.0      # Eine Choralzeile wiegt je Schlüsselwort, das sie trägt, um den Faktor exp(2) mehr


def place_of(slot):
    """Gewicht eines Platzes im Takt: 3 (die Eins), 2, 1 oder 0."""
    return DOWNBEAT if slot.pos == 0 else PLACES[slot.beat]


# ====== GEDICHTE UND VERSE ======

def read_poems(text):
    """Text (Format im Modulkopf) -> [(Titel oder None, Strophen als Tupel von Versen)]."""
    text = '\n'.join(line.strip() for line in text.splitlines() if not line.startswith('#'))
    before, *titled = re.split(r'^Titel:', text, flags=re.M)
    parts = [(None, before)] + [(title.strip(), body) for title, _, body in (part.partition('\n') for part in titled)]
    poems = [(title, tuple(tuple(stanza.split('\n')) for stanza in re.split(r'\n{2,}', body.strip('\n')) if stanza))
             for title, body in parts]
    return [(title, stanzas) for title, stanzas in poems if stanzas]


def sung_places(stanzas):
    """Welche Verse jede Strophe eines Gedichts singt, als (Strophe, Vers), beide ab 0: ihre eigenen und den Kehrvers der
    ersten, wo er bei ihr fehlt. Das ist so, wenn sie an ihm mit „…“ abbricht oder wenn allen weiteren Strophen, es sind
    wenigstens zwei, gleich viele Verse fehlen und die meisten sonst das Maß der ersten haben."""
    (first, *others), out = stanzas, [[(0, verse) for verse in range(len(stanzas[0]))]]
    size = len(others[0]) if len(others) > 1 and len(set(map(len, others))) == 1 else len(first)
    meters = [[syllable_count(read_verse(verse)) for verse in stanza[:size]] for stanza in stanzas]
    if 2 * sum(meter == meters[0] for meter in meters[1:]) <= len(others):
        size = len(first)
    for number, stanza in enumerate(others, 1):
        own, begun, start = len(stanza), letters(stanza[-1]), size
        found = [verse for verse, words in enumerate(first) if letters(words).startswith(begun)]
        if stanza[-1].endswith(('…', '...')) and found:
            own -= 1
            start = found[0] if begun else own
        out.append([(number, verse) for verse in range(own)] + [(0, verse) for verse in range(start, len(first))])
    return out


def with_refrain(stanzas):
    """Die Strophen eines Gedichts, jede mit dem Kehrvers (sung_places)."""
    return tuple(tuple(stanzas[number][verse] for number, verse in places) for places in sung_places(stanzas)) \
        if stanzas else ()


def syllable_key(word, index):
    """Unter welchem Namen TextBook.shares die Silbe eines Worts zählt."""
    if len(word.syllables) > 1 or word.by_hand:
        return 'Stamm' if word.marks[index] == 2 else 'übrige'
    return letters(word.syllables[0]), word.marks[0]


def syllable_count(words):
    return sum(len(word.syllables) for word in words)


def clashes(words, places):
    """[(Nummer des Worts, erste und letzte Silbe der Stelle)], je Fehler eine: wo eine Betonung auf diesen Plätzen
    (place_of) verkehrt liegt (Modulkopf)."""
    marks, out = [(number, mark == 2) for number, word in enumerate(words) for mark in word.marks], []
    for at, ((left, a), (right, b), x, y) in enumerate(zip(marks, marks[1:], places, places[1:])):
        if a != b and not (x > y if a else y > x):
            out.append((left if a else right, at, at + 1))
    for at, ((number, stressed), place) in enumerate(zip(marks, places)):
        if words[number].by_hand and len(words[number].syllables) == 1 and stressed != (place >= PLACES['schwer']):
            out.append((number, at, at))
    return sorted(out)


def misplaced(words, places):
    """Nummern der Wörter, deren Betonung auf diesen Plätzen (place_of) verkehrt liegt, je Fehler eine."""
    return [number for number, *_ in clashes(words, places)]


# ====== CHORALZEILEN MIT TEXT ======

@dataclasses.dataclass(frozen=True)
class SungLine:
    """Eine Choralzeile mit der Verteilung ihrer Silben."""
    chorale: int            # None: eine vorgegebene, die kein Choral hat
    row: tuple              # je Ton (Stelle im Takt, Dauer)
    sung: tuple             # je Ton: Trägt er eine Silbe?
    places: tuple           # je Silbe das Gewicht ihres Platzes (place_of)

    @property
    def start(self):
        return self.row[0][0]

    @property
    def weight(self):
        """So viel zählt sie; eine vorgegebene, die kein Choral hat, zählt wie eine Familie."""
        return 1.0 if self.chorale is None else corpus().weights[self.chorale]

    def end(self, bar):
        return (self.row[-1][0] + self.row[-1][1]) % bar


class TextBook:
    """Gezählt an den Chorälen mit Text (Standard: alle)."""

    def __init__(self, plans, numbers=None):
        """plans: melody_plan.PlanBook derselben Choräle."""
        chorales, index = corpus(), load_chorale_index()
        self.plans, self.lines, self.chorales = plans, {}, {}
        counts = collections.defaultdict(lambda: np.zeros(DOWNBEAT + 1))
        for number in range(len(chorales.tunes)) if numbers is None else numbers:
            if index is None or 'text' not in index['chorales'][number]:
                continue
            tune, weight = chorales.tunes[number], chorales.weights[number]
            tokens = index['chorales'][number]['text'][0].split()[:len(tune.slots)]
            tokens += ['_'] * (len(tune.slots) - len(tokens))
            bar, rows = bar_length(tune.meter), []
            for first, last in line_bounds(tune.slots):
                slots, sung = tune.slots[first:last + 1], tuple(token != '_' for token in tokens[first:last + 1])
                line = SungLine(number, rhythm(slots), sung,
                                tuple(place_of(slot) for slot, syllable in zip(slots, sung) if syllable))
                whole = all((a.pos + a.length) % bar == b.pos for a, b in zip(slots, slots[1:]))
                rows.append(line if sung[0] and whole else None)
                if rows[-1]:
                    self.lines.setdefault((tune.meter, sum(sung)), []).append(line)
            if number in plans.forms and all(rows):
                self.chorales[number] = tuple(rows)
            for note, word, syllable in read_row(' '.join(tokens)):
                counts[syllable_key(word, syllable)][place_of(tune.slots[note])] += weight
        self.shares = self._shares(counts)

    @staticmethod
    def _shares(counts):
        """{Name der Silbe: Logarithmus der Anteile je Gewicht des Platzes}; einsilbige Wörter geglättet mit ihrer
        Klasse."""
        classes = {mark: sum((row for key, row in counts.items() if isinstance(key, tuple) and key[1] == mark),
                             np.zeros(DOWNBEAT + 1)) for mark in (1, 2)}
        classes = {mark: (row + 0.1) / (row + 0.1).sum() for mark, row in classes.items()}
        out = {}
        for key, row in counts.items():
            if isinstance(key, tuple):
                row = row + WORD_ALPHA * classes[key[1]]
            out[key] = np.log((row + 0.1) / (row + 0.1).sum())
        for mark, row in classes.items():
            out['', mark] = np.log(row)
        return out

    def likelihood(self, words, places):
        """Logarithmus der Wahrscheinlichkeit, dass die Silben dieses Verses auf solchen Plätzen stehen."""
        total = 0.0
        for key, place in zip([syllable_key(word, index) for word in words for index in range(len(word.syllables))],
                              places):
            row = self.shares[key] if key in self.shares else self.shares['', key[1]]
            total += row[place]
        return total

    def meters(self):
        return sorted({meter for meter, _ in self.lines})

    def best_misplaced(self, words):
        """Die wenigsten Fehler, die der Vers auf einer Choralzeile gleicher Silbenzahl hat, Eins und Drei gleich
        schwer; None, wenn es keine gibt."""
        rows = {tuple(min(place, PLACES['schwer']) for place in line.places)
                for meter in self.meters() for line in self.lines.get((meter, syllable_count(words)), ())}
        return min((len(misplaced(words, row)) for row in rows), default=None)


@functools.lru_cache(2)
def text_book(own_keys=False):
    return TextBook(plan_book(own_keys))


# ====== EIGNET SICH DER TEXT? ======

def quoted(words):
    return ' '.join(''.join(word.syllables) for word in words)


def unsuitable(verses, book=None):
    """Weshalb sich eine Strophe (Verse als Wörter von syllables.read_verse) nicht für einen Choral eignet: Gründe
    in Worten, leer, wenn sie sich eignet."""
    book, reasons = book or text_book(), []
    if not VERSES[0] <= len(verses) <= VERSES[1]:
        reasons.append(f"Die Strophe hat {len(verses)} Vers{'' if len(verses) == 1 else 'e'}; Choräle haben "
                       f"{VERSES[0]} bis {VERSES[1]} Zeilen.")
    counts = [syllable_count(words) for words in verses]
    odd = [f"Vers {number} hat {count}" for number, count in enumerate(counts, 1)
           if not SYLLABLES[0] <= count <= SYLLABLES[1]]
    if odd:
        reasons.append(f"Choralzeilen haben {SYLLABLES[0]} bis {SYLLABLES[1]} Silben, {', '.join(odd)}.")
    wrong = [book.best_misplaced(words) if SYLLABLES[0] <= count <= SYLLABLES[1] else 0
             for words, count in zip(verses, counts)]
    if sum(wrong) > MOST_MISPLACED:
        names = [f"Vers {number} („{quoted(words)}“)" for number, (words, count) in enumerate(zip(verses, wrong), 1)
                 if count]
        reasons.append(f"Auf keiner Choralzeile liegen alle Betonungen richtig in {', '.join(names)}; mehr als "
                       f"{MOST_MISPLACED} verkehrtes Paar je Strophe klingt nach falscher Deklamation.")
    return reasons


# ====== FORM ======

def unfolded(form):
    """Die Form mit ausgeschriebener Wiederholung: Der zweite Durchgang wird zu Zeilen, die den ersten wiederholen."""
    order, first = sung_order(form), {}
    for place, line in enumerate(order):
        first.setdefault(line, place)
    return dataclasses.replace(form, repeats=(), lines=tuple(form.lines[line] for line in order),
                               rhythms=tuple(first[form.rhythms[line]] for line in order),
                               melodies=tuple(first[form.melodies[line]] for line in order))


def led(form, opening):
    """Die Form, in deren ersten Zeilen wiederkehrt, was in einem Anfang (melody_plan.Opening) wiederkehrt."""
    def moved(models, own):
        return *own, *(own[model] if model < len(own) else model for model in models[len(own):])
    return dataclasses.replace(form, melodies=moved(form.melodies, opening.models),
                               rhythms=moved(form.rhythms, same_rhythms(opening.rows)))


def carried(wishes, verse, line):
    """Wie viele Schlüsselwörter eines Verses diese Choralzeile schon durch ihren Rhythmus trägt. wishes:
    poem_readings.Wish."""
    return sum(any(on_frame(line, syllable) for _, syllable in wish.places)
               for wish in wishes if not wish.arc and wish.first == verse)


def fits_verses(form, counts):
    """Hat die Form so viele gesungene Zeilen, wie es Verse gibt, und die Verse auf demselben Teil gleich viele
    Silben?"""
    order = sung_order(form)
    return len(order) == len(counts) and all(count == counts[order.index(line)] for line, count in zip(order, counts))


def line_with(book, meter, row, count, written=None):
    """Eine Zeile mit diesem Rhythmus (melody_plan.rhythm) als SungLine für `count` Silben. written: je Ton, ob er eine
    trägt. Ohne Angabe sagt es die häufigste Choralzeile mit diesem Rhythmus und so vielen Silben; gibt es keine, dann hat
    jeder Ton eine oder jeder auf einem Schlag. Dass es am Ende so viele sind, prüft, wer fragt."""
    known, shares = [other for other in book.lines.get((meter, count), ()) if other.row == row], collections.Counter()
    for other in known:
        shares[other.sung] += other.weight
    sung = written or (shares.most_common(1)[0][0] if shares else tuple(
        len(row) == count or not note or pos % 4 == 0 for note, (pos, _) in enumerate(row)))
    slots = make_slots([[(*note, 0) for note in row]], meter)
    return next((other for other in known if other.sung == sung), SungLine(
        None, row, sung, tuple(place_of(slot) for slot, syllable in zip(slots, sung) if syllable)))


def given_lines(book, opening, counts):
    """Die Zeilen eines Anfangs (melody_plan.Opening) als SungLine, mit so vielen Silben, wie ihr Vers hat (counts).
    MelodyError, wenn ein Vers nicht passt."""
    out, order = [], sung_order(opening)
    if len(order) >= len(counts):
        raise MelodyError(f"Der Anfang reicht schon über {len(order)} gesungene Zeilen, und die Strophe hat "
                          f"{len(counts)}: Es bleibt nichts zu erfinden.")
    for line, row in enumerate(opening.rows):
        verse, written = order.index(line), opening.sung[line]
        out.append(line_with(book, opening.meter, row, counts[verse], written))
        if not out[-1].sung[0]:
            raise MelodyError(f"Der erste Ton in Zeile {line + 1} des Anfangs trägt keine Silbe.")
        if sum(out[-1].sung) != counts[verse]:
            raise MelodyError(f"Vers {verse + 1} hat {counts[verse]} Silben, Zeile {line + 1} des Anfangs "
                              + (f"aber {sum(out[-1].sung)}." if written else
                                 f"aber {len(row)} Töne. Welche davon eine Silbe tragen, sagt eine Zeile 'Text:' in "
                                 f"der Datei mit dem Anfang."))
    return tuple(out)


# ====== KETTEN VON ZEILEN ======

class Chains:
    """Alle Folgen von Choralzeilen zu den Versen einer Form, die im Takt aufgehen. Ein Zustand ist (Anfang der
    Melodie, Anfang des laufenden wiederholten Teils, Stelle im Takt). Für ihn zählt von einer Zeile nur ihre Art
    (Ende im Takt, Fehler)."""

    def __init__(self, book, form, counts, verses, wishes=(), given=()):
        """counts: Silben je Vers; verses: die Verse als Wörter, leer bei einem Strophenmaß ohne Text; wishes: ihre
        Schlüsselwörter (carried); given: die ersten Zeilen, wenn sie schon feststehen (given_lines)."""
        bar = bar_length(form.meter)
        self.opening, self.closing = {first for first, _ in form.repeats}, {last for _, last in form.repeats}
        order, new = sung_order(form), [line for line in dict.fromkeys(given) if line.chorale is None]
        self.options = []           # je geschriebener Zeile {Anfang: {Art: [(Zeile, Gewicht als Logarithmus)]}}
        for number in range(len(form.lines)):
            sung = [verse for verse, line in enumerate(order) if line == number]
            found, known = {}, {}
            lines = [given[number]] if number < len(given) else \
                [*book.lines.get((form.meter, counts[sung[0]]), ()),
                 *(line for line in new if len(line.places) == counts[sung[0]])]
            whole = math.log(sum(line.weight for line in lines) or 1)
            for line in lines:
                if line.places not in known:
                    known[line.places] = (sum(len(misplaced(verses[verse], line.places)) for verse in sung),
                                          sum(book.likelihood(verses[verse], line.places) for verse in sung))
                wrong, fit = known[line.places]
                fit += KEYWORD_PULL * sum(carried(wishes, verse, line) for verse in sung)
                kinds = found.setdefault(line.start, {})
                kinds.setdefault((line.end(bar), wrong), []).append((line, fit + math.log(line.weight) - whole))
            self.options.append(found)
        self.totals = [{start: {kind: float(np.logaddexp.reduce([weight for _, weight in lines]))
                                for kind, lines in kinds.items()} for start, kinds in found.items()}
                       for found in self.options]
        self.best = functools.lru_cache(None)(self._best)

    def moves(self, number, state):
        """Die Arten von Zeilen, die in diesem Zustand folgen können: (Art, Gewicht, neuer Zustand)."""
        first, anchor, pos = state
        if number in self.opening:
            anchor = pos
        for kind, weight in self.totals[number].get(pos, {}).items():
            end = kind[0]
            if (number in self.closing and end != anchor) or (number == len(self.options) - 1 and end != first):
                continue
            yield kind, weight, (first, anchor, end)

    def _best(self, number, state):
        """(wenigste Fehler, Logarithmus der Summe der Gewichte aller Ketten damit) ab einer Zeile."""
        if number == len(self.options):
            return 0, 0.0
        least, weights = math.inf, []
        for (_, wrong), weight, after in self.moves(number, state):
            rest, total = self.best(number + 1, after)
            if wrong + rest < least:
                least, weights = wrong + rest, []
            if wrong + rest == least and least < math.inf:
                weights.append(weight + total)
        return least, float(np.logaddexp.reduce(weights)) if weights else -math.inf

    def starts(self):
        """{Zustand vor der ersten Zeile: best} für jede Stelle im Takt, an der eine Kette beginnen kann."""
        return {(pos, pos, pos): self.best(0, (pos, pos, pos)) for pos in sorted(self.options[0])}

    def least(self):
        """(wenigste Fehler, Logarithmus der Wahrscheinlichkeit der Verse auf Ketten damit)."""
        starts = self.starts().values()
        least = min((wrong for wrong, _ in starts), default=math.inf)
        return least, float(np.logaddexp.reduce([total for wrong, total in starts if wrong == least] or [-math.inf]))

    def draw(self, form, dice):
        """Eine Kette mit den wenigsten Fehlern. Zeilen, die in der Form eine frühere wiederholen oder ihren Rhythmus
        haben, bekommen dieselbe Choralzeile, wo die Betonungen es ohne weiteren Fehler zulassen."""
        starts, (least, _) = self.starts(), self.least()
        states = [state for state, (wrong, _) in starts.items() if wrong == least]
        state = dice.choice(states, softmax([starts[state][1] for state in states]))
        out = []
        for number in range(len(self.options)):
            wanted, _ = self.best(number, state)
            lines = self.options[number][state[2]]
            moves = [(kind, weight + self.best(number + 1, after)[1], after) for kind, weight, after in
                     self.moves(number, state) if kind[1] + self.best(number + 1, after)[0] == wanted]
            model = form.melodies[number] if form.melodies[number] != number else form.rhythms[number]
            same = [(out[model], after) for kind, _, after in moves if model < number
                    and any(line == out[model] for line, _ in lines[kind])]
            if same:
                line, state = same[0]
            else:
                kind, _, state = dice.choice(moves, softmax([weight for _, weight, _ in moves]))
                line = dice.choice([line for line, _ in lines[kind]], softmax([weight for _, weight in lines[kind]]))
            out.append(line)
        return out


def softmax(logs):
    logs = np.array(logs, float)
    p = np.exp(logs - logs.max())
    return p / p.sum()


# ====== BAUPLAN ======

@dataclasses.dataclass(frozen=True)
class Fitting:
    """Ein Text auf seinem Gerüst."""
    form: object            # melody_plan.Form
    lines: tuple            # je geschriebener Zeile ihre SungLine
    whole: bool             # ganzer Choral oder Vers für Vers?

    def sung_lines(self):
        """Je gesungener Zeile ihre SungLine."""
        return [self.lines[line] for line in sung_order(self.form)]

    def misplaced(self, verses):
        """[(Nummer des Verses, Nummer des Worts)] der Wörter, die verkehrt liegen."""
        return [(number, word) for number, (words, line) in enumerate(zip(verses, self.sung_lines()))
                for word in misplaced(words, line.places)]

    def scheme(self):
        """Silben je gesungener Zeile."""
        return tuple(len(line.places) for line in self.sung_lines())


def least_chains(book, forms, counts, verses, wishes=(), given=()):
    """(wenigste Fehler, [(Form, Chains, Gewicht als Logarithmus)] mit so vielen) unter den Formen, die zu den Versen
    passen. Eine Form wiegt so viel wie ihr Choral mal die mittlere Wahrscheinlichkeit eines Verses in ihrer Taktart:
    Die Verse einer Strophe haben ein gemeinsames Versmaß und zählen zusammen wie einer. given: wie bei Chains."""
    chains, found = {}, []              # die Ketten hängen nur an Taktart, Wiederholungen und Zahl der Zeilen
    for form in forms:
        if fits_verses(form, counts):
            key = form.meter, form.repeats, len(form.lines)
            if key not in chains:
                chains[key] = Chains(book, form, counts, verses, wishes, given)
            found.append((form, key, chains[key]))
    fits, weights = {key: chain.least() for key, chain in chains.items()}, corpus().weights
    least = min((wrong for wrong, _ in fits.values()), default=math.inf)
    return least, [(form, chain, math.log(weights[form.chorale]) + fits[key][1] / len(counts))
                   for form, key, chain in found if fits[key][0] == least]


def in_turn(options, logs, dice, number):
    """Unter ganzen Chorälen (Fitting) die mit dem Rhythmus, der als so vielter (ab 0) an der Reihe ist, wenn ohne
    Zurücklegen gezogen wird, und ihre Gewichte; keine, wenn es so viele nicht gibt."""
    groups = {}
    for option, log in zip(options, logs):
        rhythms = option.form.meter, option.form.repeats, tuple((line.row, line.sung) for line in option.lines)
        groups.setdefault(rhythms, []).append((option, log))
    groups = list(groups.values())
    if number >= len(groups):
        return [], []
    left = [np.logaddexp.reduce([log for _, log in group]) for group in groups]
    for _ in range(number):
        left[dice.pick(softmax(left))] = -math.inf
    return zip(*groups[dice.pick(softmax(left))])


def fittings(book, counts, verses, dice, meter=None, repeat=None, pull=0.0, wishes=(), turn=None, opening=None,
             key=None, balanced=False):
    """Legt Verse mit so vielen Silben (counts) auf ein Gerüst (Modulkopf). verses leer: nur das Strophenmaß. pull:
    wie bei melody_plan.composed_plan. wishes: Schlüsselwörter (poem_readings.Wish). turn: (Dice, Nummer) eines
    Vorschlags; mit demselben Würfel und einer anderen Nummer ab 0 kommt ein anderes Gerüst heraus. Ganze Choräle gibt
    es nur wenige, sie kommen deshalb der Reihe nach dran, danach geht es Vers für Vers. opening: die ersten Zeilen
    (melody_plan.Opening), wenn sie schon feststehen; dazu gehören key, die Tonart, und balanced (melody_plan.PlanBook.
    beginning_with). Returns: Fitting."""
    verses, weights, chances = verses or [()] * len(counts), corpus().weights, {}
    given = given_lines(book, opening, counts) if opening else ()

    def starting(forms):
        """Die Formen, die so beginnen können; chances merkt sich, wie gut sie passen."""
        if not opening:
            return forms
        found = dict(book.plans.beginning_with(led(form, opening), opening, *key, balanced)
                     for form in forms if opening.begins(form))
        chances.update(found)
        return list(found)

    def weight(form):
        return pull * returning(form) + math.log(chances.get(form, 1.0))
    forms = starting([form for form in book.plans.forms.values() if fits_wishes(form, meter, None, repeat)])
    least, found = least_chains(book, forms, counts, verses, wishes, given)
    if not repeat:
        written = starting([unfolded(form) for form in book.plans.forms.values()
                            if form.repeats and fits_wishes(form, meter)])
        fewest, other = least_chains(book, written, counts, verses, wishes, given)
        if fewest < least:
            least, found = fewest, other
    if least == math.inf:
        sizes = {len(sung_order(form)) for form in book.plans.forms.values()}
        if len(counts) not in sizes:
            raise MelodyError(f"Verse: {len(counts)}. Vorlagen gibt es mit {', '.join(map(str, sorted(sizes)))} "
                              f"gesungenen Zeilen.")
        wish = ', '.join(([f"im {meter_name(meter)}-Takt"] if meter else [])
                         + ([f"{'mit' if repeat else 'ohne'} Wiederholung"] if repeat is not None else []))
        raise MelodyError(f"Zu {'.'.join(map(str, counts))} Silben{' ' + wish if wish else ''} gehen "
                          f"{'nach diesem Anfang ' if opening else ''}keine Choralzeilen im Takt zusammen."
                          + (" Lass einen Wunsch weg." if wish else ''))
    if any(verses):
        whole = [Fitting(form, book.chorales[form.chorale], True) for form in forms if form.chorale in book.chorales]
        whole = [(len(fitting.misplaced(verses)), fitting) for fitting in whole if fitting.scheme() == tuple(counts)
                 and all((own.row, own.sung) == (line.row, line.sung) for own, line in zip(fitting.lines, given))]
        fewest = min((wrong for wrong, _ in whole), default=math.inf)
        if fewest <= least:
            whole = [fitting for wrong, fitting in whole if wrong == fewest]
            logs = [math.log(weights[fitting.form.chorale]) + weight(fitting.form)
                    + sum(book.likelihood(words, line.places) + KEYWORD_PULL * carried(wishes, verse, line)
                          for verse, (words, line) in enumerate(zip(verses, fitting.sung_lines())))
                    for fitting in whole]
            if turn:
                whole, logs = in_turn(whole, logs, *turn)
            if whole:
                return dice.choice(whole, softmax(logs))
    form, chain, _ = dice.choice(found, softmax([fit + weight(form) for form, _, fit in found]))
    return Fitting(form, tuple(chain.draw(form, dice)), False)


def returning_as_sung(fitting):
    """Dasselbe Gerüst, in dem eine Zeile nur wiederkehrt, wenn sie denselben Rhythmus und dieselbe Silbenverteilung
    hat."""
    lines = fitting.lines
    return dataclasses.replace(fitting, form=dataclasses.replace(fitting.form, melodies=tuple(
        model if (lines[model].row, lines[model].sung) == (lines[line].row, lines[line].sung) else line
        for line, model in enumerate(fitting.form.melodies))))


def plan_on(fitting, mode, fixed, opening=None, demands=()):
    """Der Bauplan zu einem Text auf seinem Gerüst. fixed: (Grundton, Schlusstöne, Anfangston) wie von
    melody_plan.PlanBook.draw_fixed; demands: wie bei melody_plan.make_plan."""
    (tonic, ends, start), form, lines = fixed, fitting.form, fitting.lines
    given = len(opening.rows) if opening else 0
    return make_plan([line.row for line in lines], ends, start, form.melodies, mode, form.meter, tonic, form.repeats,
                     (form.chorale, *[None] * given, *(line.chorale for line in lines[given:])),
                     sung=tuple(syllable for line in lines for syllable in line.sung),
                     given=opening.heights(tonic) if opening else (), demands=demands)


def text_plan(book, counts, verses, final, mode, dice, meter=None, repeat=None, balanced=False, pull=0.0, reach=0.0,
              wishes=(), turn=None, opening=None):
    """Bauplan zu einer Strophe oder einem Strophenmaß in einer Tonart (Tonklasse, Modus). balanced, pull, reach,
    opening: wie bei melody_plan.composed_plan; wishes, turn: wie bei fittings. Returns: (Plan, Fitting)."""
    found = returning_as_sung(fittings(book, counts, verses, dice, meter, repeat, pull, wishes, turn, opening,
                                       (final, mode), balanced))

    def ruled_out(*fixed):
        return SungText(plan_on(found, mode, fixed, opening), found, {}, wishes).ruled_out()
    fixed = book.plans.draw_fixed(found.form, final, mode, dice, balanced, reach, ruled_out if wishes else None,
                                  opening)
    return plan_on(found, mode, fixed, opening), found


def wished_text_plans(book, counts, verses, final, mode, dice, limits, count, meter=None, repeat=None, balanced=False,
                      pull=0.0, reach=0.0, wishes=(), turn=None, opening=None):
    """`count` Baupläne wie von text_plan, auf demselben Gerüst, auf denen Zeilen Wünsche erfüllen können. limits:
    line_wishes.Limits; ihre Nummern zählen die Verse. Returns: [(Plan, Fitting)]"""
    found = returning_as_sung(fittings(book, counts, verses, dice, meter, repeat, pull, wishes, turn, opening,
                                       (final, mode), balanced))

    def ruled_out(form, demands, fixed):
        own = dataclasses.replace(found, form=form)
        return SungText(plan_on(own, mode, fixed, opening, demands), own, {}, wishes).ruled_out()
    drawn = book.plans.draw_wished(lambda: found.form, limits, final, mode, dice, count, balanced, reach,
                                   ruled_out if wishes else None, opening, verses=True)
    return [(plan_on(own, mode, fixed, opening, demands), own) for own, demands, fixed in
            ((dataclasses.replace(found, form=form), demands, fixed) for form, demands, fixed in drawn)]


# ====== AUSGABE ======

def text_rows(fitting, verses):
    """Die Zeilen 'Text:' zu einer Strophe: ein Wort je Ton, die zweite für den zweiten Durchgang wiederholter Teile."""
    return folded(sung_order(fitting.form), [tokens_on(words, line.sung) for words, line in
                                             zip(verses, fitting.sung_lines())])


def tokens_on(words, sung):
    """Die Silben eines Verses auf den Tönen einer Zeile, die eine tragen: ['Aus', 'mei-', '_', 'nes']."""
    parts = iter([part + ('-' if number + 1 < len(word.syllables) else '')
                  for word in words for number, part in enumerate(word.syllables)])
    return [next(parts) if syllable else '_' for syllable in sung]


def folded(order, lines):
    """Textzeilen aus den Wörtern je gesungener Zeile (tokens_on), eine je Durchgang. order: melody_plan.sung_order"""
    passes, rows = {}, []
    for line, tokens in zip(order, lines):
        passes.setdefault(line, []).append(tokens)
    for number in range(max(map(len, passes.values()))):
        row = [token for _, sung in sorted(passes.items())
               for token in (sung[number] if number < len(sung) else ['_'] * len(sung[0]))]
        while row and row[-1] == '_':
            row.pop()
        rows.append(' '.join(row))
    return rows


def named(verses, places):
    """Wörter an den Stellen (Vers, Wort) als Text, jedes einmal."""
    return ', '.join(f"„{''.join(verses[verse][word].syllables)}“ in Vers {verse + 1}"
                     for verse, word in dict.fromkeys(places))


def other_stanzas(fitting, stanzas):
    """Welche weiteren Strophen auf dieselbe Melodie passen. stanzas: Strophen als Verse von Wörtern, ab der zweiten.
    Returns: [(Nummer der Strophe, None oder der Grund, weshalb sie nicht passt)]."""
    out = []
    for number, verses in enumerate(stanzas, 2):
        reason = unlike(verses, fitting.scheme())
        if not reason and len(wrong := fitting.misplaced(verses)) > MOST_PER_VERSE * len(verses):
            reason = f"{len(wrong)} Betonungen lägen verkehrt: {named(verses, wrong)}"
        out.append((number, reason))
    return out


def unlike(verses, scheme):
    """Worin sich eine Strophe von einem Strophenmaß (Silben je Vers) unterscheidet; None, wenn sie es hat."""
    counts = tuple(syllable_count(words) for words in verses)
    if len(counts) != len(scheme):
        return f"{len(counts)} statt {len(scheme)} Verse"
    verse = next((verse for verse, (a, b) in enumerate(zip(counts, scheme)) if a != b), None)
    return None if verse is None else f"Vers {verse + 1} hat {counts[verse]} statt {scheme[verse]} Silben"
