"""Bachs Zeilenschlüsse als Tabelle: auf welchem Klang er eine Zeile schließt
und auf welchem Weg er dorthin kommt.

Die Suche (generation.py) weiß damit an jeder Fermate, wie gewöhnlich der
Schlussklang eines Kandidaten und der Schritt des Grundtons dorthin bei Bach
sind. Daraus entstehen zwei Merkmale mit je einem an Bach kalibrierten
Gewicht (rules.TEXTURE_WEIGHTS): zeilenschluss_stufe und zeilenschluss_weg,
beide in Nats (−log des Anteils, den Bach diesem Klang bzw. diesem Weg gibt).
Zwei weitere zählen nur das Ende der Verteilung: einen Schluss über einen
Weg, den Bach in weniger als 2 % der Schlüsse dieser Art geht
(rules.RARE_ROUTE). zeilenschluss_weg_selten zählt ihn im Inneren des
Chorals, teilschluss_weg_selten an den Stellen, die einen Teil beschließen
(letzte Zeile, Zeile vor einem Wiederholungszeichen): Dort geht Bach fast nie
einen ungewohnten Weg. Ein drittes zählt die Zeilen vor der letzten, die auf
einem Septakkord enden (zeilenschluss_septakkord); ein Klang heißt sonst nur
nach Stufe und Terz. Es sind keine Verbote: Was Bach selten tut, wird selten,
nicht unmöglich.

Der Kontext eines Zeilenschlusses stammt allein aus der Melodie und ihrem
Tonart-Token (ending_steps):

  Modus:        der des Tonart-Tokens (major, minor, dorian, phrygian, mixolydian)
  Lesart:       das Tongeschlecht, in dem die Stufen gelesen werden (harmony.parse_key)
  Sopranstufe:  der Melodieton unter der Fermate, in Halbtönen über der Tonika
  Stelle:       'letzte' (der Schlusston des Chorals), 'wiederholung' (die
                Zeile endet vor einem Wiederholungszeichen) oder 'sonst'
  Schritt:      der Schritt der Melodie in den Schlusston (Halbtöne, Sprünge
                zusammengefasst)

Woraus gezählt wird: aus Bachs Sätzen der Trainingschoräle des Modells
(training_table), in der Originaltonart. Kein zurückgehaltener Choral geht in
die Tabelle ein; von Bachs Satz einer zurückgehaltenen Melodie kennt die
Suche weiterhin nur das Tonart-Token. Auch die Zielraten, auf die
measure_rule_weights.py die Gewichte einstellt, kommen aus dieser Tabelle
und nicht aus Bachs Sätzen der Messchoräle: expected_features sagt, was die
Tabelle für die Zeilenschlüsse einer Melodie erwarten lässt. Für die seltenen
Wege kommt eine Kreuzprobe über die Melodiefamilien der Trainingschoräle
dazu (rare_route_factor): Die Tabelle kennt jeden ihrer eigenen Schlüsse;
wie oft Bach bei einer Melodie, die sie nicht kennt, einen seltenen Weg geht,
zeigt erst die Zählung je Familie gegen die Tabelle aus allen anderen,
getrennt für das Innere des Chorals und für die Teilschlüsse.

Gezählt wird mit derselben Regelmaschine, die in der Suche mitläuft
(rules.RuleState, rules.Ending): Schlussklang ist der letzte Schlagklang
unter dem Fermatenton (Bach setzt die Kadenz manchmal erst unter dem
liegenden Schlusston), der Weg der Schritt des Grundtons vom letzten anderen
Schlagklang davor samt dessen Terz (anders: anderer Grundton oder andere
Terz). Dazu zählt die Tabelle, in welcher Stellung Bach diese beiden Klänge
setzt (welcher Akkordton im Bass liegt): Damit schätzt die Suche, was ein
Basston am Zeilenschluss kostet, bevor Alt und Tenor gezogen sind. Und sie
zählt, wie oft Bach den Klang unter dem Fermatenton noch wechselt
(move_share).

Glättung: Seltene Kontexte erben von gröberen (CHORD_LEVELS, ROUTE_LEVELS);
jede Stufe mischt ihre Zählung mit der Verteilung der nächstgröberen, die
dabei so viel zählt wie ALPHA eigene Beobachtungen. Welche Stufen es gibt
und wie groß ALPHA ist, ist an Bachs Trainingschorälen gemessen
(cross_entropy: Vorhersage der Schlüsse einer Melodiefamilie aus allen
anderen).

Aufruf (zeigt die Tabelle eines Modells; mit --evaluate, wie gut sie Bachs
Schlüsse in den Trainingschorälen vorhersagt; mit --measure, wie die Sätze
einer Messung von bach_likeness.py an ihr gemessen dastehen):
    python phrase_endings.py [--model-dir models/NAME] [--evaluate]
        [--measure MESSDATEI[,MESSDATEI...] ...]
"""

import argparse
import collections
import json
import math

import config as C
from harmony import DEGREES, parse_key, parse_mode
from rules import CLOSING_PLACES, ENDING_FEATURES, RARE_ROUTE, Ending, closed_endings, rule_key
from token_format import analyze_source, source_steps, token_to_midi

PLACES = ('letzte', 'wiederholung', 'sonst')
THIRDS = ('M', 'm', '-')
# alle Schlussklänge: (Stufe in Halbtönen über der Tonika, Terz) und None (kein Terzklang)
CHORDS = tuple((degree, third) for degree in range(12) for third in THIRDS) + (None,)
# alle Wege: (Schritt des Grundtons in den Schlussklang in Halbtönen abwärts, Terz des Klangs davor)
# und None (kein Klang davor)
ROUTES = tuple((step, third) for step in range(12) for third in THIRDS) + (None,)
LEAP = 3            # Schritte der Melodie ab der kleinen Terz zählen als ein Sprung
ALPHA = 8.0         # so viele eigene Beobachtungen wiegt die Verteilung der nächstgröberen Stufe (Schlussklang)
ROUTE_ALPHA = 32.0  # ebenso für den Weg: Er hat je Kontext weniger Beobachtungen und erbt mehr
# Boden unter den Anteilen: So viel der Verteilung liegt gleichmäßig auf allen Klängen bzw. Wegen.
# Was Bach in den Trainingschorälen nie tut, kostet damit höchstens 8,2 (Klang) bzw. 7,5 Nats (Weg)
# statt über 12. Ohne Boden wöge ein einziger ungesehener Weg schwerer als jede Regel der Suche, und
# die Vorhersage der anderen Melodiefamilien ist mit Boden besser (Klang 0,731 statt 0,736 Nats,
# Weg 1,011 statt 1,029; Zahlen wie bei CHORD_LEVELS gemessen).
CHORD_FLOOR = 0.01
ROUTE_FLOOR = 0.02


# ====== KONTEXT EINES ZEILENSCHLUSSES ======

def ending_steps(source, repeats=None):
    """Die Zeilenschlüsse einer Melodie: {Sechzehntel-Schritt des Fermatentons:
    Kontext}, Kontext = (Modus, Lesart, Sopranstufe, Stelle, Schritt) wie im
    Modulkopf. Leer ohne Tonart-Token.

    repeats: Wiederholungen der Melodie als Paare (erster Ton, letzter Ton),
    gezählt über die Töne des Soprans ab 0; None: wie das Verzeichnis der
    Choräle sie nennt (data_prep.melody_repeats)."""
    tonic, reading = parse_key(source)
    if tonic is None:
        return {}
    mode = parse_mode(source)[1]
    if repeats is None:
        from data_prep import melody_repeats
        repeats = melody_repeats(source)
    steps = source_steps(source)
    notes = [(step, token_to_midi(token)) for step, token in enumerate(steps)]
    notes = [(step, pitch) for step, pitch in notes if isinstance(pitch, int)]
    before_repeat = {notes[last][0] for _, last in repeats if 0 <= last < len(notes)}
    out = {}
    for number, (step, pitch) in enumerate(notes):
        if not steps[step].endswith('^'):
            continue
        place = 'letzte' if number == len(notes) - 1 else 'wiederholung' if step in before_repeat else 'sonst'
        motion = None
        if number:
            motion = max(-LEAP, min(LEAP, pitch - notes[number - 1][1]))
        out[step] = (mode, reading, (pitch - tonic) % 12, place, motion)
    return out


# Stufen der Verfeinerung, fein vor grob: was ein Kontext an jeder Stufe von sich
# preisgibt (None: Die Stufe gilt für diesen Kontext nicht). Festgelegt an den 314
# Trainingschorälen des Modells der Voreinstellung, je Variante die Vorhersage der 1932
# Zeilenschlüsse aus den anderen Melodiefamilien (cross_entropy), in Nats je Schluss:
#   Schlussklang  nur Lesart und Sopranstufe                   0,93
#                 dazu die Stelle im Choral                     0,80
#                 dazu der Schritt der Melodie (diese Stufen)   0,73
#                 dazu eigene Stufen je Kirchentonart           0,74  (kein Gewinn; in den 236 Schlüssen
#                                                                      der Kirchentonarten 0,95 statt 0,90)
#   Weg           nur Lesart und Schlussklang                   1,26
#                 dazu die Sopranstufe                          1,11
#                 dazu der Schritt der Melodie                  1,03
#                 dazu, ob es die letzte Zeile ist (diese)      1,01  (in den letzten Zeilen phrygischer
#                                                                      Choräle 1,72 statt 1,86)
#                 dazu eine eigene Stufe je Kirchentonart       1,01  (kein Gewinn)
# ALPHA und ROUTE_ALPHA liegen am Bestwert: Schlussklang mit 4, 8, 16: 0,730, 0,731, 0,742;
# Weg mit 16, 32, 64: 1,020, 1,011, 1,030.
CHORD_LEVELS = (
    lambda mode, reading, soprano, place, motion: (reading, soprano, place, motion),
    lambda mode, reading, soprano, place, motion: (reading, soprano, place),
    lambda mode, reading, soprano, place, motion: (reading, soprano),
    lambda mode, reading, soprano, place, motion: (reading,),
)
# ebenso für den Weg in einen gegebenen Schlussklang (chord = (Stufe, Terz))
ROUTE_LEVELS = (
    lambda mode, reading, soprano, place, motion, chord: (reading, place == 'letzte', soprano, motion, chord),
    lambda mode, reading, soprano, place, motion, chord: (reading, soprano, motion, chord),
    lambda mode, reading, soprano, place, motion, chord: (reading, soprano, chord),
    lambda mode, reading, soprano, place, motion, chord: (reading, chord),
    lambda mode, reading, soprano, place, motion, chord: (chord[1],),
)


# ====== TABELLE ======

class EndingTable:
    """Zählung von Zeilenschlüssen und die geglätteten Verteilungen daraus.

    chorales:  Kennungen der gezählten Choräle (Choral-Index in der Datendatei)
    endings:   Zahl der gezählten Zeilenschlüsse
    repeated:  je Lesart [gezählte, erwartete] weitere Schlüsse auf der III.
               Stufe in einem Satz (siehe expected_features)
    positions: Stellungen der Schlussklänge (True) und der Klänge davor
               (False): je ein Counter Stellung -> Zahl (rules.Ending)
    moves:     [Zeilen, in denen der Klang unter dem Fermatenton wechselt,
               Zeilen, in denen er wechseln könnte]
    rare_factor: um wie viel öfter Bach bei einer Melodie, die die Tabelle
               nicht kennt, im Inneren des Chorals einen seltenen Weg geht,
               als sie erwartet (rare_route_factor; 1, solange niemand
               nachgemessen hat)
    closing_rare_factor: dasselbe für die Zeilen, die einen Teil des Chorals
               beschließen (rules.CLOSING_PLACES)
    sevenths:  [Zeilen vor der letzten, die auf einem Septakkord enden, alle
               Zeilen vor der letzten]"""

    def __init__(self, alpha=ALPHA, route_alpha=ROUTE_ALPHA, chord_levels=CHORD_LEVELS, route_levels=ROUTE_LEVELS,
                 chord_floor=CHORD_FLOOR, route_floor=ROUTE_FLOOR):
        self.alpha = alpha
        self.route_alpha = route_alpha
        self.chord_floor = chord_floor
        self.route_floor = route_floor
        self.chord_levels = chord_levels
        self.route_levels = route_levels
        self.chord_counts = [collections.defaultdict(collections.Counter) for _ in chord_levels]
        self.route_counts = [collections.defaultdict(collections.Counter) for _ in route_levels]
        self.move_counts = [collections.defaultdict(lambda: [0, 0]) for _ in chord_levels]
        self.moves = [0, 0]
        self.chorales = []
        self.endings = 0
        self.repeated = {'major': [0.0, 0.0], 'minor': [0.0, 0.0]}
        self.rare_factor = 1.0
        self.closing_rare_factor = 1.0
        self.sevenths = [0, 0]
        self.positions = {True: collections.Counter(), False: collections.Counter()}
        self._chords = {}
        self._routes = {}
        self._positions = {}
        self._moves = {}

    def add(self, context, chord, route, position=None, origin_position=None, moved=None, seventh=False):
        """Zählt einen Zeilenschluss: seinen Klang und, wenn es einen gibt,
        den Weg dorthin; dazu die Stellung des Schlussklangs und die des
        Klangs davor, soweit bekannt. moved: Der Klang hat unter dem
        Fermatenton gewechselt (None: Dort beginnt kein weiterer Schlag).
        seventh: Er ist ein Septakkord."""
        if context[3] != 'letzte':
            self.sevenths[0] += seventh
            self.sevenths[1] += 1
        if position is not None:
            self.positions[True][position] += 1
        if origin_position is not None:
            self.positions[False][origin_position] += 1
        if moved is not None:
            for counts, level in zip(self.move_counts, self.chord_levels):
                key = level(*context)
                if key is not None:
                    counts[key][0] += bool(moved)
                    counts[key][1] += 1
            self.moves[0] += bool(moved)
            self.moves[1] += 1
        self._positions.clear()
        self._moves.clear()
        for counts, level in zip(self.chord_counts, self.chord_levels):
            key = level(*context)
            if key is not None:
                counts[key][chord] += 1
        if chord is not None:
            for counts, level in zip(self.route_counts, self.route_levels):
                key = level(*context, chord)
                if key is not None:
                    counts[key][route] += 1
        self.endings += 1
        self._chords.clear()
        self._routes.clear()

    @staticmethod
    def _smoothed(counts_by_level, keys, outcomes, alpha):
        """Mischt von grob nach fein: Jede Stufe zählt ihre Beobachtungen und
        dazu alpha Beobachtungen, verteilt wie die nächstgröbere Stufe."""
        p = dict.fromkeys(outcomes, 1.0 / len(outcomes))
        for counts, key in reversed(list(zip(counts_by_level, keys))):
            counter = counts.get(key) if key is not None else None
            if not counter:
                continue
            total = sum(counter.values()) + alpha
            p = {outcome: (counter.get(outcome, 0) + alpha * p[outcome]) / total for outcome in outcomes}
        return p

    def chord_probabilities(self, context):
        """Anteil jedes Schlussklangs in diesem Kontext: dict Klang -> Anteil (Summe 1)."""
        p = self._chords.get(context)
        if p is None:
            keys = [level(*context) for level in self.chord_levels]
            p = self._smoothed(self.chord_counts, keys, CHORDS, self.alpha)
            floor = self.chord_floor / len(CHORDS)
            p = self._chords[context] = {chord: (1.0 - self.chord_floor) * share + floor for chord, share in p.items()}
        return p

    def route_probabilities(self, context, chord):
        """Anteil jedes Wegs in diesen Schlussklang: dict Weg -> Anteil (Summe 1)."""
        p = self._routes.get((context, chord))
        if p is None:
            keys = [level(*context, chord) for level in self.route_levels]
            p = self._smoothed(self.route_counts, keys, ROUTES, self.route_alpha)
            floor = self.route_floor / len(ROUTES)
            p = self._routes[context, chord] = {route: (1.0 - self.route_floor) * share + floor
                                                for route, share in p.items()}
        return p

    def chord_costs(self, context):
        """dict Klang -> Nats (−log Anteil)."""
        return {chord: -math.log(p) for chord, p in self.chord_probabilities(context).items()}

    def route_costs(self, context, chord):
        """dict Weg -> Nats (−log Anteil)."""
        return {route: -math.log(p) for route, p in self.route_probabilities(context, chord).items()}

    def position_shares(self, at_ending):
        """In welcher Stellung Bach den Schlussklang einer Zeile setzt
        (at_ending) oder den Klang davor: ((Stellung, Anteil), ...) über alle
        zwölf Abstände des Basstons vom Grundton, häufigste zuerst. Jede
        Stellung zählt einmal mehr, als sie vorkam: Keine ist unmöglich."""
        shares = self._positions.get(at_ending)
        if shares is None:
            counter = self.positions[at_ending]
            total = sum(counter.values()) + 12
            shares = self._positions[at_ending] = tuple(sorted(
                ((position, (counter.get(position, 0) + 1) / total) for position in range(12)),
                key=lambda item: -item[1]))
        return shares

    def move_share(self, context):
        """Anteil der Zeilenschlüsse dieser Art, in denen Bach den Klang
        unter dem Fermatenton noch wechselt (gezählt unter den Zeilen, in
        denen dort ein weiterer Schlag beginnt). Geglättet wie die
        Schlussklänge, von grob nach fein."""
        share = self._moves.get(context)
        if share is None:
            share = self.moves[0] / self.moves[1] if self.moves[1] else 0.0
            for counts, level in reversed(list(zip(self.move_counts, self.chord_levels))):
                key = level(*context)
                moved, possible = counts.get(key, (0, 0)) if key is not None else (0, 0)
                if possible:
                    share = (moved + self.alpha * share) / (possible + self.alpha)
            self._moves[context] = share
        return share

    def third_share(self, context):
        """Anteil der Schlüsse auf der III. Stufe in diesem Kontext (Dur: die
        Mediante, Moll: die Durparallele; wie rules.RuleState sie zählt)."""
        degree = 3 if context[1] == 'minor' else 4
        return sum(p for chord, p in self.chord_probabilities(context).items()
                   if chord is not None and chord[0] == degree)

    def rare_route_share(self, context):
        """Anteil der Schlüsse dieser Art, die nach der Tabelle über einen
        seltenen Weg führen (einen mit weniger als rules.RARE_ROUTE unter den
        Wegen in seinen Schlussklang)."""
        return sum(share * sum(p for p in self.route_probabilities(context, chord).values() if p < RARE_ROUTE)
                   for chord, share in self.chord_probabilities(context).items() if chord is not None)

    def rare_route_target(self, context):
        """Wie oft Bach bei einer Melodie, die die Tabelle nicht kennt, einen
        Schluss dieser Art über einen seltenen Weg erreicht: der Anteil nach
        der Tabelle mal dem Faktor der Kreuzprobe für diese Stelle."""
        factor = self.closing_rare_factor if context[3] in CLOSING_PLACES else self.rare_factor
        return factor * self.rare_route_share(context)

    def seventh_share(self, context):
        """Wie oft Bach einen Schluss wie diesen auf einem Septakkord enden
        lässt: ein Anteil für alle Zeilen vor der letzten. In den
        Trainingschorälen der Voreinstellung sind es 13 von 1619, zu
        wenige für eine feinere Teilung."""
        return self.sevenths[0] / max(1, self.sevenths[1]) if context[3] != 'letzte' else 0.0

    def repeat_factor(self, reading):
        """Um wie viel häufiger Bach in einem Satz ein weiteres Mal auf der
        III. Stufe schließt, als es unabhängige Zeilenschlüsse täten (gezählt
        in den Chorälen der Tabelle; 1, solange nichts gezählt ist)."""
        counted, expected = self.repeated[reading]
        return counted / expected if expected > 0 else 1.0


def beats_under(source):
    """Die Schläge, die unter den Fermatentönen einer Melodie noch
    beginnen: {Sechzehntel-Schritt des Fermatentons: (Schritte der späteren
    Schlaganfänge unter diesem Ton, ...)}. Nur dort kann der Klang unter der
    Fermate noch wechseln."""
    layout = analyze_source(source)
    tokens, positions = layout['step_tokens'], layout['measure_pos']
    out = {}
    for step in sorted(layout['fermata_steps']):
        end = next((later for later in range(step + 1, len(tokens)) if tokens[later] != '_'), len(tokens))
        out[step] = tuple(later for later in range(step + 1, end) if positions[later] % 4 == 0)
    return out


def observed_endings(source, target, repeats=None):
    """Die Zeilenschlüsse eines Satzes: [(Kontext, Klang, Weg, Stellung,
    Stellung des Klangs davor, gewechselt, Septakkord?)] in der Reihenfolge
    der Fermaten, wie die Regelmaschine sie sieht (rules.Ending). gewechselt:
    Der Klang hat unter dem Fermatenton gewechselt; None, wenn dort kein
    weiterer Schlag beginnt."""
    contexts = ending_steps(source, repeats)
    if not contexts:
        return []
    key, final = rule_key(source)
    endings = {step: Ending(context, key[0]) for step, context in contexts.items()}
    later = beats_under(source)
    open_ = {id(ending) for step, ending in endings.items() if later.get(step)}
    return [(ending.context, *rest, moved if id(ending) in open_ else None, seventh)
            for ending, *rest, moved, seventh in closed_endings(target.split(), key, final, endings)]


def independent_repeats(shares):
    """Erwartete Zahl weiterer Schlüsse auf der III. Stufe (der zweite und
    jeder folgende), wenn die Zeilen eines Satzes unabhängig voneinander mit
    diesen Anteilen dort schließen: Erwartungswert der Zahl minus
    Wahrscheinlichkeit, dass es mindestens einen gibt."""
    none = 1.0
    for share in shares:
        none *= 1.0 - share
    return sum(shares) - (1.0 - none)


def count_table(chorales, **options):
    """Zählt Bachs Zeilenschlüsse. chorales: [(Kennung, Quelle, Satz,
    Wiederholungen oder None)]. options: alpha und die Stufen der
    Verfeinerung (EndingTable)."""
    table = EndingTable(**options)
    per_chorale = []
    for identifier, source, target, repeats in chorales:
        found = observed_endings(source, target, repeats)
        for item in found:
            table.add(*item)
        table.chorales.append(identifier)
        per_chorale.append(found)
    # Wiederholte Schlüsse auf der III. Stufe: gezählt gegen das, was die fertige
    # Tabelle bei unabhängigen Zeilen erwarten ließe
    for found in per_chorale:
        if not found:
            continue
        reading = found[0][0][1]
        degree = 3 if reading == 'minor' else 4
        on_third = sum(1 for _, chord, *_ in found if chord is not None and chord[0] == degree)
        table.repeated[reading][0] += max(0, on_third - 1)
        table.repeated[reading][1] += independent_repeats([table.third_share(context) for context, *_ in found])
    return table


def rare_route_factor(chorales, families, **options):
    """Um wie viel öfter Bach einen seltenen Weg geht (rules.RARE_ROUTE), als
    eine Tabelle erwarten lässt, die seine Melodie nicht kennt: Kreuzprobe
    über die Melodiefamilien, je Familie gezählt gegen die Tabelle aus allen
    anderen. Die Tabelle aus allen Chorälen kennt jeden ihrer Schlüsse und
    hält deshalb fast keinen für selten; für eine neue Melodie ist erst diese
    Zählung der Maßstab.

    Gezählt wird getrennt für die Zeilen im Inneren des Chorals und für die,
    die einen Teil beschließen (rules.CLOSING_PLACES): Dort geht Bach viel
    seltener einen ungewohnten Weg. In den 314 Trainingschorälen des Modells
    der Voreinstellung sind es im Inneren 123 von 1467 Schlüssen (Faktor
    1,54), am Schluss des Chorals 10 von 313 und vor dem Wiederholungszeichen
    keiner von 152 (zusammen Faktor 0,43); die Trainingschoräle des zweiten
    Messsatzes zeigen dasselbe (115 von 1426, 9 von 314, 1 von 164).

    chorales, families: wie bei cross_entropy. Returns {False: (Faktor,
    gezählte Schlüsse über einen seltenen Weg, erwartete) für die Zeilen im
    Inneren, True: ebenso für die Teilschlüsse}; ein Faktor ist 1, solange
    nichts zu erwarten ist."""
    found = [observed_endings(source, target, repeats) for _, source, target, repeats in chorales]
    by_family = collections.defaultdict(list)
    for index, family in enumerate(families):
        by_family[family].append(index)
    sums = {False: [0.0, 0.0], True: [0.0, 0.0]}
    for members in by_family.values():
        table = EndingTable(**options)
        held = set(members)
        for index, endings in enumerate(found):
            if index not in held:
                for item in endings:
                    table.add(*item)
        for index in members:
            for context, chord, route, *_ in found[index]:
                counts = sums[context[3] in CLOSING_PLACES]
                counts[0] += chord is not None and table.route_probabilities(context, chord)[route] < RARE_ROUTE
                counts[1] += table.rare_route_share(context)
    return {closing: ((counted / expected if expected > 0 else 1.0), counted, expected)
            for closing, (counted, expected) in sums.items()}


# ====== DIE TABELLE EINES MODELLS ======

def training_chorales(raw=None):
    """(Choral-Index, Quelle, Bachs Satz, Wiederholungen) der Trainingschoräle
    nach dem Split, der gerade gilt (config; nach data_prep.load_model_format
    der des Modells), in der Originaltonart. Nur sie gehen in die Tabelle der
    Suche ein."""
    from data_prep import ORIGINAL_KEY, load_raw_dataset, melody_repeats, split_chorales
    raw = load_raw_dataset() if raw is None else raw
    split = split_chorales(raw)
    held_out = set(split['val']) | set(split['test'])
    out = []
    for index in split['train']:
        if index in held_out:
            raise ValueError(f"Choral {index} ist zurückgehalten und stünde zugleich im Training")
        source, target = raw[12 * index + ORIGINAL_KEY]
        out.append((index, source, target, melody_repeats(source)))
    return out


_TABLES = {}


def _split_key():
    return (C.RAW_DATA_FILE, C.SPLIT, tuple(C.VAL_RIEMENSCHNEIDER), tuple(C.TEST_RIEMENSCHNEIDER),
            C.VAL_CHORALES, C.TEST_CHORALES, C.MELODY_SIMILARITY, C.MELODY_ALIGNMENT)


def training_table():
    """Die Tabelle aus den Trainingschorälen des geltenden Splits; einmal je
    Datendatei und Split gezählt. Auch ihre Faktoren für die seltenen Wege
    (rare_factor, closing_rare_factor) sind allein an den Trainingschorälen
    gemessen."""
    key = _split_key()
    if key not in _TABLES:
        from data_prep import load_raw_dataset, melody_families
        raw = load_raw_dataset()
        chorales = training_chorales(raw)
        table = _TABLES[key] = count_table(chorales)
        family_of = {index: number for number, family in enumerate(melody_families(raw)) for index in family}
        factors = rare_route_factor(chorales, [family_of[index] for index, *_ in chorales])
        table.rare_factor, table.closing_rare_factor = factors[False][0], factors[True][0]
    return _TABLES[key]


def ending_context(source, repeats=None, table=None, closes=None):
    """Die Zeilenschlüsse einer Melodie für die Regelmaschine: {Schritt des
    Fermatentons: rules.Ending mit Bachs Tabelle}. table: Standard ist die
    Tabelle aus den Trainingschorälen des geltenden Splits. closes: die
    vorgegebenen Schlussklänge [(Zeile ab 0, Tonklasse des Grundtons,
    Terz 'M' | 'm'), ...] (melody_input.read_closes) oder None."""
    contexts = ending_steps(source, repeats)
    if not contexts:
        return {}
    table = training_table() if table is None else table
    tonic = parse_key(source)[0]
    wishes = {line: ((root - tonic) % 12, third) for line, root, third in closes or ()}
    return {step: Ending(context, tonic, table, wishes.get(line)) for line, (step, context) in enumerate(contexts.items())}


# ====== WAS DIE TABELLE FÜR EINE MELODIE ERWARTEN LÄSST ======

def entropy(probabilities):
    return -sum(p * math.log(p) for p in probabilities.values() if p > 0.0)


def expected_features(source, repeats=None, table=None):
    """Zielwerte der Zeilenschluss-Merkmale für eine Melodie: was zu erwarten
    ist, wenn ihre Zeilen so schließen, wie Bachs Tabelle es für diese
    Kontexte angibt. dict Merkmal -> Erwartungswert über den ganzen Satz.

      zeilenschluss_stufe:  Summe der Entropien der Schlussklang-Verteilungen
      zeilenschluss_weg:    ebenso für den Weg, gemittelt über die Schlussklänge
      zeilenschluss_III_dur / _moll: Summe der Anteile der III. Stufe
      zeilenschluss_III_wiederholt:  weitere Schlüsse auf der III. Stufe; der
          Wert bei unabhängigen Zeilen mal dem Faktor, um den Bachs Sätze
          davon abweichen (EndingTable.repeat_factor)
      zeilenschluss_weg_selten, teilschluss_weg_selten:  Schlüsse über einen
          seltenen Weg, im Inneren des Chorals und an den Stellen, die einen
          Teil beschließen: der Anteil nach der Tabelle mal dem Faktor, um
          den Bach bei einer Melodie, die sie nicht kennt, an Stellen dieser
          Art davon abweicht (EndingTable.rare_route_target)
      zeilenschluss_septakkord:  Zahl der Zeilen vor der letzten mal dem
          Anteil, den Bach auf einem Septakkord enden lässt

    Bezug ist die Melodie und nicht Bachs Satz zu ihr: So lassen sich die
    Gewichte auf Chorälen einstellen, deren Satz die Suche nicht kennen darf."""
    table = training_table() if table is None else table
    out = dict.fromkeys(ENDING_FEATURES, 0.0)
    shares, reading = [], None
    for context in ending_steps(source, repeats).values():
        reading = context[1]
        chords = table.chord_probabilities(context)
        out['zeilenschluss_stufe'] += entropy(chords)
        out['zeilenschluss_weg'] += sum(p * entropy(table.route_probabilities(context, chord))
                                        for chord, p in chords.items() if chord is not None)
        share = table.third_share(context)
        out['zeilenschluss_III_moll' if reading == 'minor' else 'zeilenschluss_III_dur'] += share
        shares.append(share)
        rare = 'teilschluss_weg_selten' if context[3] in CLOSING_PLACES else 'zeilenschluss_weg_selten'
        out[rare] += table.rare_route_target(context)
        out['zeilenschluss_septakkord'] += table.seventh_share(context)
    if shares:
        out['zeilenschluss_III_wiederholt'] = table.repeat_factor(reading) * independent_repeats(shares)
    return out


# ====== NACHMESSEN: WIE GUT SAGT DIE TABELLE BACH VORAUS? ======

def cross_entropy(chorales, families, **options):
    """Vorhersage von Bachs Zeilenschlüssen aus den Chorälen der anderen
    Melodiefamilien: mittlere Nats je Zeilenschluss für Klang und Weg.

    chorales: wie bei count_table; families: je Choral die Kennung seiner
    Melodiefamilie (alle Sätze einer Melodie bleiben zusammen draußen).
    Returns (Nats je Schlussklang, Nats je Weg, Zahl der Schlüsse)."""
    found = [observed_endings(source, target, repeats) for _, source, target, repeats in chorales]
    by_family = collections.defaultdict(list)
    for index, family in enumerate(families):
        by_family[family].append(index)
    chord_nats = route_nats = 0.0
    count = routes = 0
    for members in by_family.values():
        table = EndingTable(**options)
        held = set(members)
        for index, endings in enumerate(found):
            if index not in held:
                for item in endings:
                    table.add(*item)
        for index in members:
            for context, chord, route, *_ in found[index]:
                chord_nats -= math.log(table.chord_probabilities(context)[chord])
                count += 1
                if chord is not None:
                    route_nats -= math.log(table.route_probabilities(context, chord)[route])
                    routes += 1
    return chord_nats / max(1, count), route_nats / max(1, routes), count


def measure_settings(entries, table=None):
    """Die Zeilenschlüsse gespeicherter Sätze an der Tabelle gemessen, neben
    dem, was die Tabelle für diese Melodien erwarten lässt, und neben Bachs
    eigenem Satz derselben Choräle (er dient nur der Kontrolle: Die Suche
    kennt ihn nicht, und kein Ziel wird an ihm abgelesen).

    entries: die Choräle einer Messdatei: [{'src': Quelle, 'outs': [Sätze],
    'bach': Bachs Satz oder None}]
    Returns {Klasse: Counter}. Klassen: ('alle',), (Lesart,), (Lesart,
    Sopranstufe), (Modus, Stelle). Im Counter unter (wer, was): wer ist
    'satz', 'bach' oder 'ziel', was ist 'n' (Zeilenschlüsse), 'III' (auf der
    III. Stufe), 'selten' (über einen seltenen Weg), 'klang' und 'weg' (Nats).
    Die Ziele sind über die Schlüsse der Sätze summiert und teilen sich
    deshalb durch ('satz', 'n')."""
    from data_prep import melody_repeats
    table = training_table() if table is None else table
    sums = collections.defaultdict(collections.Counter)
    for entry in entries:
        source = entry['src']
        endings = ending_context(source, melody_repeats(source), table)
        key, final = rule_key(source)
        third = 3 if key[1] == 'minor' else 4
        settings = [('satz', out) for out in entry['outs']] + ([('bach', entry['bach'])] if entry.get('bach') else [])
        for who, setting in settings:
            for ending, chord, route, *_ in closed_endings(setting.split(), key, final, endings):
                mode, reading, soprano, place, _ = ending.context
                nats = ending.costs(chord, route)
                for name in (('alle',), (reading,), (reading, soprano), (mode, place)):
                    counter = sums[name]
                    counter[who, 'n'] += 1
                    counter[who, 'III'] += chord is not None and chord[0] == third
                    counter[who, 'selten'] += chord is not None and nats[1] > -math.log(RARE_ROUTE)
                    counter[who, 'klang'] += nats[0]
                    counter[who, 'weg'] += nats[1]
                    if who == 'satz':
                        chords = table.chord_probabilities(ending.context)
                        counter['ziel', 'III'] += table.third_share(ending.context)
                        counter['ziel', 'selten'] += table.rare_route_target(ending.context)
                        counter['ziel', 'klang'] += entropy(chords)
                        counter['ziel', 'weg'] += sum(share * entropy(table.route_probabilities(ending.context, ch))
                                                      for ch, share in chords.items() if ch is not None)
    return dict(sums)


# ====== AUSGABE ======

def chord_name(chord, reading):
    """(Stufe, Terz) -> 'V', 'vi', 'III(ohne Terz)'; None -> 'kein Terzklang'."""
    if chord is None:
        return 'kein Terzklang'
    name = DEGREES['minor' if reading == 'minor' else 'major'][chord[0]]
    return name.lower() if chord[1] == 'm' else name + ('(ohne Terz)' if chord[1] == '-' else '')


def print_table(table, top=5):
    """Die Zählung der Tabelle auf der Stufe (Lesart, Sopranstufe, Stelle)."""
    from bach_likeness import SOPRANO_DEGREES
    level = next(i for i, fn in enumerate(table.chord_levels) if fn('m', 'r', 's', 'p', 'x') == ('r', 's', 'p'))
    print(f"Tabelle aus {len(table.chorales)} Chorälen, {table.endings} Zeilenschlüsse")
    for reading in ('major', 'minor'):
        for place in PLACES:
            for soprano in range(12):
                counter = table.chord_counts[level].get((reading, soprano, place))
                if not counter:
                    continue
                total = sum(counter.values())
                cells = ', '.join(f"{chord_name(chord, reading)} {100 * n / total:.0f} %"
                                  for chord, n in counter.most_common(top))
                print(f"  {'Dur ' if reading == 'major' else 'Moll'} {place:12s} Sopran {SOPRANO_DEGREES[soprano]:>2}: "
                      f"n={total:4d}  {cells}")
    for reading in ('major', 'minor'):
        counted, expected = table.repeated[reading]
        print(f"  weitere Schlüsse auf der III. Stufe im selben Satz, {'Dur' if reading == 'major' else 'Moll'}: "
              f"{counted:.0f} gezählt, {expected:.1f} bei unabhängigen Zeilen erwartet "
              f"(Faktor {table.repeat_factor(reading):.2f})")


def print_measurement(sums, minimum=40):
    """Die Zählung von measure_settings als Tabelle: je Klasse mit mindestens
    minimum Zeilenschlüssen Sätze / Ziel / Bachs eigener Satz."""
    from bach_likeness import SOPRANO_DEGREES
    modes = {'major': 'Dur', 'minor': 'Moll', 'dorian': 'dorisch', 'phrygian': 'phrygisch',
             'mixolydian': 'mixolydisch'}
    places = {'letzte': 'letzte Zeile', 'wiederholung': 'vor Wiederholung', 'sonst': 'sonst'}

    def label(name):
        if name == ('alle',):
            return 'alle'
        if len(name) == 1:
            return f"Lesart {modes[name[0]]}"
        if name[1] in PLACES:
            return f"{modes[name[0]]}, {places[name[1]]}"
        return f"Lesart {modes[name[0]]}, Sopran {SOPRANO_DEGREES[name[1]]}"

    def rank(name):
        by_place = len(name) > 1 and name[1] in PLACES
        return (len(name), by_place, list(modes).index(name[0]) if name[0] in modes else -1,
                PLACES.index(name[1]) if by_place else name[1] if len(name) > 1 else 0)

    order = sorted(sums, key=rank)
    print(f"  {'Klasse':28s} {'Schlüsse':>8s}   {'auf der III. Stufe':^24s} {'über einen seltenen Weg':^24s} "
          f"{'Nats Klang':^18s} {'Nats Weg':^18s}")
    for name in order:
        counter = sums[name]
        n, bach = counter['satz', 'n'], counter['bach', 'n']
        if n < minimum:
            continue

        def cell(what, scale, digits):
            values = (counter['satz', what] / n, counter['ziel', what] / n,
                      counter['bach', what] / bach if bach else float('nan'))
            return ' / '.join(f"{scale * value:.{digits}f}" for value in values)

        print(f"  {label(name):28s} {n:8d}   {cell('III', 100, 1) + ' %':^24s} {cell('selten', 100, 1) + ' %':^24s} "
              f"{cell('klang', 1, 2):^18s} {cell('weg', 1, 2):^18s}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--model-dir', default=C.MODEL_DIR)
    parser.add_argument('--evaluate', action='store_true',
                        help="misst, wie gut die Tabelle Bachs Schlüsse in den Trainingschorälen vorhersagt")
    parser.add_argument('--measure', nargs='+', default=[], metavar='MESSDATEI[,MESSDATEI...]',
                        help="Sätze gespeicherter Messungen dieses Modells (bach_likeness.py generate) an der Tabelle "
                             "messen; mehrere Messungen derselben Einstellung durch Komma getrennt")
    args = parser.parse_args(argv)

    from data_prep import load_model_format, load_raw_dataset, melody_families
    load_model_format(args.model_dir)
    raw = load_raw_dataset()
    chorales = training_chorales(raw)
    print(f"Modell {args.model_dir}: {len(chorales)} Trainingschoräle ({C.RAW_DATA_FILE})")
    print_table(count_table(chorales))
    if args.evaluate:
        family_of = {index: number for number, family in enumerate(melody_families(raw)) for index in family}
        families = [family_of[index] for index, *_ in chorales]
        chord_nats, route_nats, count = cross_entropy(chorales, families)
        print(f"Vorhersage aus den anderen Melodiefamilien ({count} Zeilenschlüsse): {chord_nats:.3f} Nats je "
              f"Schlussklang, {route_nats:.3f} Nats je Weg")
        for closing, (factor, counted, expected) in rare_route_factor(chorales, families).items():
            print(f"Schlüsse über einen seltenen Weg (unter {100 * RARE_ROUTE:.0f} % nach der Tabelle der anderen "
                  f"Familien), {'Teilschlüsse' if closing else 'im Inneren des Chorals'}: Bach {counted:.0f}, "
                  f"erwartet {expected:.1f} (Faktor {factor:.2f})")
    for group in args.measure:
        entries = []
        for name in group.split(','):
            with open(name, encoding='utf-8') as f:
                entries += json.load(f)['chorales']
        print(f"\n{group}\n{sum(len(entry['outs']) for entry in entries)} Sätze; je Zelle: Sätze / Ziel nach der "
              f"Tabelle / Bachs eigener Satz derselben Choräle")
        print_measurement(measure_settings(entries))


if __name__ == '__main__':
    main()
