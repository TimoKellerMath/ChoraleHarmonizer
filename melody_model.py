"""Das Tonhöhenmodell: Welche Höhe hat der nächste Ton einer Choralmelodie?

Gegeben ist das Gerüst (melody_notes.py: je Ton Zeile, Stelle im Takt und Dauer, dazu der Schlusston
jeder Zeile), gefragt ist nach allen übrigen Höhen, eine nach der anderen. Die Antwort ist ein
log-lineares Modell: ein Produkt von Verteilungen (VOICES) mit Exponenten, dazu wenige Korrekturterme.

  Netz         ein Transformer. Seine ersten Schichten lesen das Gerüst der ganzen Melodie, auch was noch
               kommt; die übrigen lesen die schon gewählten Töne, jeden mit seinem Platz im Gerüst. Die
               Aufmerksamkeit weiß, wie weit zwei Töne auseinanderliegen und ob sie an derselben Stelle
               ihrer Zeile oder ihres Taktes stehen (relations). Mehrere Netze mit verschiedenen
               Startwerten, gemittelt über die Logarithmen ihrer Verteilungen.
  Zählmodell   drei Sichten auf den nächsten Ton (VIEWS): das Intervall nach den Intervallen davor, die
               Stufe nach dem Ton davor und dem Schlag, der Abstand zum Schlusston der Zeile nach Schlag
               und Notenwerten. Jede glättet wie phrase_endings.EndingTable: Die feinere Zählung erbt von
               der gröberen, die so viel zählt wie ALPHA Beobachtungen.
  Gedächtnis   zählt nur in der laufenden Melodie, was dort auf denselben und auf dieselben beiden
               Töne folgte (das „short-term model" bei Conklin und Witten, Multiple viewpoint systems
               for music prediction, Journal of New Music Research 24, 1995).
  Terme        Ein Produkt von Verteilungen ist spitzer als jede einzelne und bevorzugt deshalb, was
               alle für wahrscheinlich halten, hier die Sekunde. TERMS gleicht das aus: innerhalb der
               Zeile je ein Gewicht für Tonwiederholung, Terz und Sprung, eines für eine neue Höhe,
               solange die Zeile höchstens drei hat, und eines für das Pendeln (a b a b). Zwei gelten
               dem, was das Netz an fremden Tönen zu oft erwartet: allen in phrygischen Melodien und
               überall dem chromatischen Halbton (f fis in C-Dur), auch dem in den Schlusston. Eines
               gilt Sprüngen an Achteln, wo die Melodie wenige Achtel hat, und eines der oberen
               Wechselnote (c d c, das d als Achtel zwischen den Schlägen), die es in den Chorälen
               kaum gibt. Eines gilt der Tonwiederholung je nach Notenwerten: Zwei Achtel auf einem
               Schlag wiederholen sich fast nie, eine Achtel vor dem Schlusston nimmt ihn meist vorweg
               (REPEATS). Drei halten die Melodie bei ihrer Machart (Habits).
  Tonvorrat    nur dorisch und mixolydisch: Netz und Zählmodell lesen sie als Moll und Dur (READINGS),
               weil es dafür nur sechs und fünf Choräle gibt. Ein Faktor je Tonklasse, ihr Anteil in den
               Chorälen dieses Modus gegen den der Lesart, holt die dorische Sexte und die mixolydische
               Septime zurück.

Die Exponenten hängen von der Stelle in der Zeile ab (PLACES). Alle Gewichte sind an den Vorhersagen der
Kreuzprobe angepasst, also an Melodiefamilien, die Netz und Zählung nicht kannten (fit_weights;
train_melody_model.py). Was jede Zutat bringt, steht in docs/results.md.

Gerechnet wird in NumPy mit doppelter Genauigkeit; torch braucht nur das Training. Gezogen wird mit
Zufallszahlen aus den Rohwerten von PCG64 (Dice): Dieser Strom liegt über Versionen von NumPy hinweg
fest, und so gibt derselbe Seed auf jedem Rechner dieselbe Melodie.

Das Verzeichnis eines Modells (config.MELODY_MODEL_DIR) enthält network.npz mit den Netzen und
model.json mit den Gewichten der Mischung, denen der Auswahl (melody_selection.py) und der Herkunft. Das
Zählmodell steht nicht darin: Es entsteht beim Laden aus der Datendatei.
"""

import functools
import json
from pathlib import Path

import numpy as np

import config as C
from harmony import MODES, key_pitch_classes, key_signature, spell_pitch_class
from melody_notes import OFF_BEAT, corpus

ALPHA = 8.0             # so viele Beobachtungen wiegt die gröbere Zählung
START = 99              # „kein Ton davor"
REACH, LINES = 96, 5    # Transformer: so viele Töne und (relations) Zeilen weit unterscheidet die Aufmerksamkeit
READINGS = {'major': 0, 'mixolydian': 0, 'minor': 1, 'dorian': 1, 'phrygian': 2}
MODE_PRIOR = 50.0       # Tonvorrat der Kirchentonarten: so viele Töne wiegt die Lesart
MODE_EXPONENT = 0.5     # und so stark geht der Faktor ein (mit 0,3, 0,7 und 1 schlechter vorhergesagt)
# Dieser Exponent sagt den nächsten Ton am besten vorher, aber die erfundenen Melodien haben dann zu selten den Ton, der
# ihren Modus von Moll oder Dur unterscheidet (MODAL_TONES, in Halbtönen über dem Grundton). Gegen den anderen Ton
# derselben Stufe steht er, wo er vorkommt, in 80 (dorisch) und 65 % (mixolydisch), mit diesem Exponenten in 85 und 76 %,
# in den Chorälen in 91 und 72 %. Mit 1 sind es 88 und 84 %. Gemessen an je 48 Bauplänen, die Choräle sind je fünf Familien
MODAL_EXPONENT = 0.75
MODAL_TONES = {'dorian': 9, 'mixolydian': 10}


# ====== WAS DAS MODELL VOM VERLAUF SIEHT ======

def step(a, b):
    """Intervall von b nach a; START, wo es einen der Töne nicht gibt."""
    return START if b == START or a == START else a - b


def place(slot, reading):
    """(Lesart, erster Ton einer Zeile?): Nach einem Zeilenschluss setzt die Melodie neu an."""
    return reading, slot.index == 0


def rhythm(slot):
    """Schlag, Dauer und die des Tons danach."""
    return slot.beat, slot.length, slot.after


def pitch_range(chorales=None):
    """Alle Höhen, die in den Chorälen vorkommen, lückenlos."""
    values = [pitch for tune in (chorales or corpus()).tunes for pitch in tune.pitches]
    return tuple(range(min(values), max(values) + 1))


# ====== ZÄHLMODELL ======

# Je Sicht der Ton, von dem aus sie die Höhe misst (None: der Grundton), und die Kontexte von grob nach
# fein. s: Slot, r: Lesart, a, b, c: die drei Höhen davor, jüngste zuerst.
VIEWS = {
    'Intervall': (lambda s, a: a, (
        lambda s, r, a, b, c: s.index == 0,
        lambda s, r, a, b, c: (s.index == 0, step(a, b)),
        lambda s, r, a, b, c: (s.index == 0, step(a, b), step(b, c)),
        lambda s, r, a, b, c: (s.index == 0, step(a, b), step(b, c), min(s.left, 4)))),
    'Schlag': (None, (
        lambda s, r, a, b, c: place(s, r),
        lambda s, r, a, b, c: (place(s, r), a),
        lambda s, r, a, b, c: (place(s, r), a, s.beat, s.before),
        lambda s, r, a, b, c: (place(s, r), a, s.beat, s.before, step(a, b)))),
    'Abstand': (lambda s, a: s.end, (
        lambda s, r, a, b, c: (s.index == 0, min(s.left, 6)),
        lambda s, r, a, b, c: (s.index == 0, min(s.left, 6), rhythm(s)),
        lambda s, r, a, b, c: (s.index == 0, min(s.left, 6), rhythm(s), step(a, s.end)),
        lambda s, r, a, b, c: (s.index == 0, min(s.left, 6), rhythm(s), step(a, s.end), step(a, b)))),
}


# Wiederholt ein Ton den vor ihm? Kontexte von grob nach fein, s: der spätere der beiden. Schlusstöne zählen für sich.
REPEATS = (lambda s: not s.left, lambda s: (not s.left, s.beat), lambda s: (not s.left, s.beat, s.before, s.length))

VOICES = ('Netz', *VIEWS, 'Gedächtnis')
PLACES = ('Zeilenanfang', 'vorletzter Ton', 'drittletzter Ton', 'innen')
TERMS = ('Tonwiederholung', 'Terz', 'Sprung', 'neue Höhe nach höchstens drei', 'Pendeln', 'phrygisch: leiterfremd',
         'chromatischer Halbton', 'Achtelsprung bei wenigen Achteln', 'obere Wechselnote in Achteln',
         'Tonwiederholung nach Notenwerten',                                                                # REPEATS
         'Schrittart wie bisher', 'Schritt in den Schluss wie bisher', 'leiterfremde Töne wie bisher')      # Habits
FEW_EIGHTHS = 24        # weniger Schritte an Achteln sind Verzierung: Dann springen Choräle dort in unter 1 % der Fälle
                        # um eine Quarte oder mehr, sonst in 3 bis 4 %
HABITS = 64.0, 4.0, 8.0     # die letzten drei Terme: so viele Beobachtungen wiegt der Anteil in allen Chorälen


class CountModel:
    """Die Sichten in VIEWS und die Tonwiederholungen (REPEATS), gezählt an gewichteten Melodien."""

    def __init__(self, tunes, weights, pitches):
        self.pitches = np.array(pitches)
        size = len(pitches)
        self.spans = np.arange(1 - size, size)
        self.rows = {view: [{} for _ in levels] for view, (_, levels) in VIEWS.items()}
        tables = {view: [[] for _ in levels] for view, (_, levels) in VIEWS.items()}
        for tune, weight in zip(tunes, weights):
            reading, past = READINGS[tune.mode], (START,) * 3 + tune.pitches
            for number, slot in enumerate(tune.slots):
                c, b, a = past[number:number + 3]
                for view, (reference, levels) in VIEWS.items():
                    origin = 0 if reference is None else reference(slot, a)
                    if not slot.left or origin == START:
                        continue
                    column = tune.pitches[number] - origin - (pitches[0] if reference is None else 1 - size)
                    width = size if reference is None else 2 * size - 1
                    for known, table, context in zip(self.rows[view], tables[view], levels):
                        row = known.setdefault(context(slot, reading, a, b, c), len(table))
                        if row == len(table):
                            table.append(np.zeros(width))
                        table[row][column] += weight
        # Zeile 0 jeder Tabelle ist leer: der Kontext, den die Zählung nicht kennt
        self.tables = {view: [np.vstack([np.zeros((1, table[0].size)), table]) for table in levels]
                       for view, levels in tables.items()}
        self.totals = {view: [table.sum(1, keepdims=True) for table in levels] for view, levels in self.tables.items()}
        self.repeats = {}
        for tune, weight in zip(tunes, weights):
            for slot, a, b in zip(tune.slots[1:], tune.pitches, tune.pitches[1:]):
                for context in REPEATS if slot.index else ():
                    self.repeats.setdefault(context(slot), np.zeros(2))[int(a == b)] += weight

    def log_views(self, slot, reading, past):
        """past: (Verläufe, 3) Höhen davor, jüngste zuerst. Returns (Verläufe, Sichten, Höhen)."""
        distinct, back = np.unique(past, axis=0, return_inverse=True)
        histories = [tuple(row) for row in distinct.tolist()]
        out = np.empty((len(histories), len(VIEWS), len(self.pitches)))
        for number, (view, (reference, levels)) in enumerate(VIEWS.items()):
            p = np.full((len(histories), self.tables[view][0].shape[1]), 1 / self.tables[view][0].shape[1])
            for known, table, total, context in zip(self.rows[view], self.tables[view], self.totals[view], levels):
                rows = [known.get(context(slot, reading, *history), -1) + 1 for history in histories]
                p = (table[rows] + ALPHA * p) / (total[rows] + ALPHA)
            if reference is not None:
                origins = np.array([reference(slot, history[0]) for history in histories])
                blind = origins == START         # vor dem ersten Ton sagt diese Sicht nichts
                columns = self.pitches[None, :] - np.where(blind, self.pitches[0], origins)[:, None]
                p = np.take_along_axis(p, columns - self.spans[0], axis=1)
                p[blind] = 1.0
                p /= p.sum(1, keepdims=True)
            out[:, number] = np.log(p)
        return out[back.reshape(-1)]

    def repeat_ratio(self, slot):
        """(neue Höhe, dieselbe wie davor): Logarithmus, wie viel häufiger sie an diesem Ton ist als überhaupt."""
        rows = [self.repeats.get(context(slot), np.zeros(2)) for context in REPEATS]
        p = usual = (rows[0] + 1e-3) / (rows[0] + 1e-3).sum()
        for row in rows[1:]:
            p = (row + ALPHA * p) / (row.sum() + ALPHA)
        return np.log(p / usual)

    def log_repeats(self, slot, after, a):
        """(Verläufe, Höhen): Tonwiederholung nach Notenwerten, gegen den Ton davor (Höhen a) und am vorletzten
        Ton auch gegen den Schlusston (Slot after)."""
        out = np.zeros((len(a), len(self.pitches)))
        if slot.index:
            out += self.repeat_ratio(slot)[(self.pitches[None] == a[:, None]).astype(int)]
        if slot.left == 1:
            out += self.repeat_ratio(after)[(self.pitches == slot.end).astype(int)]
        return out


def mode_factors(tunes, weights, pitches, exponent=MODE_EXPONENT):
    """{Kirchentonart ohne eigene Lesart: Logarithmus des Faktors je Höhe} (Tonvorrat, siehe Modulkopf)."""
    shares = {mode: np.zeros(12) for mode in MODES}
    for tune, weight in zip(tunes, weights):
        np.add.at(shares[tune.mode], np.array(tune.pitches) % 12, weight)
    out = {}
    for mode, reading in (('dorian', 'minor'), ('mixolydian', 'major')):
        usual = (shares[reading] + 1) / (shares[reading] + 1).sum()
        own = (shares[mode] + MODE_PRIOR * usual) / (shares[mode].sum() + MODE_PRIOR)
        out[mode] = exponent * np.log(own / usual)[np.array(pitches) % 12]
    return out


# ====== NETZ ======

class Encoder:
    """Gerüst und Verlauf -> die Nummern, die das Netz in seinen Einbettungstabellen nachschlägt."""

    MOVING = ('prev', 'step', 'above')
    FIXED = ('end', 'reading', 'left', 'last', 'pos', 'meter', 'before', 'index', 'length', 'after')
    PLACES = ('line', 'index', 'left', 'pos')       # woraus relations das Verhältnis zweier Töne bestimmt

    def __init__(self, pitches, meters, lengths):
        """meters, lengths: die Taktarten und Tondauern der Choräle. Eine andere Dauer zählt wie die
        nächstgelegene, eine andere Taktart hat eine eigene Nummer, die das Training nicht belegt."""
        self.low, self.size = pitches[0], len(pitches)
        self.meters, self.lengths = [tuple(meter) for meter in meters], np.array([0, *lengths])
        self.sizes = {'prev': self.size + 1, 'step': 26, 'above': 26, 'end': self.size, 'reading': 3, 'left': 10,
                      'last': 2, 'pos': 25, 'meter': len(self.meters) + 1, 'before': len(self.lengths), 'index': 3,
                      'length': len(self.lengths), 'after': len(self.lengths)}

    @classmethod
    def for_corpus(cls):
        tunes = corpus().tunes
        return cls(pitch_range(), sorted({tune.meter for tune in tunes}),
                   sorted({slot.length for tune in tunes for slot in tune.slots}))

    def duration(self, length):
        return int(np.abs(self.lengths - length).argmin())

    def fixed(self, slots, mode, meter):
        """(Töne, FIXED): was vor den Höhen feststeht."""
        number = self.meters.index(meter) if meter in self.meters else len(self.meters)
        return np.array([[slot.end - self.low, READINGS[mode], min(slot.left, 9), int(slot.last), min(slot.pos, 24),
                          number, self.duration(slot.before), min(slot.index, 2), self.duration(slot.length),
                          self.duration(slot.after)] for slot in slots])

    @staticmethod
    def places(slots):
        """(Töne, PLACES). Zeilen zählen ab 1."""
        return np.array([[slot.line + 1, slot.index, slot.left, slot.pos] for slot in slots])

    def moving(self, slot, a, b):
        """(Verläufe, MOVING) aus den beiden Höhen davor (Felder; START: keine)."""
        return np.stack([np.where(a == START, 0, a - self.low + 1),
                         np.where((a == START) | (b == START), 0, 13 + np.clip(a - b, -12, 12)),
                         np.where(a == START, 0, 13 + np.clip(a - slot.end, -12, 12))], axis=1)


def relations(places):
    """(…, Töne, Töne): Wie der Platz des ersten Tons zu dem des zweiten steht, als Nummer ab 1 aus dem Abstand
    ihrer Zeilen und daraus, ob sie von vorn, von hinten und im Takt an derselben Stelle stehen. places:
    (…, Töne, PLACES) aus Encoder.places, als Feld von NumPy oder von torch."""
    line, index, left, pos = (places[..., column] for column in range(len(Encoder.PLACES)))
    apart = abs(line[..., :, None] - line[..., None, :]).clip(max=LINES - 1)
    index, left, pos = (row[..., :, None] == row[..., None, :] for row in (index, left, pos))
    return 1 + 8 * apart + 4 * index + 2 * left + pos


def log_softmax(x):
    x = x - x.max(-1, keepdims=True)
    return x - np.log(np.exp(x).sum(-1, keepdims=True))


class Networks:
    """Mehrere Transformer gleicher Bauart, zugleich gerechnet. Die Gewichte schreibt train_melody_model.py
    unter den Namen, die sie in torch haben; ihre erste Achse zählt die Netze. Die Schichten sind die von
    torch.nn.TransformerEncoderLayer (norm_first, relu), dazu zwei Tabellen für die Aufmerksamkeit: je Kopf
    ein Zuschlag nach dem Abstand zweier Töne und einer nach dem Verhältnis ihrer Plätze (relations).

    Die Bewertung einer Höhe ist die Summe dreier Anteile: der Höhe selbst, ihres Abstands vom vorigen Ton und
    ihres Abstands vom Schlusston."""

    def __init__(self, arrays, encoder):
        w = {name: np.asarray(array, dtype=np.float64) for name, array in arrays.items()}
        self.encoder, self.size = encoder, encoder.size
        self.moving, self.frame = self.tables(w, 'moving'), self.tables(w, 'frame')
        self.ahead, self.along = ([self.layer(w, f'{part}.{number}.') for number in
                                   range(sum(name.startswith(part) and name.endswith('norm1.weight') for name in w))]
                                  for part in ('ahead', 'along'))
        self.before, self.norm, self.out = (self.linear(w, 'before.'), self.scale(w, 'norm.'), self.linear(w, 'out.'))
        self.count, _, self.width = self.before[1].shape
        _, distances, self.heads = self.along[0]['distance'].shape
        self.reach = distances // 2

    @staticmethod
    def tables(w, part):
        """Je Eingabe eine Tabelle (Netze, Nummern, Breite); die Zusammenführung ist schon eingerechnet."""
        out, start, join = [], 0, w[f'{part}.join.weight']
        while (name := f'{part}.tables.{len(out)}.weight') in w:
            table = w[name]
            out.append(table @ join[:, :, start:start + table.shape[2]].transpose(0, 2, 1))
            start += table.shape[2]
        out[0] = out[0] + w[f'{part}.join.bias'][:, None]
        return out

    @staticmethod
    def linear(w, name):
        return w[name + 'weight'].transpose(0, 2, 1), w[name + 'bias'][:, None]

    @staticmethod
    def scale(w, name):
        return w[name + 'weight'][:, None], w[name + 'bias'][:, None]

    def layer(self, w, name):
        return {'norm1': self.scale(w, name + 'norm1.'), 'norm2': self.scale(w, name + 'norm2.'),
                'asks': self.linear(w, name + 'self_attn.in_proj_'),
                'gives': self.linear(w, name + 'self_attn.out_proj.'),
                'widens': self.linear(w, name + 'linear1.'), 'narrows': self.linear(w, name + 'linear2.'),
                'distance': w[name + 'distance.weight'], 'relation': w[name + 'relation.weight']}

    @staticmethod
    def apply(table, x):
        return x @ table[0] + table[1]

    @staticmethod
    def normed(table, x):
        x = x - x.mean(-1, keepdims=True)
        return x / np.sqrt((x * x).mean(-1, keepdims=True) + 1e-5) * table[0] + table[1]

    def heads_of(self, layer, x):
        """Frage, Schlüssel und Wert: je (Netze, Zeilen von x, Köpfe, Breite eines Kopfes)."""
        asked = self.apply(layer['asks'], self.normed(layer['norm1'], x))
        return (part.reshape(*x.shape[:2], self.heads, -1) for part in np.split(asked, 3, axis=-1))

    @staticmethod
    def attend(asks, keys, values, bias):
        """asks: (…, Breite); keys, values: (…, Töne, Breite); bias: (…, Töne)."""
        score = (keys @ asks[..., None])[..., 0] / np.sqrt(asks.shape[-1]) + bias
        score = np.exp(score - score.max(-1, keepdims=True))
        return ((score / score.sum(-1, keepdims=True))[..., None, :] @ values)[..., 0, :]

    def finish(self, layer, x, heard):
        """Der Rest einer Schicht nach der Aufmerksamkeit."""
        x = x + self.apply(layer['gives'], heard.reshape(x.shape))
        wide = np.maximum(self.apply(layer['widens'], self.normed(layer['norm2'], x)), 0)
        return x + self.apply(layer['narrows'], wide)

    def start(self, slots, mode, meter, count):
        """Liest das Gerüst für `count` Verläufe. Returns den Anfangszustand für step."""
        number, relation = np.arange(len(slots)), relations(self.encoder.places(slots))
        distance = np.clip(number[:, None] - number, -self.reach, self.reach) + self.reach

        def bias(layer, relation):          # (Netze, Töne, Köpfe, Töne)
            return (layer['distance'][:, distance] + layer['relation'][:, relation]).transpose(0, 1, 3, 2)
        frame = sum(table[:, column] for table, column in zip(self.frame, self.encoder.fixed(slots, mode, meter).T))
        for layer in self.ahead:
            asks, keys, values = self.heads_of(layer, frame)
            keys, values = (part.transpose(0, 2, 1, 3)[:, None] for part in (keys, values))
            frame = self.finish(layer, frame, self.attend(asks, keys, values, bias(layer, relation)))
        # Der Platz des vorigen Tons gehört zum vorigen Ton: Stelle j der Schlüssel steht für Ton j - 1
        frame[:, 1:] += self.apply(self.before, frame[:, :-1])
        shifted = np.pad(relation[:, :-1], ((0, 0), (1, 0)))
        shape = self.count, count, self.heads, len(slots), self.width // self.heads
        return {'number': 0, 'slots': slots, 'frame': frame, 'bias': [bias(layer, shifted) for layer in self.along],
                'known': [(np.empty(shape), np.empty(shape)) for _ in self.along]}

    def step(self, state, a, b):
        """Der nächste Ton nach den Höhen a und davor b (Felder über die Verläufe). Returns (Verläufe, Höhen)
        gemittelte Logarithmen; `state` rückt einen Ton weiter."""
        number, slot = state['number'], state['slots'][state['number']]
        state['number'] += 1
        x = state['frame'][:, number, None] + sum(table[:, column] for table, column in
                                                  zip(self.moving, self.encoder.moving(slot, a, b).T))
        for layer, bias, (keys, values) in zip(self.along, state['bias'], state['known']):
            asks, keys[:, :, :, number], values[:, :, :, number] = self.heads_of(layer, x)
            x = self.finish(layer, x, self.attend(asks, keys[:, :, :, :number + 1], values[:, :, :, :number + 1],
                                                  bias[:, None, number, :, :number + 1]))
        scores = self.apply(self.out, self.normed(self.norm, x))
        size, heights, known = self.size, np.arange(self.size), a != START
        columns = size + heights[None] - np.where(known, a - self.encoder.low, 0)[:, None] + size - 1
        total = scores[..., :size] + scores[..., 3 * size - 1 + heights - (slot.end - self.encoder.low) + size - 1]
        total = total + np.take_along_axis(scores, np.broadcast_to(columns, total.shape), -1) * known[:, None]
        return log_softmax(total).mean(0)

    @staticmethod
    def take(state, order):
        """Verlauf i setzt jetzt fort, was der Verlauf order[i] gewählt hat."""
        for part in (part for pair in state['known'] for part in pair):
            part[:, :, :, :state['number']] = part[:, order, :, :state['number']]


# ====== GEDÄCHTNIS ======

class Memory:
    """Was in der laufenden Melodie auf den vorigen und auf die beiden vorigen Töne folgte."""

    def __init__(self, count, size):
        self.one = np.zeros((count, size, size), dtype=np.int32)
        self.two = np.zeros((count, size, size, size), dtype=np.int32)
        self.every = np.arange(count)

    def log_probs(self, a, b):
        """a, b: Nummern der beiden Höhen davor, -1: keine."""
        size = self.one.shape[-1]
        p = np.full((len(self.every), size), 1 / size)
        for row, known in ((self.one[self.every, a], a >= 0), (self.two[self.every, b, a], b >= 0)):
            row = row * known[:, None]
            p = (row + p) / (row.sum(1, keepdims=True) + 1)
        return np.log(p)

    def add(self, pitch, a, b):
        known = a >= 0
        self.one[self.every[known], a[known], pitch[known]] += 1
        known = b >= 0
        self.two[self.every[known], b[known], a[known], pitch[known]] += 1

    def take(self, order):
        self.one, self.two = self.one[order], self.two[order]


# ====== GEWOHNHEITEN ======

def step_kind(step):
    """Art eines Schritts nach seinem Betrag: 0 Wiederholung, 1 Sekunde, 2 Terz, 3 Sprung."""
    return np.digitize(np.abs(step), (1, 3, 5))


def eighth_steps(slots):
    """Je Ton: Ist der Schritt zu ihm, innerhalb der Zeile, einer von oder zu einem Ton zwischen den Schlägen?"""
    return [bool(slot.index) and OFF_BEAT in (before.beat, slot.beat) for before, slot in zip((None, *slots), slots)]


class Habits:
    """Woran eine Melodie festhält. Hat sie bisher viele Töne wiederholt, ihre Zeilen mit einem Sprung geschlossen oder
    fis in C-Dur gehabt, tut sie es wieder, und zwar öfter, als das Netz erwartet. Je Merkmal der Logarithmus aus
    seinem Anteil in der laufenden Melodie, geglättet mit dem in allen Chorälen (HABITS), und diesem."""

    def __init__(self, tunes, weights):
        kinds, classes = np.zeros((3, 4)), np.zeros((3, 12))
        for tune, weight in zip(tunes, weights):
            np.add.at(classes[READINGS[tune.mode]], np.array(tune.pitches) % 12, weight)
            for slot, eighth, a, b in zip(tune.slots, eighth_steps(tune.slots), (START, *tune.pitches), tune.pitches):
                if slot.index:
                    kinds[self.place(slot, eighth), step_kind(b - a)] += weight
        self.kinds, self.classes = ((table + 1e-3) / (table + 1e-3).sum(1, keepdims=True) for table in (kinds, classes))

    @staticmethod
    def place(slot, eighth):
        """Schritte in die Schlusstöne zählen für sich, die übrigen getrennt nach Achteln und längeren Tönen."""
        return 2 if not slot.left else int(eighth)

    @staticmethod
    def start(count):
        """Was `count` Melodien bisher hatten: Schritte je Stelle und Art, Töne je Tonklasse."""
        return np.zeros((count, 3, 4)), np.zeros((count, 12))

    @staticmethod
    def ratio(seen, usual, prior):
        return np.log((seen + prior * usual) / ((seen.sum(1, keepdims=True) + prior) * usual))

    def values(self, seen, slot, eighth, a, mode, pitches):
        """(Verläufe, Merkmale, Höhen). eighth: aus eighth_steps; a: die Höhen davor."""
        (kinds, classes), out = seen, np.zeros((len(a), len(HABITS), len(pitches)))
        if slot.index:
            row = self.place(slot, eighth)
            ratio = self.ratio(kinds[:, row], self.kinds[row], HABITS[0])
            out[:, 0] = np.take_along_axis(ratio, step_kind(pitches[None] - a[:, None]), axis=1)
        if slot.left == 1:
            out[:, 1] = self.ratio(kinds[:, 2], self.kinds[2], HABITS[1])[:, step_kind(pitches - slot.end)]
        foreign, _ = key_relations(mode, int(pitches[0]), len(pitches))
        out[:, 2] = self.ratio(classes, self.classes[READINGS[mode]], HABITS[2])[:, pitches % 12] * foreign
        return out

    def add(self, seen, slot, eighth, a, chosen):
        (kinds, classes), every = seen, np.arange(len(chosen))
        classes[every, chosen % 12] += 1
        if slot.index:
            kinds[every, self.place(slot, eighth), step_kind(chosen - a)] += 1


# ====== MISCHUNG ======

def mixed(logs, exponents):
    """Produkt der Verteilungen logs[..., Teil, Höhe] mit Exponenten, als Wahrscheinlichkeiten."""
    values = np.tensordot(np.asarray(exponents), logs, axes=(0, -2))
    p = np.exp(values - values.max(axis=-1, keepdims=True))
    return p / p.sum(axis=-1, keepdims=True)


def fit_weights(values, target, weights, start, ridge=1e-3):
    """Gewichte e, mit denen die Verteilungen p(r) ~ exp(Summe e_v values[t, v, r]) im Mittel über t die
    Erwartungswerte target[t, v] haben (t zählt mit weights[t]). Das ist die Maximum-Likelihood-Schätzung
    des log-linearen Modells und konvex in e: Newton-Verfahren, mit einem kleinen Zug nach `start` (ridge: für alle
    Gewichte derselbe oder je Gewicht einer).

    Das Tonhöhenmodell stellt damit seine Mischung ein (values: was es über einen Ton weiß, target: der Wert
    an der richtigen Höhe), die Auswahl der Melodien ihre Gewichte (values: Kennwerte der Kandidaten,
    target: Kennwerte der Choräle)."""
    start, weights = np.asarray(start, float), np.asarray(weights, float) / np.sum(weights)
    e, ridge = start.copy(), np.broadcast_to(ridge, len(start))
    for _ in range(50):
        p = mixed(values, e)
        mean = np.einsum('tr,tvr->tv', p, values)
        second = np.einsum('t,tr,tvr,tur->vu', weights, p, values, values, optimize=True)
        change = np.linalg.solve(second - (weights[:, None] * mean).T @ mean + np.diag(ridge),
                                 weights @ (mean - target) + ridge * (e - start))
        e -= change
        if abs(change).max() < 1e-9:
            break
    return e


# ====== ZUFALL ======

class Dice:
    """Gleichverteilte Zahlen in [0, 1) aus den Rohwerten von PCG64 (siehe Modulkopf)."""

    def __init__(self, *seed):
        self.source = np.random.PCG64(list(seed))

    def random(self, count):
        return (self.source.random_raw(count) >> np.uint64(11)) * 2.0 ** -53

    def draw(self, p):
        """Je Zeile von p (Verläufe, Möglichkeiten) die Nummer einer Möglichkeit."""
        drawn = (p.cumsum(1) <= self.random(len(p))[:, None]).sum(1)
        # Rundung kann die Summe knapp unter 1 lassen: dann die letzte mögliche
        possible = p.shape[1] - 1 - (p[:, ::-1] > 0).argmax(1)
        return np.minimum(drawn, possible)

    def pick(self, p):
        """Eine Nummer nach den Wahrscheinlichkeiten p."""
        return int(self.draw(np.asarray(p, float)[None])[0])

    def choice(self, options, weights=None):
        """Eine der Möglichkeiten, nach Gewichten oder gleichverteilt."""
        options = list(options)
        weights = np.ones(len(options)) if weights is None else np.asarray(weights, float)
        return options[self.pick(weights / weights.sum())]


# ====== DAS MODELL ======

def place_number(slot):
    """Nummer der Stelle in PLACES."""
    return 0 if slot.index == 0 else 1 if slot.left == 1 else 2 if slot.left == 2 else 3


@functools.lru_cache(None)
def chromatic_steps(mode):
    """{(Stufe, Schritt)} der chromatischen Halbtöne: Sie wechseln nur das Vorzeichen, wie f fis in C-Dur."""
    names = [spell_pitch_class(pc, key_signature(0, mode))[0] for pc in range(12)]
    return frozenset((pc, step) for pc in range(12) for step in (-1, 1) if names[pc] == names[(pc + step) % 12])


@functools.lru_cache(None)
def key_relations(mode, low, size):
    """Für die Höhen ab `low`: (welche der Modus nicht enthält, zwischen welchen zweien ein chromatischer Halbton
    liegt)."""
    scale, steps, heights = key_pitch_classes(0, mode), chromatic_steps(mode), range(low, low + size)
    return (np.array([height % 12 not in scale for height in heights]),
            np.array([[(a % 12, b - a) in steps for b in heights] for a in heights]))


def term_values(slot, pitches, past, used, mode, eighth, few):
    """(Verläufe, TERMS ohne die letzten vier (REPEATS, Habits), Höhen) aus 0 und 1. past: (Verläufe, 3) Höhen
    davor, jüngste zuerst; used: (Verläufe, Höhen), welche Höhen die Zeile schon hat; eighth: ob der Schritt zu
    diesem Ton einer an Achteln ist (eighth_steps); few: ob die Melodie davon wenige hat (FEW_EIGHTHS)."""
    a, b, c = past.T
    out = np.zeros((len(a), len(TERMS) - 1 - len(HABITS), len(pitches)))
    foreign, chromatic = key_relations(mode, int(pitches[0]), len(pitches))
    out[:, 5] = foreign if mode == 'phrygian' else 0
    if slot.left == 1:
        out[:, 6] = chromatic[slot.end - pitches[0]]
    if slot.index:
        step = np.abs(pitches[None] - a[:, None])
        out[:, 0], out[:, 1], out[:, 2] = step == 0, (step == 3) | (step == 4), step >= 5
        out[:, 6] = np.maximum(out[:, 6], chromatic[a - pitches[0]])
        out[:, 7] = (step >= 5) & eighth & few
    if slot.index >= 2 and eighth and slot.beat != OFF_BEAT and slot.before == 2:
        out[:, 8] = (pitches[None] == b[:, None]) & ((a - b > 0) & (a - b <= 2))[:, None]
    if slot.index >= 3:
        out[:, 3] = ~used & (used.sum(1, keepdims=True) <= 3)
        out[:, 4] = (pitches[None] == b[:, None]) & ((a == c) & (a != b))[:, None]
    return out


class PitchModel:
    """Netze, Zählmodell und Gedächtnis mit den Gewichten ihrer Mischung."""

    def __init__(self, networks, counts, habits, weights=None, factors=None):
        """weights: (PLACES, VOICES und TERMS); None, solange sie noch anzupassen sind. factors: der
        Tonvorrat der Kirchentonarten (mode_factors)."""
        self.networks, self.counts, self.habits = networks, counts, habits
        self.weights = None if weights is None else np.asarray(weights, float)
        self.factors, self.pitches = factors or {}, counts.pitches

    def run(self, slots, mode, meter, count):
        """Läuft ein Gerüst entlang: ein Generator, der je Ton liefert, was die Mischung über ihn weiß
        ((Verläufe, VOICES und TERMS, Höhen)), und dem man die gewählten Höhen je Verlauf zurückgibt, dazu None oder je
        Verlauf die Nummer dessen, den er von hier an fortsetzt."""
        reading, state = READINGS[mode], self.networks.start(slots, mode, meter, count)
        memory, past = Memory(count, len(self.pitches)), np.full((count, 3), START)
        used, every = np.zeros((count, len(self.pitches)), dtype=bool), np.arange(count)
        seen, eighths = self.habits.start(count), eighth_steps(slots)
        few = sum(eighths) < FEW_EIGHTHS
        for slot, after, eighth in zip(slots, (*slots[1:], None), eighths):
            a, b = past[:, 0], past[:, 1]
            if slot.index == 0:
                used[:] = False
            net = self.networks.step(state, a, b)
            numbers = [np.where(p == START, -1, p - self.pitches[0]) for p in (a, b)]
            chosen, order = yield np.concatenate([
                net[:, None], self.counts.log_views(slot, reading, past), memory.log_probs(*numbers)[:, None],
                term_values(slot, self.pitches, past, used, mode, eighth, few),
                self.counts.log_repeats(slot, after, a)[:, None],
                self.habits.values(seen, slot, eighth, a, mode, self.pitches)], axis=1)
            memory.add(chosen - self.pitches[0], *numbers)
            self.habits.add(seen, slot, eighth, a, chosen)
            used[every, chosen - self.pitches[0]] = True
            past = np.column_stack([chosen, a, b])
            if order is not None:
                self.networks.take(state, order)
                memory.take(order)
                past, used, seen = past[order], used[order], tuple(part[order] for part in seen)

    def probabilities(self, evidence, slot, mode):
        """Die Mischung an einem Ton: (Verläufe, Höhen)."""
        p = mixed(evidence, self.weights[place_number(slot)])
        if mode in self.factors:
            p = p * np.exp(self.factors[mode])
            p /= p.sum(1, keepdims=True)
        return p

    def evidence(self, tune):
        """(Töne, VOICES und TERMS, Höhen) entlang einer bekannten Melodie."""
        run, out = self.run(tune.slots, tune.mode, tune.meter, 1), []
        rows = next(run)
        for number, pitch in enumerate(tune.pitches):
            out.append(rows[0])
            if number + 1 < len(tune.pitches):
                rows = run.send((np.array([pitch]), None))
        return np.array(out)

    def bits(self, tune, evidence=None):
        """Bits je gefragtem Ton (alle außer den Schlusstönen der Zeilen) einer bekannten Melodie."""
        evidence = self.evidence(tune) if evidence is None else evidence
        return np.array([-np.log2(self.probabilities(rows[None], slot, tune.mode)[0, pitch - self.pitches[0]])
                         for rows, slot, pitch in zip(evidence, tune.slots, tune.pitches) if slot.left])

    def singable(self, plan, number, before):
        """(Verläufe, Höhen): Mit Text wiederholt ein Ton ohne eigene Silbe den vorigen nicht, denn zu hören
        wäre nur ein längerer Ton. before: die Höhen davor."""
        out = np.ones((len(before), len(self.pitches)), dtype=bool)
        if plan.sung is None:
            return out
        if not plan.sung[number]:
            out &= self.pitches[None] != before[:, None]
        close = plan.slots[number + 1]          # vor einem Schlusston gibt es immer einen Ton danach
        if not close.left and not plan.sung[number + 1]:
            out &= self.pitches[None] != close.end
        return out

    def draw(self, plan, count, dice, guard=None, bits=None):
        """`count` Melodien auf einem Bauplan (melody_plan.Plan): (Melodien, Töne) Höhen. Fest sind die Töne in
        Plan.fixed und die Zeilen, die eine frühere wiederholen; das Netz liest sie mit.
        Höhen außerhalb der Lage des Bauplans kommen nicht vor. guard: sperrt weitere (melody_guard.Guard) und braucht
        es, wenn der Bauplan mehr verlangt (Plan.asks). bits: ein Feld aus Nullen, in dem danach je Melodie die Summe
        ihrer Bits steht (PitchModel.bits), ohne jede Sperre."""
        run, fixed = self.run(plan.slots, plan.mode, plan.meter, count), plan.fixed
        rows, out = next(run), np.zeros((count, len(plan.slots)), dtype=int)
        inside = (self.pitches >= plan.low) & (self.pitches <= plan.high)
        last = max((number for number in range(len(plan.slots)) if number not in fixed and number not in plan.copied),
                   default=0)       # der letzte Ton, der gezogen wird
        if guard:
            guard.start(count)
        for number, slot in enumerate(plan.slots):
            model, order = plan.copied.get(number), None
            if model is not None:
                chosen = out[:, model]
            elif number in fixed:
                chosen = np.full(count, fixed[number])
            else:
                p = self.probabilities(rows, slot, plan.mode) * inside * self.singable(plan, number, out[:, number - 1])
                p /= p.sum(1, keepdims=True)
                chosen = self.pitches[dice.draw(guard.choose(number, p) if guard else p)]
            out[:, number] = chosen
            follows = number in plan.standing and number > last         # ein stehender Ton nach der neuen Zeile
            if slot.left and (bits is not None or follows):
                p = self.probabilities(rows, slot, plan.mode)[np.arange(count), chosen - self.pitches[0]]
                if bits is not None:
                    bits -= np.log2(p)
                if follows:
                    guard.weigh(np.log(p))
            if guard:
                guard.add(number, chosen)
                order = None if follows else guard.renewed(dice)
                if order is not None:
                    out[:, :number + 1] = out[order, :number + 1]
                    if bits is not None:
                        bits[:] = bits[order]
            if number + 1 < len(plan.slots):
                rows = run.send((chosen, order))
        return out


# ====== LADEN ======

def has_model(directory=None):
    directory = Path(directory or C.MELODY_MODEL_DIR)
    return (directory / 'network.npz').exists() and (directory / 'model.json').exists()


@functools.lru_cache(4)
def load_model(directory=None, own_keys=False, modal_tones=False):
    """(PitchModel, Inhalt von model.json) aus einem Modellverzeichnis. own_keys: Das Zählmodell und der Tonvorrat der
    Kirchentonarten lesen die Choräle in den Tonarten ihrer Melodien (melody_keys.py); die Netze haben sie in denen des
    Verzeichnisses gelernt. modal_tones: MODAL_EXPONENT statt MODE_EXPONENT."""
    directory = Path(directory or C.MELODY_MODEL_DIR)
    if not has_model(directory):
        raise FileNotFoundError(f"In {directory}/ liegt kein Melodiemodell (network.npz und model.json); "
                                f"erzeugen mit: python train_melody_model.py")
    info = json.loads((directory / 'model.json').read_text(encoding='utf-8'))
    with np.load(directory / 'network.npz') as arrays:
        networks = Networks(arrays, Encoder(range(info['pitches'][0], info['pitches'][1] + 1), info['meters'],
                                            info['lengths']))
    chorales, pitches = corpus(own_keys), tuple(range(info['pitches'][0], info['pitches'][1] + 1))
    known = chorales.tunes, chorales.weights
    return PitchModel(networks, CountModel(*known, pitches), Habits(*known), info['mixture'],
                      mode_factors(*known, pitches, MODAL_EXPONENT if modal_tones else MODE_EXPONENT)), info

