"""Der Bauplan einer Choralmelodie: alles außer den Tonhöhen, die das Modell zieht.

Ein Plan legt Takt, Zeilen, Rhythmus, Wiederholungszeichen und wiederkehrende Zeilen fest, dazu den
Anfangston, die Schlusstöne der Zeilen und die Lage. melody_model.PitchModel.draw füllt ihn.

Zwei Wege führen zu einem Plan:

  borrowed_plan    das ganze Gerüst eines Chorals, in die verlangte Tonart versetzt.
  composed_plan    ein neues Gerüst. Die Form (Takt, Länge der Zeilen, Töne je Zeile, was wiederkehrt)
                   stammt von einem Choral; jede Zeile bekommt den Rhythmus einer Zeile aus einer anderen
                   Melodiefamilie, die an derselben Stelle im Takt beginnt, gleich lang ist, gleich viele
                   Töne hat und wie sie Töne zwischen den Schlägen hat oder keine. So fängt jede Zeile im
                   Takt dort an, wo die vorige aufhört. Zu 11 % der Zeilen gibt es keine solche; sie
                   behalten den Rhythmus der Vorlage. Schlusstöne und Anfangston kommen aus Tabellen
                   (EndTable).

Als Vorlage taugt nicht jeder Choral (usable): Es fehlen die mit Pausen, mit unregelmäßigen Takten, mit
weniger als vier Zeilen und mit einer Zeile über 16 Schlägen, der dann eine Fermate fehlt.

Schlusstöne der inneren Zeilen. Die Tabelle zählt ihre Höhe nach Lesart, Lage des Grundtons und Stelle
('wiederholung' vor einem Wiederholungszeichen, 'sonst'), jede Stufe geglättet mit der gröberen. Dazu kommen drei
Terme für das Verhältnis zum Schlusston der Zeile davor (END_TERMS): Bach schließt selten zweimal auf demselben
Ton und selten eine Sexte oder mehr entfernt. Was das an unbekannten Familien bringt, steht in
docs/results.md. Der Anfangston hängt ebenso von Lesart und Lage ab; Auftakt und erster
Schluss bringen nichts. Höhen außerhalb der Leiter wiegen in beiden Tabellen zusammen so viel wie in allen
Chorälen (Schlüsse 0,3 %, Anfänge 0). Ohne diese Grenze gäbe die Glättung jeder Höhe etwas, und die mixolydischen
Schlüsse auf der siebten Stufe kämen auch nach Dur, weil beide Modi eine Lesart haben.

Die letzte Zeile hat eine eigene Zählung nach Lesart, ohne Glättung: Sie schließt nur, wo Choräle schließen, in
Dur und Moll fast immer auf dem Grundton, phrygisch auch auf Quinte und Terz. Gleicht sie einer früheren (bei 14 %
der Vorlagen), dann gilt das schon für diese, und sie zählt nicht zu den inneren.

Anfang. Die ersten Zeilen können schon feststehen, mit Rhythmus und Tönen (Opening). Dann kommen nur Formen in Frage,
deren erste Zeilen im Takt ebenso liegen und ebenso lang sind (begun). Von ihnen zählen vor allem die, in denen diese
Zeilen den vorgegebenen auch sonst gleichen (Opening.resembles, UNLIKE), und jede umso mehr, je wahrscheinlicher die
Tabellen den Anfangston und die Schlusstöne machen (PlanBook.chance); ebenso wird die Oktave des Grundtons gezogen. So
ist der Plan einer von denen, die ohne die Vorgabe so begonnen hätten.

Wünsche. Verlangt jemand von Zeilen einen Schlusston, einen höchsten oder tiefsten Ton oder vom Ganzen einen Umfang
(line_wishes.Limits), dann werden Form, Grundton, Schlusstöne und Anfangston WISHED_SETS Mal gezogen, immer nur unter
denen, die passen. Jeder Vorschlag wiegt so viel, wie die Tabellen dem Passenden vorher gegeben hatten, und nach diesen
Gewichten werden einige gezogen (draw_wished, wished_plans). Den Rest der Wünsche erfüllt das Ziehen der Tonhöhen; der
Bauplan sagt ihm, welcher Ton wo liegen darf und welche Höhen vorkommen müssen (Plan.bounds, Plan.reached).

Lage. Die Melodie liegt zwischen C4 und G5, wie Bachs Soprane (LOWEST, HIGHEST). Der Grundton kann dafür in
zwei Oktaven stehen: Welche es wird, zieht der Plan nach der Häufigkeit solcher Grundtöne in den Chorälen.
Schlusstöne außerhalb der Lage kommen nicht vor; ein geliehenes Gerüst, das in der verlangten Tonart nicht
hineinpasst, scheidet aus.
"""

import dataclasses
import functools
import math

import numpy as np

from harmony import key_pitch_classes
from melody_features import SAME_LINE, likeness
from melody_input import Melody, MelodyError, midi_to_token
from melody_model import READINGS, fit_weights, pitch_range
from melody_notes import Tune, bar_length, corpus, line_bounds, make_slots

LOWEST, HIGHEST = 60, 79    # C4 bis G5
MIN_LINES, LONGEST_LINE = 4, 64
END_ALPHA, START_ALPHA = 32.0, 8.0
# Exponent der Schlusstabelle und Gewichte je Abstand zum Schluss davor (in Halbtönen), als log-lineares Modell
# über fünf Teilungen angepasst
END_EXPONENT = 0.76
END_TERMS = ((lambda distance: distance == 0, -0.39), (lambda distance: distance >= 8, -0.75),
             (lambda distance: distance >= 12, -1.55))
# END_EXPONENT ebnet die Tabelle ein: Seltene Stufen kommen zu oft, in Moll die vierte in 10,5 statt 7,3 % der inneren
# Schlüsse. Faktoren je Stufe (PlanBook.balance) holen das zum Teil zurück, 9,3 %. Sie sind mit diesem Zug zur Null
# angepasst; ein schwächerer sagt die Schlüsse unbekannter Familien schlechter vorher
END_BALANCE = 0.05
REGISTERS = (66, 70)        # Lage des Grundtons (MIDI): bis F4, bis A4, darüber
TONIC_SPREAD = 2.0          # so viele Halbtöne streut die Häufigkeit eines Grundtons auf seine Nachbarn
FIXED_SETS = 16             # Vorschläge für die festen Töne, wo eng oder weit beieinanderliegende gesucht sind,
TEXT_SETS = 48              # und höchstens so viele, wo sie Wörtern einer Lesart Platz lassen sollen
WISHED_SETS = 96            # Vorschläge für alles, was feststeht, wenn Zeilen Wünsche erfüllen sollen
UNHEARD = 1e-6              # So wahrscheinlich ist ein vorgegebener Anfangs- oder Schlusston, den kein Choral hat
UNLIKE = 0.3                # Und so viele Familien wiegen zusammen die Formen, deren erste Zeilen den vorgegebenen
                            # nur in der Länge gleichen. Ohne sie ginge ein seltener Anfang immer gleich weiter; mit
                            # mehr kehrt sein Rhythmus zu oft wieder


# ====== GERÜSTE DER CHORÄLE ======

def usable(number, chorales=None):
    """Taugt der Choral als Vorlage (Modulkopf)?"""
    chorales = chorales or corpus()
    tune, bar = chorales.tunes[number], bar_length(chorales.tunes[number].meter)
    if 'R' in chorales.sources[number].split() or len(tune.lines) < MIN_LINES:
        return False
    if any((a.pos + a.length) % bar != b.pos for a, b in zip(tune.slots, tune.slots[1:])):
        return False
    return max(line_length(tune.slots[first:last + 1]) for first, last in line_bounds(tune.slots)) <= LONGEST_LINE


def line_length(slots):
    return sum(slot.length for slot in slots)


@dataclasses.dataclass(frozen=True)
class Form:
    """Takt, Zeilen und Wiederkehr einer Vorlage, ohne ihre Töne."""
    chorale: int            # None: eine eigene Melodie
    meter: tuple
    lines: tuple            # je Zeile (Stelle im Takt, Länge in Sechzehnteln, Zahl der Töne, on_beats)
    rhythms: tuple          # je Zeile die früheste mit demselben Rhythmus bis zum Schlusston (sie selbst,
                            # wenn es keine gibt)
    melodies: tuple         # je Zeile die früheste mit denselben Tönen (sie selbst, wenn es keine gibt)
    repeats: tuple          # wiederholte Teile als (erste, letzte) Zeile

    def places(self):
        """Je Zeile ihre Stelle: 'letzte' (auch für eine frühere, die am Ende wiederkehrt), 'wiederholung' oder
        'sonst'."""
        closing = {last for _, last in self.repeats}
        return ['letzte' if line in (len(self.lines) - 1, self.melodies[-1]) else
                'wiederholung' if line in closing else 'sonst' for line in range(len(self.lines))]


def sung_order(form):
    """Die geschriebenen Zeilen in gesungener Folge: Ein wiederholter Teil kommt zweimal."""
    out, spans = [], {last: first for first, last in form.repeats}
    for line in range(len(form.lines)):
        out.append(line)
        if line in spans:
            out += range(spans[line], line + 1)
    return out


def returning(form):
    """Welcher Anteil der gesungenen Zeilen einer anderen gleicht."""
    lines = [form.melodies[line] for line in sung_order(form)]
    return sum(lines.count(line) > 1 for line in lines) / len(lines)


def rhythm(slots):
    """Rhythmus einer Zeile: (Stelle im Takt, Dauer) je Ton."""
    return tuple((slot.pos, slot.length) for slot in slots)


def on_beats(row):
    """Liegt jeder Ton eines Rhythmus auf einem Schlag?"""
    return all(pos % 4 == 0 for pos, _ in row)


def without_close(row):
    """Ein Rhythmus ohne die Dauer des Schlusstons."""
    return row[:-1] + (row[-1][0],)


def line_shape(row):
    """Was die Form von einer Zeile mit diesem Rhythmus weiß (Form.lines)."""
    return row[0][0], sum(length for _, length in row), len(row), on_beats(row)


def placed(row, start, bar):
    """Derselbe Rhythmus von einer anderen Stelle im Takt an."""
    return tuple(((pos + start - row[0][0]) % bar, length) for pos, length in row)


def same_rhythms(rows):
    """Je Zeile die früheste mit demselben Rhythmus bis zum Schlusston (Form.rhythms)."""
    found = [without_close(row) for row in rows]
    return list(map(found.index, found))


def form_of(number, chorales):
    return tune_form(chorales.tunes[number], number)


def tune_form(tune, chorale=None):
    """Die Form einer Melodie."""
    rows, melodies = [rhythm(tune.slots[first:last + 1]) for first, last in line_bounds(tune.slots)], []
    for line in range(len(rows)):
        melodies.append(next(k for k in range(line + 1) if k == line or (
            len(tune.lines[k]) == len(tune.lines[line]) and tune.lines[k][-1] == tune.lines[line][-1]
            and likeness(tune.lines[k], tune.lines[line]) >= SAME_LINE)))
    return Form(chorale=chorale, meter=tune.meter, melodies=tuple(melodies),
                lines=tuple(map(line_shape, rows)), rhythms=tuple(same_rhythms(rows)),
                repeats=tuple((tune.slots[first].line, tune.slots[last].line) for first, last in tune.repeats))


# ====== EIN VORGEGEBENER ANFANG ======

@dataclasses.dataclass(frozen=True)
class Opening:
    """Die ersten Zeilen einer Melodie, die schon feststehen."""
    meter: tuple
    rows: tuple             # je Zeile ihr Rhythmus (rhythm)
    pitches: tuple          # je Zeile ihre Töne als MIDI-Nummern
    repeats: tuple = ()     # wiederholte Teile, die darin enden, als (erste, letzte) Zeile
    text: tuple = ()        # Textzeilen darunter, ein Wort je Ton,
    closes: tuple = ()      # und die Klänge, die für ihre Schlüsse gewählt sind, beides wie in melody_input.Melody

    @classmethod
    def of(cls, tune, text=(), closes=()):
        """Eine Melodie (Tune) als Anfang."""
        return cls(tune.meter, tuple(rhythm(tune.slots[first:last + 1]) for first, last in line_bounds(tune.slots)),
                   tuple(tuple(tune.tonic + pitch for pitch in line) for line in tune.lines),
                   tuple((tune.slots[first].line, tune.slots[last].line) for first, last in tune.repeats), tuple(text),
                   tuple(map(tuple, closes)))

    @property
    def lines(self):
        """Wie Form.lines."""
        return tuple(map(line_shape, self.rows))

    @property
    def sung(self):
        """Je Zeile, welche Töne eine Silbe tragen; None, wo kein Text steht."""
        words = iter(self.text[0].split() if self.text else ())
        marks = [tuple(next(words, '_') != '_' for _ in row) for row in self.rows]
        return [row if any(row) else None for row in marks]

    @functools.cached_property
    def models(self):
        """Wie Form.melodies, aber nur bei genau gleichen Zeilen."""
        lines = list(zip(self.rows, self.pitches))
        return tuple(map(lines.index, lines))

    def heights(self, tonic):
        """Alle Töne als Höhen über dem Grundton."""
        return tuple(pitch - tonic for line in self.pitches for pitch in line)

    def ends(self, tonic):
        """Die Schlusstöne der Zeilen, ebenso."""
        return [line[-1] - tonic for line in self.pitches]

    def begins(self, form):
        """Hat die Form dieselbe Taktart, mehr Zeilen und in den ersten dieselben Wiederholungszeichen?"""
        return (form.meter == self.meter and len(form.lines) > len(self.rows)
                and tuple(span for span in form.repeats if span[1] < len(self.rows)) == self.repeats)

    def resembles(self, form):
        """Hat die Form ganz ebensolche erste Zeilen, auch nach der Zahl der Töne und danach, was sich darin gleicht?"""
        count = len(self.rows)
        return (form.lines[:count], form.rhythms[:count], form.melodies[:count]) == (
            self.lines, tuple(same_rhythms(self.rows)), self.models)


def begun(form, opening, stretch=False):
    """Die Form mit den Zeilen eines Anfangs (Opening) als ihren ersten; None, wenn sie so nicht beginnen kann: Jede
    fängt dort an derselben Stelle im Takt an und ist gleich lang, mit stretch auch um ganze Takte länger oder kürzer.
    Was in der Form eine dieser Zeilen oder ihren Rhythmus wiederholt, folgt jetzt der vorgegebenen, wo nötig im Takt
    verschoben (placed)."""
    def fits(given, shape):
        apart = given[1] - shape[1]
        return given[0] == shape[0] and (apart == 0 or stretch and apart % bar_length(form.meter) == 0)
    if not opening.begins(form) or not all(map(fits, opening.lines, form.lines)):
        return None
    lines, melodies = list(opening.lines), list(opening.models)
    rhythms = same_rhythms(opening.rows)
    led = set(range(len(lines)))        # Zeilen mit dem Rhythmus einer vorgegebenen
    for line in range(len(lines), len(form.lines)):
        shape, melody, model = form.lines[line], form.melodies[line], form.rhythms[line]
        source = model if melody == line else melody
        if source in led:
            length = shape[1] + lines[source][1] - form.lines[source][1]
            model = rhythms[source]
            if length > sum(length for _, length in opening.rows[model][:-1]):
                shape = shape[0], length, *lines[source][2:]
                melody = line if melody == line else melodies[source]
                led.add(line)
            else:                       # Dem Schlusston bliebe keine Zeit
                melody = model = line
        elif model in led:
            model = line
        lines.append(shape)
        melodies.append(melody)
        rhythms.append(model)
    return dataclasses.replace(form, lines=tuple(lines), melodies=tuple(melodies), rhythms=tuple(rhythms))


def own_close(form):
    """Die Form mit einer letzten Zeile, die keine frühere wiederholt."""
    return dataclasses.replace(form, melodies=(*form.melodies[:-1], len(form.lines) - 1))


# ====== TABELLEN ======

def register(tonic):
    return sum(tonic >= border for border in REGISTERS)


class EndTable:
    """Höhen nach Kontexten von grob nach fein, geglättet wie phrase_endings.EndingTable; leiterfremde wiegen
    zusammen so viel wie in allen Chorälen (Modulkopf)."""

    def __init__(self, heights, alpha):
        self.heights, self.alpha, self.rows = np.array(heights), alpha, {}
        self.weight, self.foreign = 0.0, 0.0

    def in_scale(self, mode):
        return np.isin(self.heights % 12, list(key_pitch_classes(0, mode)))

    def add(self, mode, contexts, height, weight):
        self.weight += weight
        self.foreign += weight * (height % 12 not in key_pitch_classes(0, mode))
        for level, context in enumerate(contexts):
            row = self.rows.setdefault((level, context), np.zeros(len(self.heights)))
            row[height - self.heights[0]] += weight

    def probabilities(self, mode, contexts):
        p = np.full(len(self.heights), 1 / len(self.heights))
        for level, context in enumerate(contexts):
            row = self.rows.get((level, context))
            if row is not None:
                p = (row + self.alpha * p) / (row.sum() + self.alpha)
        own, foreign = self.in_scale(mode), self.foreign / self.weight if self.weight else 0.0
        return np.where(own, (1 - foreign) * p / p[own].sum(), foreign * p / p[~own].sum())


def end_contexts(mode, place, tonic):
    reading = READINGS[mode]
    return reading, (reading, register(tonic)), (reading, register(tonic), place)


def start_contexts(mode, tonic):
    return READINGS[mode], (READINGS[mode], register(tonic))


class PlanBook:
    """Formen, Zeilenrhythmen und Tabellen aus einer Menge von Chorälen (Standard: alle)."""

    def __init__(self, numbers=None, chorales=None):
        self.chorales = chorales = chorales or corpus()
        self.numbers = [number for number in (range(len(chorales.tunes)) if numbers is None else numbers)
                        if usable(number, chorales)]
        self.forms = {number: form_of(number, chorales) for number in self.numbers}
        self.ends, self.starts = (EndTable(pitch_range(chorales), alpha) for alpha in (END_ALPHA, START_ALPHA))
        self.finals = {}    # Lesart -> {Höhe des letzten Schlusstons: Gewicht}
        self.lines = {}     # (Taktart, *Form.lines) -> [(Choral, Rhythmus)]
        self.tonics = {}    # Grundton (MIDI) -> Gewicht
        for number, form in self.forms.items():
            tune, weight = chorales.tunes[number], chorales.weights[number]
            self.tonics[tune.tonic] = self.tonics.get(tune.tonic, 0) + weight
            self.starts.add(tune.mode, start_contexts(tune.mode, tune.tonic), tune.pitches[0], weight)
            for (first, last), line, place in zip(line_bounds(tune.slots), form.lines, form.places()):
                if place == 'letzte':
                    row = self.finals.setdefault(READINGS[tune.mode], {})
                    row[tune.pitches[last]] = row.get(tune.pitches[last], 0) + weight / form.places().count('letzte')
                else:
                    self.ends.add(tune.mode, end_contexts(tune.mode, place, tune.tonic), tune.pitches[last], weight)
                self.lines.setdefault((form.meter, *line), []).append((number, rhythm(tune.slots[first:last + 1])))

    def tonic_options(self, final):
        """[(Grundton als MIDI-Nummer, Gewicht)] einer Tonklasse, soweit er in der Lage liegt."""
        out = []
        for tonic in range(LOWEST, HIGHEST + 1):
            if tonic % 12 == final:
                out.append((tonic, sum(weight * np.exp(-((tonic - other) / TONIC_SPREAD) ** 2 / 2)
                                       for other, weight in self.tonics.items())))
        return out

    def start_shares(self, mode, tonic):
        """Wie oft eine Melodie auf jeder Höhe beginnt."""
        p = self.starts.probabilities(mode, start_contexts(mode, tonic)) * self.inside(tonic)
        return p / p.sum()

    def draw_start(self, mode, tonic, dice):
        """Der Anfangston."""
        return int(self.starts.heights[dice.pick(self.start_shares(mode, tonic))])

    def end_weights(self, mode, place, tonic, before=None):
        """Wie gern eine innere Zeile auf jeder Höhe schließt, nach dem Schlusston der Zeile davor (before)."""
        p = self.ends.probabilities(mode, end_contexts(mode, place, tonic)) ** END_EXPONENT * self.inside(tonic)
        if before is not None:
            p = p * np.exp(sum(weight * term(np.abs(self.ends.heights - before)) for term, weight in END_TERMS))
        return p

    @functools.cached_property
    def balance(self):
        """{Lesart: Faktor je Höhe}: Mit ihnen kommt jede Stufe etwa so oft vor wie in den Vorlagen (END_BALANCE)."""
        rows, heights = {}, self.ends.heights
        degrees = np.array([heights % 12 == degree for degree in range(12)], float)
        for number, form in self.forms.items():
            tune, before = self.chorales.tunes[number], None
            for line, place in enumerate(form.places()):
                end = tune.lines[line][-1]
                if form.melodies[line] == line and place != 'letzte':
                    p = self.end_weights(tune.mode, place, tune.tonic, before)
                    rows.setdefault(READINGS[tune.mode], []).append(
                        (np.vstack([np.log(np.maximum(p / p.sum(), 1e-12)), degrees]), end - heights[0],
                         self.chorales.weights[number]))
                before = end
        out = {}
        for reading, closes in rows.items():
            values = np.array([row for row, _, _ in closes])
            found = fit_weights(values, np.array([row[:, end] for row, end, _ in closes]), [w for *_, w in closes],
                                [1.0] + [0.0] * 12, ridge=[1e9] + [END_BALANCE] * 12)
            out[reading] = np.exp(found[1:] @ degrees)
        return out

    def end_shares(self, mode, place, tonic, before=None, balanced=False):
        """Wie oft eine innere Zeile auf jeder Höhe schließt. balanced: wie bei draw_ends."""
        p = self.end_weights(mode, place, tonic, before)
        if balanced and READINGS[mode] in self.balance:
            p = p * self.balance[READINGS[mode]]
        return p / p.sum()

    def closing_shares(self, place, mode, tonic, before=None, balanced=False):
        """(Höhen, Anteile): Worauf eine Zeile an dieser Stelle (Form.places) schließt, wenn sie keine frühere
        wiederholt. before: der Schlusston der Zeile davor; balanced: wie bei draw_ends."""
        if place != 'letzte':
            return self.ends.heights, self.end_shares(mode, place, tonic, before, balanced)
        row = {height: weight for height, weight in sorted(self.finals[READINGS[mode]].items())
               if tonic + height <= HIGHEST}
        weights = np.array(list(row.values()), float)
        return np.array(list(row)), weights / weights.sum()

    def draw_ends(self, form, mode, tonic, dice, balanced=False, given=()):
        """Die Schlusstöne der Zeilen, einer nach dem anderen. balanced: jede Stufe so oft wie in den Vorlagen. given:
        die der ersten Zeilen, wenn sie schon feststehen."""
        ends = list(given)
        for line, place in list(enumerate(form.places()))[len(ends):]:
            if form.melodies[line] != line:
                ends.append(ends[form.melodies[line]])
                continue
            heights, p = self.closing_shares(place, mode, tonic, ends[-1] if ends else None, balanced)
            ends.append(int(heights[dice.pick(p)]))
        return ends

    def chance(self, form, opening, mode, tonic, balanced=False):
        """Wie wahrscheinlich der Anfangston und die Schlusstöne eines Anfangs (Opening) mit dieser Form und diesem
        Grundton sind. Null ist es nur, wo eine seiner Zeilen als letzte wiederkehrt und so nicht schließen kann, oder
        wo ein Ton außerhalb der Höhen läge, die Choräle haben."""
        low, ends, finals = int(self.ends.heights[0]), opening.ends(tonic), self.finals[READINGS[mode]]
        if not all(0 <= height - low < len(self.ends.heights) for height in opening.heights(tonic)):
            return 0.0
        total = max(self.start_shares(mode, tonic)[opening.heights(tonic)[0] - low], UNHEARD)
        for line, (end, place) in enumerate(zip(ends, form.places())):
            if form.melodies[line] != line:
                continue
            if place == 'letzte':
                total *= finals.get(end, 0) / sum(finals.values())
            else:
                before = ends[line - 1] if line else None
                total *= max(self.end_shares(mode, place, tonic, before, balanced)[end - low], UNHEARD)
        return total

    def tonics_under(self, form, opening, final, mode, balanced=False):
        """Wie tonic_options, aber jeder Grundton wiegt so viel, wie er zu einem Anfang (Opening) passt."""
        return [(tonic, weight * self.chance(form, opening, mode, tonic, balanced))
                for tonic, weight in self.tonic_options(final)]

    def beginning_with(self, form, opening, final, mode, balanced=False):
        """(Form, Gewicht): Wie gut passt sie zu einem Anfang (Opening)? Könnte sie so nicht schließen, weil ihre letzte
        Zeile eine vorgegebene wiederholt, wird diese eine eigene."""
        for form in (form, own_close(form)):
            weight = sum(weight for _, weight in self.tonics_under(form, opening, final, mode, balanced))
            if weight:
                break
        return form, weight

    def draw_fixed(self, form, final, mode, dice, balanced=False, reach=0.0, misses=None, opening=None):
        """Was von den Tonhöhen vorweg feststeht: (Grundton als MIDI-Nummer, Schlusstöne der Zeilen, Anfangston) in
        einer Tonart. balanced: wie bei draw_ends. Zwei Wünsche wählen unter mehreren Vorschlägen: misses sagt zu einem,
        wie viel vom Text er verhindert, und es gelten nur die, die am wenigsten verhindern; reach ist ein Zug zu festen
        Tönen, die weit auseinanderliegen, negativ zu solchen, die eng beieinanderliegen, mit dem Gewicht
        exp(reach * Umfang in Halbtönen). opening: die ersten Zeilen (Opening), wenn sie schon feststehen."""
        options, found = self.tonic_options(final), []
        if opening:
            options = self.tonics_under(form, opening, final, mode, balanced)
        for _ in range(TEXT_SETS if misses else FIXED_SETS if reach else 1):
            tonic = dice.choice([tonic for tonic, _ in options], [weight for _, weight in options])
            ends = self.draw_ends(form, mode, tonic, dice, balanced, opening.ends(tonic) if opening else ())
            found.append((tonic, ends, opening.heights(tonic)[0] if opening else self.draw_start(mode, tonic, dice)))
            if misses and not reach and not misses(*found[-1]):
                return found[-1]
        if misses:
            missed = [misses(*fixed) for fixed in found]
            found = [fixed for fixed, number in zip(found, missed) if number == min(missed)]
        if not reach:
            return found[0]
        return dice.choice(found, [math.exp(reach * (max(start, *ends) - min(start, *ends)))
                                   for _, ends, start in found])

    def draw_within(self, form, demands, final, mode, dice, balanced=False, opening=None):
        """Wie draw_fixed ohne dessen beide Wünsche, aber nur unter Tönen, die demands (je Zeile line_wishes.Demand)
        erlaubt. Returns: (Logarithmus des Gewichts, (Grundton, Schlusstöne, Anfangston)). Das Gewicht ist der Anteil
        des Erlaubten in den Tabellen. Unmet, wenn eine Zeile so nicht schließt oder die erste so nicht beginnt."""
        options = self.tonics_under(form, opening, final, mode, balanced) if opening else self.tonic_options(final)
        tonic, weight = dice.choice([tonic for tonic, _ in options], [weight for _, weight in options]), 0.0
        ends, places = opening.ends(tonic) if opening else [], form.places()
        for line in range(len(ends), len(places)):
            if form.melodies[line] != line:
                ends.append(ends[form.melodies[line]])
                continue
            heights, p = self.closing_shares(places[line], mode, tonic, ends[-1] if ends else None, balanced)
            if demands[line].end is not None and places[line] != 'letzte':
                p = np.maximum(p, UNHEARD)      # Ein verlangter Schlusston darf auch einer sein, den kein Choral hat
            end, log = picked(heights, p * demands[line].closing(heights + tonic), dice)
            if end is None:
                raise Unmet(no_close(line, demands[line], places[line], heights + tonic))
            ends.append(end)
            weight += log
        if opening:
            return weight, (tonic, ends, opening.heights(tonic)[0])
        start, log = picked(self.starts.heights, self.start_shares(mode, tonic)
                            * demands[0].inside(self.starts.heights + tonic), dice)
        if start is None:
            raise Unmet("Zeile 1 kann in diesen Grenzen nicht beginnen.")
        return weight + log, (tonic, ends, start)

    def draw_wished(self, draw_form, limits, final, mode, dice, count, balanced=False, reach=0.0, misses=None,
                    opening=None, verses=False):
        """Was von den Tonhöhen vorweg feststeht, wenn Zeilen Wünsche erfüllen sollen (Modulkopf): `count` Vorschläge
        [(Form, je Zeile line_wishes.Demand, (Grundton, Schlusstöne, Anfangston))]. draw_form: gibt je Vorschlag eine
        Form; limits: line_wishes.Limits, verses wie dort; misses(form, demands, fixed) und die übrigen wie bei
        draw_fixed. Unmet, wenn kein Vorschlag passt."""
        found, reason = [], "Diese Wünsche gehen mit keiner Form zusammen."
        for _ in range(WISHED_SETS):
            settled = limits.settled(draw_form(), opening, verses)
            if settled is None:
                continue
            try:
                weight, fixed = self.draw_within(*settled, final, mode, dice, balanced, opening)
            except Unmet as error:
                reason = str(error)
                continue
            _, ends, start = fixed
            found.append((weight + reach * (max(start, *ends) - min(start, *ends)), (*settled, fixed)))
        if not found:
            raise Unmet(reason)
        if misses:
            missed = [misses(*proposal) for _, proposal in found]
            found = [entry for entry, number in zip(found, missed) if number == min(missed)]
        logs, proposals = np.array([log for log, _ in found]), [proposal for _, proposal in found]
        return [dice.choice(proposals, np.exp(logs - logs.max())) for _ in range(count)]

    def inside(self, tonic):
        """Welche Höhen der Tabellen mit diesem Grundton in der Lage liegen."""
        return (self.ends.heights + tonic >= LOWEST) & (self.ends.heights + tonic <= HIGHEST)

    def draw_rhythms(self, form, dice, given=()):
        """Je Zeile der Form ein Rhythmus aus einer anderen Familie. Zeilen, die in der Vorlage denselben
        Rhythmus haben (bis auf die Dauer des Schlusstons), bekommen auch hier einen gemeinsamen, die übrigen
        verschiedene; ohne Ersatz bleibt der eigene. given: die Rhythmen der ersten Zeilen, wenn sie schon feststehen.
        Returns: (Rhythmus je Zeile, Herkunft je Zeile wie in Plan.origins)."""
        rhythms, origins, used = list(given), [None] * len(given), {self.chorales.family_of[form.chorale]}
        for line, shape in list(enumerate(form.lines))[len(rhythms):]:
            model = form.rhythms[line]
            if model != line:
                before = placed(rhythms[model], shape[0], bar_length(form.meter))
                close = shape[1] - sum(length for _, length in before[:-1])
                if close > 0:
                    rhythms.append(before[:-1] + ((before[-1][0], close),))
                    origins.append(origins[model])
                    continue
            options = self.lines[(form.meter, *shape)]
            own, taken = [option for option in options if option[0] == form.chorale], set(map(without_close, rhythms))
            options = [option for option in options if without_close(option[1]) not in taken] or options
            foreign = [option for option in options
                       if self.chorales.family_of[option[0]] != self.chorales.family_of[form.chorale]]
            fresh = [option for option in foreign if self.chorales.family_of[option[0]] not in used]
            options = fresh or foreign or [option for option in own if option in options] or own
            number, row = dice.choice(options, [self.chorales.weights[option[0]] for option in options])
            used.add(self.chorales.family_of[number])
            rhythms.append(row)
            origins.append(number)
        return rhythms, origins


class Unmet(MelodyError):
    """Auf diesem Bauplan lassen sich die Wünsche an einzelne Zeilen nicht erfüllen, auf einem anderen vielleicht."""


def picked(heights, p, dice):
    """(Höhe, Logarithmus der Summe von p): eine der Höhen, gezogen nach Anteilen p, die zusammen weniger als eins sein
    dürfen; (None, None), wenn alle null sind."""
    total = p.sum()
    return (int(heights[dice.pick(p / total)]), math.log(total)) if total > 0 else (None, None)


def no_close(line, demand, place, tones):
    """Warum eine Zeile (ab 0) nicht schließen kann, wie es verlangt ist (line_wishes.Demand). tones: worauf sie an
    dieser Stelle schließen könnte, als MIDI-Nummern."""
    if place != 'letzte':
        return f"Zeile {line + 1} kann in diesen Grenzen nicht schließen."
    wanted = midi_to_token(demand.end) if demand.end is not None else \
        f"einem Ton zwischen {midi_to_token(demand.low)} und {midi_to_token(demand.high)}"
    names = ' oder '.join(midi_to_token(tone).rstrip('0123456789') for tone in tones)
    return f"Die letzte Zeile schließt in dieser Tonart auf {names}, wie bei den Chorälen, nicht auf {wanted}."


@functools.lru_cache(2)
def plan_book(own_keys=False):
    return PlanBook(chorales=corpus(own_keys))


# ====== PLAN ======

@dataclasses.dataclass(frozen=True)
class Plan:
    """Das Gerüst einer Melodie mit allem, was vor dem Ziehen der Höhen feststeht."""
    slots: tuple
    start: int              # Höhe des ersten Tons
    copied: dict            # Ton -> früherer Ton mit derselben Höhe (wiederkehrende Zeilen)
    mode: str
    meter: tuple
    tonic: int              # MIDI-Nummer der Höhe 0
    repeats: tuple          # wiederholte Teile: (erster Ton, letzter Ton)
    origins: tuple          # Choräle, von denen Form und Rhythmus stammen: (Form, Zeile 1, Zeile 2, ...); None bei
                            # einer vorgegebenen Zeile und denen mit ihrem Rhythmus
    sung: tuple = None      # je Ton: Trägt er eine Silbe? (None: ohne Text)
    given: tuple = ()       # die Höhen der ersten Töne, wenn sie schon feststehen (Opening)
    standing: dict = dataclasses.field(default_factory=dict)    # Ton -> Höhe, wo nur eine Zeile neu ist (new_line.py)
    bounds: tuple = ()      # je Ton die (tiefste, höchste) erlaubte Höhe; leer: Es gilt die Lage
    reached: tuple = ()     # ((Töne, Höhe), ...): Einer dieser Töne hat diese Höhe

    @property
    def low(self):
        return LOWEST - self.tonic

    @property
    def high(self):
        return HIGHEST - self.tonic

    @property
    def asks(self):
        """Verlangt der Bauplan vom Ziehen mehr als die Lage?"""
        return bool(self.standing or self.bounds or self.reached)

    @property
    def new_lines(self):
        """Die Zeilen, in denen nicht alles schon vorher feststand."""
        return sorted({slot.line for note, slot in enumerate(self.slots) if note not in self.standing})

    def free(self):
        """Derselbe Bauplan ohne diese Forderungen."""
        return dataclasses.replace(self, standing={}, bounds=(), reached=())

    def highest(self, note):
        """Die höchste Höhe, die ein Ton haben darf."""
        return self.bounds[note][1] if self.bounds else self.high

    @functools.cached_property
    def fixed(self):
        """Die Töne, deren Höhe schon feststeht, der erste, die Schlusstöne, ein vorgegebener Anfang und was um eine
        neue Zeile steht: {Nummer: Höhe}."""
        return ({0: self.start} | {number: slot.end for number, slot in enumerate(self.slots) if not slot.left}
                | dict(enumerate(self.given)) | self.standing)

    def tune(self, pitches):
        return Tune(slots=self.slots, pitches=tuple(int(pitch) for pitch in pitches), mode=self.mode,
                    meter=self.meter, tonic=self.tonic, repeats=self.repeats)


def make_plan(rows, ends, start, melodies, mode, meter, tonic, repeated, origins, sung=None, given=(), standing=None,
              demands=()):
    """Plan aus den Rhythmen der Zeilen (rows), ihren Schlusstönen, der Wiederkehr (melodies wie in Form)
    und den wiederholten Teilen als (erste, letzte) Zeile. given, standing: wie bei Plan; demands: je Zeile, was sie
    einhalten soll (line_wishes.Demand)"""
    slots = make_slots([[(pos, length, end) for pos, length in row] for row, end in zip(rows, ends)], meter)
    bounds = line_bounds(slots)
    copied = {bounds[line][0] + index: bounds[model][0] + index
              for line, model in enumerate(melodies) if model != line for index in range(len(rows[line]))}
    limits = tuple((demand.low - tonic, demand.high - tonic) for demand, row in zip(demands, rows) for _ in row)
    reached = tuple((tuple(range(first, last + 1)), tone - tonic) for demand, (first, last), line, model in
                    zip(demands, bounds, range(len(rows)), melodies) if model == line for tone in demand.reached)
    return Plan(slots=slots, start=start, copied=copied, mode=mode, meter=meter, tonic=tonic,
                repeats=tuple((bounds[first][0], bounds[last][1]) for first, last in repeated),
                origins=tuple(origins), sung=sung, given=given, standing=standing or {}, bounds=limits, reached=reached)


def borrowed_plan(number, tonic=None, chorales=None):
    """Das Gerüst eines Chorals, mit dem Grundton auf der MIDI-Nummer `tonic` (Standard: wo er bei ihm liegt)."""
    chorales = chorales or corpus()
    tune, form = chorales.tunes[number], form_of(number, chorales)
    rows = [rhythm(tune.slots[first:last + 1]) for first, last in line_bounds(tune.slots)]
    return make_plan(rows, [line[-1] for line in tune.lines], tune.pitches[0], form.melodies, tune.mode, tune.meter,
                     tune.tonic if tonic is None else tonic, form.repeats, (number,) * (1 + len(rows)))


def borrowed_tonics(number, final, chorales=None):
    """Die Grundtöne einer Tonklasse, mit denen der Choral in der Lage bleibt, der nächstgelegene zuerst."""
    tune = (chorales or corpus()).tunes[number]
    low, high = min(tune.pitches), max(tune.pitches)
    return sorted((tonic for tonic in range(LOWEST - low, HIGHEST - high + 1) if tonic % 12 == final),
                  key=lambda tonic: abs(tonic - tune.tonic))


# ====== WÜNSCHE ======

def meter_name(meter):
    return f"{meter[0]}/{meter[1]}"


def fits_wishes(form, meter=None, lines=None, repeat=None):
    return ((meter is None or form.meter == meter) and (lines is None or len(form.lines) == lines)
            and (repeat is None or bool(form.repeats) == repeat))


def resized(form, lines):
    """Die Form mit einer anderen Zahl von Zeilen: Hinter dem wiederholten Teil und vor der letzten Zeile
    fallen Zeilen weg oder kommen Kopien hinzu, soweit sie volle Takte lang sind. None, wenn es nicht geht."""
    first = max((last for _, last in form.repeats), default=0) + 1
    order, bar = list(range(len(form.lines))), bar_length(form.meter)
    while len(order) != lines:
        movable = [place for place in range(first, len(order) - 1) if form.lines[order[place]][1] % bar == 0]
        if not movable:
            return None
        if len(order) > lines:
            del order[movable[-1]]
        else:
            order.insert(movable[-1], order[movable[-1]])
    place = {}
    for new, old in enumerate(order):
        place.setdefault(old, new)

    def moved(models):
        out = []
        for new, old in enumerate(order):
            model = place.get(models[old], new) if place[old] == new else new
            out.append(model if model < new else new)
        return tuple(out)
    return dataclasses.replace(form, lines=tuple(form.lines[old] for old in order), rhythms=moved(form.rhythms),
                               melodies=moved(form.melodies),
                               repeats=tuple((place[a], place[b]) for a, b in form.repeats))


def with_repeat(form, wanted):
    """Die Form mit Wiederholungszeichen um die ersten beiden Zeilen oder ohne Zeichen; None, wenn der
    wiederholte Teil nicht dort im Takt endete, wo er beginnt."""
    if not wanted:
        return dataclasses.replace(form, repeats=())
    first, second = form.lines[:2]
    if (first[1] + second[1]) % bar_length(form.meter):
        return None
    alone = tuple(line if model < 2 <= line else model for line, model in enumerate(form.melodies))
    return dataclasses.replace(form, repeats=((0, 1),), melodies=alone)


def check_meter(book, meter):
    """MelodyError, wenn keine Vorlage diese Taktart hat."""
    found = [form.meter for form in book.forms.values()]
    meters = sorted(set(found), key=lambda m: -found.count(m))
    if meter not in meters:
        raise MelodyError(f"Im {meter_name(meter)}-Takt gibt es unter den Chorälen keine Vorlage. Es gibt "
                          f"{' und '.join(map(meter_name, meters))}.")


def matching_forms(book, meter=None, lines=None, repeat=None, opening=None):
    """Die Vorlagen, die alle Wünsche erfüllen; gibt es keine, dann abgewandelte (resized, with_repeat). opening: ein
    Anfang (Opening), mit dem sie beginnen sollen. MelodyError, wenn sich ein Wunsch auch so nicht erfüllen lässt."""
    forms = list(book.forms.values())
    if meter is not None:
        check_meter(book, meter)
    longest = max(len(form.lines) for form in forms)
    if lines is not None and not MIN_LINES <= lines <= longest:
        raise MelodyError(f"{lines} Zeilen: Die Vorlagen haben {MIN_LINES} bis {longest} Zeilen; ein wiederholter "
                          f"Teil zählt einmal.")
    if opening and not beginning(forms, opening):
        raise MelodyError(no_beginning(forms, opening))
    found = beginning([form for form in forms if fits_wishes(form, meter, lines, repeat)], opening)
    if found:
        return found
    near = [form for form in forms if meter is None or form.meter == meter]
    if repeat is not None:
        same = [form for form in near if bool(form.repeats) == repeat]
        near = same or [form for form in (with_repeat(form, repeat) for form in near) if form]
    if lines is not None:
        near = [form for form in (resized(form, lines) for form in near) if form]
    near = beginning(near, opening)
    if not near:
        raise MelodyError("Zu diesen Wünschen (Taktart, Zeilen, Wiederholung) lässt sich aus den Chorälen keine Form "
                          "bilden. Lass einen davon weg.")
    return near


def beginning(forms, opening):
    """Die Formen mit diesem Anfang (begun), mit anderer Länge nur, wenn es sonst keine gibt; ohne Anfang alle."""
    for stretch in (False, True) if opening else ():
        found = [form for form in (begun(form, opening, stretch) for form in forms) if form]
        if found:
            return found
    return [] if opening else forms


def no_beginning(forms, opening):
    """Was zu sagen ist, wenn keine dieser Vorlagen so beginnt, und welcher Schlusston der letzten Zeile es änderte."""
    def beats(steps):
        return f"{steps / 4:g}".replace('.', ',')

    def lasting(steps):
        return "einen Schlag" if steps == 4 else f"{beats(steps)} Schläge"
    count, bar, (*row, (pos, length)) = len(opening.rows), bar_length(opening.meter), opening.rows[-1]
    others = [other for other in range(2, 17, 2) if other != length and beginning(
        forms, dataclasses.replace(opening, rows=(*opening.rows[:-1], (*row, (pos, other)))))]
    if others:
        nearest = min(others, key=lambda other: abs(other - length))
        advice = f"Es passt, wenn der letzte Ton {lasting(nearest)} dauert, nicht {lasting(length)}."
    else:
        advice = f"Vielleicht passt es mit {'einer Zeile weniger' if count > 1 else 'einem anderen Auftakt'}."
    return (f"So beginnt keiner der Choräle, die als Vorlage taugen: im {meter_name(opening.meter)}-Takt auf Schlag "
            f"{beats(4 + opening.rows[0][0][0])}, und nach {f'{count} Zeilen' if count > 1 else 'einer Zeile'} ginge "
            f"es auf Schlag {beats(4 + (pos + length) % bar)} weiter. {advice}")


def weighted_forms(book, final, mode, meter=None, lines=None, repeat=None, balanced=False, pull=0.0, opening=None):
    """(Formen, Gewichte) zu den Wünschen; die Angaben wie bei composed_plan."""
    forms = matching_forms(book, meter, lines, repeat, opening)
    weights = [book.chorales.weights[form.chorale] for form in forms]
    if opening:
        others = UNLIKE / sum(weights)
        weights = [weight * (others + opening.resembles(book.forms[form.chorale]))
                   for form, weight in zip(forms, weights)]
        forms, chances = zip(*(book.beginning_with(form, opening, final, mode, balanced) for form in forms))
        weights = [weight * chance for weight, chance in zip(weights, chances)]
    return forms, [weight * math.exp(pull * returning(form)) for form, weight in zip(forms, weights)]


def composed_plan(book, final, mode, dice, meter=None, lines=None, repeat=None, balanced=False, pull=0.0, reach=0.0,
                  opening=None):
    """Ein neues Gerüst in der Tonart (Tonklasse, Modus), auf Wunsch mit Taktart, Zahl der Zeilen und mit
    (True) oder ohne (False) Wiederholungszeichen. balanced, reach: PlanBook.draw_fixed. pull: Eine Form wiegt um den
    Faktor exp(pull * returning) mehr. opening: die ersten Zeilen (Opening), wenn sie schon feststehen."""
    form = dice.choice(*weighted_forms(book, final, mode, meter, lines, repeat, balanced, pull, opening))
    rows, origins = book.draw_rhythms(form, dice, opening.rows if opening else ())
    tonic, ends, start = book.draw_fixed(form, final, mode, dice, balanced, reach, opening=opening)
    return make_plan(rows, ends, start, form.melodies, mode, form.meter, tonic, form.repeats, (form.chorale, *origins),
                     given=opening.heights(tonic) if opening else ())


def wished_plans(book, final, mode, dice, limits, count, meter=None, lines=None, repeat=None, balanced=False, pull=0.0,
                 reach=0.0, opening=None):
    """`count` Gerüste wie von composed_plan, auf denen Zeilen Wünsche erfüllen können (line_wishes.Limits)."""
    forms, weights = weighted_forms(book, final, mode, meter, lines, repeat, balanced, pull, opening)
    long = [len(form.lines) >= limits.last for form in forms]
    if not any(long):
        raise MelodyError(f"Zeile {limits.last}: Die Melodie hätte höchstens {max(len(form.lines) for form in forms)} "
                          f"Zeilen; ein wiederholter Teil zählt einmal.")
    weights, out = np.array(weights) * long, []
    for form, demands, (tonic, ends, start) in book.draw_wished(
            lambda: dice.choice(forms, weights), limits, final, mode, dice, count, balanced, reach, opening=opening):
        rows, origins = book.draw_rhythms(form, dice, opening.rows if opening else ())
        out.append(make_plan(rows, ends, start, form.melodies, mode, form.meter, tonic, form.repeats,
                             (form.chorale, *origins), given=opening.heights(tonic) if opening else (),
                             demands=demands))
    return out


# ====== AUSGABE ======

def tune_melody(tune, **heading):
    """Eine Melodie ohne Pausen als melody_input.Melody; heading: title, author, text."""
    bar, steps, bars = bar_length(tune.meter), [], set()
    for slot, pitch in zip(tune.slots, tune.pitches):
        bars |= {len(steps) + step for step in range(slot.length) if (slot.pos + step) % bar == 0}
        steps += [midi_to_token(tune.tonic + pitch) + ('' if slot.left else '^')] + ['_'] * (slot.length - 1)
    return Melody(steps=steps, bars=bars - {0}, meter=meter_name(tune.meter), key=(tune.tonic % 12, tune.mode),
                  key_origin='Datei', repeats=[list(span) for span in tune.repeats], **heading)
