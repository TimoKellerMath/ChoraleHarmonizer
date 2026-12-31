"""Die Auswahl unter erfundenen Melodien: ihre Gewichte bestimmen und das Ergebnis neben die Choräle stellen.

Das Tonhöhenmodell zieht zu einem Bauplan CANDIDATES Kandidaten. Einer davon wird gezogen, und zwar der
Kandidat x mit einer Wahrscheinlichkeit proportional zu exp(Summe Gewicht_k mal Kennwert_k(x)) über die
Kennwerte in melody_features.CHOSEN. Die Gewichte sind so bestimmt, dass der Erwartungswert jedes dieser
Kennwerte das Mittel der Choräle ist (melody_model.fit_weights). Unter allen Verteilungen mit diesen
Mitteln ist das die mit der kleinsten Kullback-Leibler-Divergenz zum Modell. Der am besten bewertete
Kandidat wäre die falsche Wahl: Er ergibt lauter Durchschnittsmelodien.

Aufruf:
    python melody_selection.py --calibrate    bestimmt die Gewichte des Modells und schreibt sie in seine
                                              model.json
    python melody_selection.py --calibrate-types   bestimmt die Gewichte der Typen mit einem Index und schreibt sie
                                              daneben in types.json; was Bits je Ton bei den Chorälen sind, sagt die
                                              Kreuzprobe (--folds)
    python melody_selection.py                misst: neue Gerüste, Tonarten wie bei den Chorälen, und
                                              stellt die gezogenen Melodien neben die Choräle; --type nennt den Typ
                                              (sonst 'typisch')
    python melody_selection.py --folds        misst mit den Modellen der Kreuzprobe (train_melody_model.py
                                              --evaluate) auf den Gerüsten der Choräle, die sie nicht
                                              kennen; die Gewichte einer Teilung stammen von den anderen
"""

import os

if __name__ == '__main__':      # ein Thread je Prozess, sonst bremsen sich die parallelen Läufe aus
    os.environ.update(dict.fromkeys(('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS'), '1'))

import argparse
import dataclasses
import functools
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

import config as C
from harmony import MODES
from melody_features import (CHOSEN, EXTREMES, RARITIES, chorale_features, chorale_usage, comparison, features,
                             known_grams)
from melody_guard import LEAST, Guard, Shunned, effective_size
from melody_input import MelodyError
from melody_model import MODAL_TONES, Dice, fit_weights, load_model, mixed
from melody_notes import FOLDS, corpus, folds, foreign_steps, members, some_lines
from melody_plan import Unmet, borrowed_plan, composed_plan, plan_book
from melody_types import CANDIDATES, TEXT_RULES, TYPES, rules

CALIBRATION_PLANS = 480
TYPE_PLANS = 240            # für die Typen mit einem Index: doppelt so viele Kandidaten auf halb so vielen Bauplänen
MEASURED_PLANS = 1920       # bei 480 streuen die Mittel mit dem Seed noch um bis zu 0,8 Standardfehler der Choräle
DRAWN = 4                   # Melodien, die die Messung je Bauplan zieht
TYPES_FILE = 'types.json'   # die Gewichte der Typen mit einem Index, neben model.json
INDEX = 'Index'             # Name des Index unter den Kennwerten einer Auswahl
BATCHES = 4                 # Sind unter den Kandidaten eines Bauplans weniger als LEAST wirksam, kommen neue dazu, bis
                            # es reicht oder so oft gezogen ist
FREE = 32                   # Melodien, an denen sich zeigt, wie schwer die Auswahl einen Bauplan im Ganzen wiegt (level)
KEPT = 'Tonwiederholungen'  # Dieser Kontrollwert steht bei den Typen mit einem Index in der Auswahl: Kleine Schritte und
                            # wiederkehrende Motive wären sonst am leichtesten mit Tonwiederholungen zu haben


@dataclasses.dataclass(frozen=True)
class Index:
    """Der Index eines Typs: die Summe seiner Kennwerte in Streuungen der Choräle, selbst wieder in Streuungen der
    Choräle. Bei ihnen ist sein Mittel null; ein Kennwert, der einer Melodie fehlt, zählt wie das Mittel."""
    parts: tuple            # je Bestandteil (Kennwert, Richtung, Mittel, Streuung)
    spread: float = 1.0

    @classmethod
    def of(cls, wanted, rows):
        """wanted: MelodyType.index; rows: die Kennwerte der Choräle."""
        columns = [np.array([row[name] for row in rows if row[name] is not None], float) for name, _ in wanted]
        raw = cls(tuple((*part, float(column.mean()), float(column.std())) for part, column in zip(wanted, columns)))
        return dataclasses.replace(raw, spread=float(np.std([raw(row) for row in rows])))

    def __call__(self, row):
        return sum(way * (row[name] - middle) / spread for name, way, middle, spread in self.parts
                   if row[name] is not None) / self.spread


class Selection:
    """Gewichte je Kennwert (names), für Werte in Streuungen (spread) um ihre Mitte (middle). index: der Index des Typs;
    er zählt als weiterer Kennwert INDEX."""

    def __init__(self, weights, middle, spread, names=tuple(CHOSEN), index=None):
        self.weights, self.middle, self.spread = (np.asarray(x, float) for x in (weights, middle, spread))
        self.names, self.index = tuple(names), index

    @classmethod
    def from_info(cls, info):
        rows, index = info['selection'], info.get('index')
        names = [name for name in rows if name not in CHOSEN]
        names = [name for name in CHOSEN if name in rows] + names
        return cls(*([rows[name][part] for name in names] for part in range(3)), names,
                   index and Index(tuple(map(tuple, index['parts'])), index['spread']))

    def info(self):
        return {name: [round(float(x), 6) for x in row]
                for name, *row in zip(self.names, self.weights, self.middle, self.spread)}

    def values(self, rows):
        """(Kennwerte, Kandidaten)"""
        return table(rows, self.names, self.index)

    def scores(self, values, log_weights=None):
        """Dasselbe wie probabilities, vor dem Teilen durch die Summe und als Logarithmen."""
        own = self.weights @ ((values - self.middle[:, None]) / self.spread[:, None])
        return own if log_weights is None else own + log_weights

    def probabilities(self, values, log_weights=None):
        """values: (Kennwerte, Kandidaten) -> Wahrscheinlichkeiten der Kandidaten. log_weights: was jeder von Haus aus
        zählt (melody_guard.Guard), sonst zählen alle gleich."""
        scaled = (values - self.middle[:, None]) / self.spread[:, None]
        if log_weights is None:
            return mixed(scaled, self.weights)
        return mixed(np.vstack([log_weights, scaled]), np.array([1.0, *self.weights]))


def candidate_rows(plan, drawn, groups=('Auswahl',), usage=None, bits=None, lines=None):
    """Kennwerte je Kandidat; bei gleichen Tönen werden sie nur einmal gezählt. usage: was als selten gilt, sonst nach
    allen Chorälen (melody_features.chorale_usage); bits: je Kandidat seine Bits je Ton; lines: Nur diese Zeilen
    zählen."""
    known, out, usage = {}, [], usage or chorale_usage()
    for number, pitches in enumerate(map(tuple, drawn.tolist())):
        if pitches not in known:
            tune = plan.tune(pitches)
            known[pitches] = features(tune if lines is None else some_lines(tune, lines), groups=groups, usage=usage,
                                      bits=None if bits is None else float(bits[number]))
        out.append(known[pitches])
    return out


def table(rows, names=tuple(CHOSEN), index=None):
    """(Kennwerte, Kandidaten); wo eine Melodie zu einem Kennwert nichts beiträgt, steht null."""
    return np.array([[index(row) if name == INDEX else row[name] or 0.0 for name in names] for row in rows]).T


def chosen_values(plan, drawn, usage=None):
    """(Kennwerte aus CHOSEN, Kandidaten)"""
    return table(candidate_rows(plan, drawn, usage=usage))


def without(p, *flags):
    """Die Verteilung p, bedingt darauf, dass ein Kandidat nichts davon hat, was flags anzeigen: der Reihe nach, und
    jeweils nur, solange andere Kandidaten da sind."""
    for flagged in flags:
        rest = np.where(flagged, 0.0, p)
        if rest.sum() > 0:
            p = rest / rest.sum()
    return p


def different(p, melodies):
    """So viele Kandidaten sind wirksam (melody_guard.effective_size), gleiche Melodien zusammen gezählt."""
    shares = {}
    for melody, share in zip(melodies, p.tolist()):
        shares[melody] = shares.get(melody, 0.0) + share
    return effective_size(np.array(list(shares.values())))


def candidates_on(plan, model, dice, wanted, text=None, count=None):
    """Zieht Kandidaten auf einem Bauplan. wanted: was für den Typ gilt (melody_types.Rules); text: der Text darauf
    (sung_text.SungText), wenn er den Tonhöhen etwas vorgibt; count: ihre Zahl, sonst die des Typs.
    Returns: (Melodien, Kennwerte je Melodie, Logarithmus des Gewichts jeder Melodie (melody_guard.Guard) oder None, je
    Grund, aus dem Kandidaten ausscheiden, ein Wahrheitswert je Melodie als Zeile einer Tabelle)"""
    usage, count = chorale_usage(own_keys=wanted.own_keys), count or wanted.candidates
    if not (wanted.extremes or wanted.rarities or wanted.modal_tones or wanted.index or text or plan.asks):
        drawn = model.draw(plan, count, dice)
        return drawn, candidate_rows(plan, drawn, usage=usage), None, np.zeros((0, len(drawn)), bool)
    shunned = Shunned(wanted.extremes, wanted.rarities, *((text.leaps, text.summits()) if text else ()))
    guard, bits = Guard(plan, shunned, model.pitches, usage, LEAST * count / wanted.candidates), None
    groups = ['Extreme']
    if wanted.index:
        groups, bits = ['Extreme', 'Kontrolle', 'Typen'], np.zeros(count)
    drawn = model.draw(plan, count, dice, guard, bits)
    if bits is not None:
        bits /= sum(slot.left > 0 for slot in plan.slots)
    rows, unwanted = candidate_rows(plan, drawn, ['Auswahl', *groups], usage, bits), []
    # Was in den Zeilen vorkommt, die schon vorher feststanden, scheidet keinen aus
    own = candidate_rows(plan, drawn, ['Auswahl', 'Extreme'], usage, lines=plan.new_lines) if plan.standing else rows
    if wanted.modal_tones and plan.mode in MODAL_TONES:
        unwanted.append((drawn % 12 != MODAL_TONES[plan.mode]).all(1))
    if wanted.extremes:
        unwanted.append(table(own, EXTREMES).any(0))
    if text:
        unwanted.append(text.leaping(drawn).any(1))
    if wanted.rarities:
        unwanted.append(table(own, RARITIES).any(0))
    return drawn, rows, guard.log_weights, np.array(unwanted, bool).reshape(-1, len(drawn))


def level(plan, model, selection, dice, wanted, text=None):
    """Wie schwer die Auswahl die Melodien auf einem Bauplan im Mittel wiegt, als Logarithmus, wenn er nichts Besonderes
    verlangte (Plan.free). Geschätzt an FREE Melodien."""
    _, rows, logs, unwanted = candidates_on(plan.free(), model, dice, wanted, text, FREE)
    scores = selection.scores(selection.values(rows), logs)
    scores = scores[~unwanted.any(0)] if not unwanted.any(0).all() else scores
    return np.logaddexp.reduce(scores) - np.log(FREE)


def pooled(model, selection, plans, dice, wanted, texts=None, batches=BATCHES):
    """Kandidaten auf einem Bauplan oder, zu gleichen Teilen, auf mehreren (candidates_on), mit ihrer Wahrscheinlichkeit
    in der Auswahl. Scheiden für den Typ welche aus und sind danach weniger als LEAST wirksam, wird bis zu `batches` Mal
    gezogen. texts: je Plan sein Text oder None.

    Mehrere Baupläne gibt es, wenn sie etwas Besonderes verlangen (Plan.asks). Einer wiegt dann so viel, wie die
    Melodien, die es erfüllen, unter allen auf ihm ausmachen (level). Ohne diesen Bezug zöge die Auswahl, deren Gewichte
    für Melodien auf demselben Bauplan gelten, zu ungewöhnlichen, etwa mit einem leiterfremden Schlusston.

    Returns: (je Melodie (Nummer des Bauplans, ihre Höhen), ihre Kennwerte, ihre Wahrscheinlichkeit). Unmet, wenn keine
    erfüllt, was die Baupläne verlangen."""
    melodies, rows, log_weights, unwanted = [], [], [], []
    texts, parts = texts or [None] * len(plans), len(plans)
    levels = [level(plan, model, selection, dice, wanted, text) for plan, text in zip(plans, texts)] if parts > 1 else []
    for _ in range(batches):
        for number, (plan, text) in enumerate(zip(plans, texts)):
            drawn, features_of, logs, flags = candidates_on(plan, model, dice, wanted, text, wanted.candidates // parts)
            melodies += ((number, tuple(pitches)) for pitches in drawn.tolist())
            rows += features_of
            log_weights.append(logs - levels[number] if levels else logs)
            unwanted.append(flags)
        logs = None if log_weights[0] is None else np.concatenate(log_weights)
        if logs is not None and not np.isfinite(logs).any():
            p = None
            continue
        p = without(selection.probabilities(selection.values(rows), logs), *np.concatenate(unwanted, axis=1))
        if logs is None or different(p, melodies) >= LEAST:
            break
    if p is None:
        raise Unmet("Keine gezogene Melodie erfüllt die Wünsche an die Zeilen.")
    return melodies, rows, p


def weighed(model, selection, plan, dice, wanted, text=None, batches=BATCHES):
    """pooled für einen Bauplan. Returns: (Melodien, Kennwerte je Melodie, Wahrscheinlichkeit jeder Melodie)"""
    melodies, rows, p = pooled(model, selection, [plan], dice, wanted, [text], batches)
    return np.array([pitches for _, pitches in melodies]), rows, p


def fit_selection(values, target):
    """Gewichte, mit denen die Erwartungswerte über die Baupläne die Mittel der Choräle sind.
    values: (Pläne, Kennwerte, Kandidaten); target: (Choräle, Kennwerte)."""
    middle, spread = values.mean((0, 2)), values.std((0, 2))
    scaled = (values - middle[None, :, None]) / spread[None, :, None]
    goal = np.tile(((target - middle) / spread).mean(0), (len(values), 1))
    return Selection(fit_weights(scaled, goal, np.ones(len(values)), np.zeros(len(CHOSEN))), middle, spread)


def target_values(own_keys=False):
    return np.array([[row[name] or 0.0 for name in CHOSEN] for row in chorale_features(own_keys)])


# ====== TONARTEN ======

@functools.lru_cache(2)
def key_shares(own_keys=False):
    """[(Tonklasse des Grundtons, Modus)] der Choräle und ihr Gewicht, je Familie eins."""
    chorales, shares = corpus(own_keys), {}
    for tune, weight in zip(chorales.tunes, chorales.weights):
        key = tune.tonic % 12, tune.mode
        shares[key] = shares.get(key, 0) + weight
    return tuple(zip(*sorted(shares.items(), key=lambda entry: (list(MODES).index(entry[0][1]), entry[0][0]))))


def drawn_plan(dice, own_keys=False, **wishes):
    keys, weights = key_shares(own_keys)
    final, mode = keys[dice.pick(np.array(weights) / sum(weights))]
    return composed_plan(plan_book(own_keys), final, mode, dice, **wishes)


def type_plan(dice, wanted):
    """Ein neuer Bauplan, wie ihn der Typ mit diesen Regeln (melody_types.Rules) zieht."""
    return drawn_plan(dice, wanted.own_keys, balanced=wanted.balanced_ends, pull=wanted.pull, reach=wanted.reach)


# ====== KALIBRIEREN UND MESSEN ======

def candidates(seed, directory):
    """Kennwerte der Kandidaten auf einem neuen Bauplan."""
    dice = Dice(1, seed)
    plan = drawn_plan(dice)
    return chosen_values(plan, load_model(directory)[0].draw(plan, CANDIDATES, dice))


def calibrate(directory, processes):
    with ProcessPoolExecutor(processes) as pool:
        values = list(pool.map(candidates, range(CALIBRATION_PLANS), [directory] * CALIBRATION_PLANS, chunksize=8))
    selection = fit_selection(np.array(values), target_values())
    path = Path(directory) / 'model.json'
    info = json.loads(path.read_text(encoding='utf-8'))
    info['selection'] = selection.info()
    path.write_text(json.dumps(info, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    sizes = effective([selection.probabilities(rows) for rows in values])
    print(f"Gewichte der Auswahl an {CALIBRATION_PLANS} Bauplänen bestimmt und nach {path} geschrieben; {sizes}")
    for name, weight in zip(CHOSEN, selection.weights):
        print(f"  {name:48}{weight:+.2f} je Streuung")
    return selection


def effective(shares):
    """Wirksame Kandidaten je Bauplan (1 / Summe p²), als Text."""
    sizes, drawn = sorted(map(effective_size, shares)), [len(p) for p in shares]
    return (f"wirksame Kandidaten je Bauplan: Median {sizes[len(sizes) // 2]:.0f}, 5 % {sizes[len(sizes) // 20]:.0f} "
            f"von {np.mean(drawn):.0f}")


# ====== TYPEN MIT EINEM INDEX ======

def indexed_types():
    return [kind for kind in TYPES if rules(kind).index]


def bound_names(wanted):
    """Die Kennwerte, die bei einem Typ mit Index bleiben sollen, wo sie ohne ihn lägen, dahinter der Index."""
    moving = {name for name, _ in wanted.index} | set(wanted.free) | (set(RARITIES) if wanted.rarities else set())
    return [*(name for name in CHOSEN if name not in moving), KEPT, INDEX]


def reference_rows(folds_dir, own_keys):
    """Die Kennwerte der Choräle, je Familie der ersten, mit den Bits je Ton aus der Kreuzprobe (measured.json)."""
    measured = json.loads((Path(folds_dir) / 'measured.json').read_text(encoding='utf-8'))
    families = corpus().families
    tested = [tuple(family) for test, _, _ in folds(families) for family in test]
    bits = {family: total / notes for family, (total, notes) in zip(tested, measured['families'], strict=True)}
    return [row | {'Bits je Ton': bits[tuple(family)]} for row, family in zip(chorale_features(own_keys), families)]


def type_candidates(seed, directory, kind, index):
    """Auf einem neuen Bauplan je Kandidat seine Wahrscheinlichkeit ohne den Index und die Kennwerte bound_names."""
    wanted, dice = rules(kind), Dice(5, seed)
    model, info = load_model(directory, wanted.own_keys, wanted.modal_tones)
    plan = type_plan(dice, wanted)
    _, rows, p = weighed(model, Selection.from_info(info), plan, dice, wanted, batches=1)
    return p, table(rows, bound_names(wanted), index)


def fit_index(p, values, strictness):
    """Gewichte je Streuung, mit denen der Index (die letzte Zeile von values) im Mittel bei `strictness` liegt und
    jeder andere Kennwert, wo er mit den Wahrscheinlichkeiten p liegt. p: (Pläne, Kandidaten); values: (Pläne,
    Kennwerte, Kandidaten). Returns: (Gewichte, Mitte, Streuung)"""
    middle = np.einsum('tr,tvr->v', p, values) / len(p)
    spread = np.sqrt(np.einsum('tr,tvr->v', p, (values - middle[:, None]) ** 2) / len(p))
    scaled = (values - middle[:, None]) / spread[:, None]
    known = np.concatenate([np.log(np.maximum(p, 1e-300))[:, None], scaled], axis=1)
    goal = np.zeros((len(p), known.shape[1]))
    goal[:, -1] = (strictness - middle[-1]) / spread[-1]
    # Das Gewicht der ersten Zeile, der Wahrscheinlichkeiten selbst, bleibt bei 1
    ridge = np.array([1e9] + [1e-3] * len(middle))
    return fit_weights(known, goal, np.ones(len(p)), [1.0] + [0.0] * len(middle), ridge)[1:], middle, spread


def index_selection(base, names, weights, middle, spread, index):
    """Die Auswahl eines Typs: die Gewichte `base` aller Typen (Selection) und dazu die von fit_index."""
    total, rest = dict(zip(base.names, base.weights)), []
    for name, weight, own in zip(names, weights, spread):
        if name in total:
            total[name] += weight * base.spread[base.names.index(name)] / own
        else:
            rest.append(name)
    places = [names.index(name) for name in rest]
    return Selection([*total.values(), *weights[places]], [*base.middle, *middle[places]],
                     [*base.spread, *spread[places]], [*base.names, *rest], index)


def model_digest(directory):
    return hashlib.sha256((Path(directory) / 'model.json').read_bytes()).hexdigest()


def validity(wanted, directory):
    """Wofür die Gewichte eines Typs gelten: seine Regeln (melody_types.Rules) ohne die für Gedichte, und das Modell."""
    plain = {name: value for name, value in dataclasses.asdict(wanted).items() if name not in TEXT_RULES}
    return json.loads(json.dumps(plain)) | {'model.json': model_digest(directory)}


def type_selection(kind, info, directory=None):
    """Die Auswahl eines Typs. info: der Inhalt von model.json; dort stehen die Gewichte der Typen ohne Index."""
    wanted, directory = rules(kind), Path(directory or C.MELODY_MODEL_DIR)
    if not wanted.index:
        return Selection.from_info(info)
    path = directory / TYPES_FILE
    found = json.loads(path.read_text(encoding='utf-8')).get(kind) if path.exists() else None
    if not found or found['valid_for'] != validity(wanted, directory):
        raise MelodyError(f"Zum Typ „{kind}“ fehlen in {path} Gewichte, die zum Modell und zu den Schaltern in config.py "
                          f"passen. Bestimmen: python melody_selection.py --calibrate-types")
    return Selection.from_info(found)


def calibrate_types(directory, processes, folds_dir):
    path, out = Path(directory) / TYPES_FILE, {}
    base = Selection.from_info(load_model(directory)[1])
    for kind in indexed_types():
        wanted = rules(kind)
        index, names = Index.of(wanted.index, reference_rows(folds_dir, wanted.own_keys)), bound_names(wanted)
        with ProcessPoolExecutor(processes) as pool:
            parts = pool.map(type_candidates, range(TYPE_PLANS), [directory] * TYPE_PLANS, [kind] * TYPE_PLANS,
                             [index] * TYPE_PLANS, chunksize=2)
            p, values = map(np.array, zip(*parts))
        weights, middle, spread = fit_index(p, values, wanted.strictness)
        shares = [mixed(np.vstack([np.log(np.maximum(own, 1e-300)), (rows - middle[:, None]) / spread[:, None]]),
                        np.array([1.0, *weights])) for own, rows in zip(p, values)]
        print(f"{kind}: Index ohne Gewichte {middle[-1]:+.2f}, mit ihnen "
              f"{np.mean([rows[-1] @ share for rows, share in zip(values, shares)]):+.2f}; {effective(shares)}")
        for name, weight in zip(names, weights):
            print(f"  {name:48}{weight:+.2f} je Streuung", flush=True)
        selection = index_selection(base, names, weights, middle, spread, index)
        out[kind] = {'valid_for': validity(wanted, directory),
                     'index': {'parts': [[name, way, round(m, 6), round(s, 6)] for name, way, m, s in index.parts],
                               'spread': round(index.spread, 6)}, 'selection': selection.info()}
        path.write_text(json.dumps(out, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')


def measured(seed, directory, known, kind):
    """Kennwerte von DRAWN gezogenen Melodien eines Typs auf einem neuen Bauplan, dazu die Wahrscheinlichkeiten der
    Kandidaten. Was wegen eines fremden Sprungs durch die Probe fällt (melody_check.objection), fehlt."""
    wanted, dice = rules(kind), Dice(2, seed)
    model, info = load_model(directory, wanted.own_keys, wanted.modal_tones)
    plan = type_plan(dice, wanted)
    drawn, _, p = weighed(model, type_selection(kind, info, directory), plan, dice, wanted)
    picked = [plan.tune(drawn[dice.pick(p)]) for _ in range(DRAWN)]
    usage = chorale_usage(own_keys=wanted.own_keys)
    return [features(tune, known, usage=usage, bits=float(model.bits(tune).mean())) for tune in picked
            if not foreign_steps(tune)], p


def measure(directory, processes, kind='typisch', folds_dir=None):
    """folds_dir: das Verzeichnis der Kreuzprobe, damit auch die Bits je Ton neben denen der Choräle stehen."""
    own_keys = rules(kind).own_keys
    known, count = known_grams(corpus(own_keys).tunes), MEASURED_PLANS
    with ProcessPoolExecutor(processes) as pool:
        rows, shares = zip(*pool.map(measured, range(count), [directory] * count, [known] * count, [kind] * count,
                                     chunksize=8))
    rows = [row for group in rows for row in group]
    left_out = 1 - len(rows) / (count * DRAWN)
    print(f"Typ {kind}: {count} neue Gerüste, je {DRAWN} Melodien; {effective(shares)}")
    print(f"{100 * left_out:.1f} % der Melodien machen einen Sprung, den kein Choral macht; sie fehlen hier")
    print(comparison(rows, reference_rows(folds_dir, own_keys) if folds_dir else chorale_features(own_keys)))


# ====== KREUZPROBE AUF DEN GERÜSTEN DER CHORÄLE ======

def fold_candidates(fold, folds_dir):
    """Je Testfamilie einer Teilung (Kennwerte der Auswahl, Kandidaten, Nummer des Chorals)."""
    from train_melody_model import fold_model
    chorales, out = corpus(), []
    model = fold_model(fold, folds_dir)
    test, _, _ = folds(chorales.families)[fold]
    usage = unseen_usage(test)
    for family in test:
        plan = borrowed_plan(family[0])
        drawn = model.draw(plan, CANDIDATES, Dice(3, family[0]))
        out.append((family[0], chosen_values(plan, drawn, usage), drawn))
    return out


def unseen_usage(test):
    """Was in den Chorälen selten ist, gezählt ohne die Testfamilien."""
    return chorale_usage(frozenset(corpus().family_of[family[0]] for family in test))


def fold_draws(folds_dir, pool):
    """Je Teilung [(Nummer des Chorals, Kandidaten, ihre Wahrscheinlichkeiten in der Auswahl)] für ihre Testfamilien.
    Die Gewichte der Auswahl und Bachs Mittel stammen nur aus den anderen Teilungen."""
    parts, target, out = list(pool.map(fold_candidates, range(FOLDS), [folds_dir] * FOLDS)), target_values(), []
    for fold, part in enumerate(parts):
        others = [row for k, rows in enumerate(parts) if k != fold for row in rows]
        selection = fit_selection(np.array([values for _, values, _ in others]),
                                  target[[corpus().family_of[number] for number, _, _ in others]])
        out.append([(number, drawn, selection.probabilities(values)) for number, values, drawn in part])
    return out


def fold_features(fold, part):
    """Kennwerte von DRAWN gezogenen Melodien je Testfamilie. Bekannt sind nur Wendungen der anderen Teile."""
    chorales, out = corpus(), []
    test, _, _ = folds(chorales.families)[fold]
    inside = set(members(test))
    known = known_grams(tune for number, tune in enumerate(chorales.tunes) if number not in inside)
    usage = unseen_usage(test)
    for number, drawn, p in part:
        dice, plan = Dice(4, number), borrowed_plan(number)
        out += [features(plan.tune(drawn[dice.pick(p)]), known, usage=usage) for _ in range(DRAWN)]
    return out


def measure_folds(folds_dir, processes):
    with ProcessPoolExecutor(processes) as pool:
        parts = fold_draws(folds_dir, pool)
        rows = [row for part in pool.map(fold_features, range(FOLDS), parts) for row in part]
    print(f"Gerüste von {len(rows) // DRAWN} Chorälen, je {DRAWN} Melodien; "
          + effective([p for part in parts for _, _, p in part]))
    print(comparison(rows))


def main(argv=None):
    parser = argparse.ArgumentParser(description="Auswahl unter erfundenen Melodien: kalibrieren und messen")
    parser.add_argument('--model', default=C.MELODY_MODEL_DIR, help="Verzeichnis des Modells (Standard: %(default)s)")
    parser.add_argument('--calibrate', action='store_true', help="Gewichte bestimmen und ins Modell schreiben")
    parser.add_argument('--calibrate-types', action='store_true',
                        help=f"Gewichte der Typen mit einem Index bestimmen und nach {TYPES_FILE} schreiben; nichts messen")
    parser.add_argument('--type', choices=TYPES, default='typisch', help="gemessener Typ (Standard: %(default)s)")
    parser.add_argument('--folds', nargs='?', const='models/melody-folds', metavar='VERZEICHNIS',
                        help="mit den Modellen der Kreuzprobe messen (Standard: %(const)s)")
    parser.add_argument('--processes', type=int, default=os.cpu_count(), help="Prozesse (Standard: %(default)s)")
    args = parser.parse_args(argv)
    if args.calibrate_types:
        calibrate_types(args.model, args.processes, args.folds or 'models/melody-folds')
        return
    if args.folds:
        measure_folds(args.folds, args.processes)
        return
    if args.calibrate:
        calibrate(args.model, args.processes)
    measure(args.model, args.processes, args.type)


if __name__ == '__main__':
    main()
